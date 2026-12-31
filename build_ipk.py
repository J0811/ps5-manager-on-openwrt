"""Build one OpenWrt IPK with the PS5 Manage backend, web UI and LuCI."""
import argparse
import gzip
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PACKAGE = 'ps5-manage-full'
EPOCH = int(os.environ.get('SOURCE_DATE_EPOCH') or 0)
MODES = {'$(INSTALL_BIN)': 0o755, '$(INSTALL_CONF)': 0o600, '$(INSTALL_DATA)': 0o644}


def archive(members):
    """GNU tar with root ownership, independent of host permissions and xattrs."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.GNU_FORMAT) as tar:
        for name, (data, mode) in members.items():
            info = tarfile.TarInfo('./' + name)
            info.mode, info.mtime = mode, EPOCH
            if data is None:
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def add(payload, dest, data=None, mode=0o755):
    if dest.is_absolute() or '..' in dest.parts:
        raise ValueError(f'Invalid package path: {dest}')
    for parent in reversed(dest.parents):
        if parent != Path('.'):
            payload.setdefault(parent.as_posix(), (None, 0o755))
    if dest != Path('.'):
        payload[dest.as_posix()] = (data, mode)


def copy_tree(payload, source, target, version):
    if source.is_symlink() or not source.is_dir():
        raise ValueError(f'Missing or invalid package source: {source}')
    add(payload, target)
    for path in sorted(source.rglob('*')):
        rel = path.relative_to(source)
        if any(p.startswith('.') or p == '__pycache__' for p in rel.parts) or path.name.endswith(('~', '.pyc')):
            continue
        if path.is_symlink():
            raise ValueError(f'Unexpected symlink: {path}')
        if path.is_dir():
            continue
        data = path.read_bytes()
        if path.suffix == '.htm':
            data = data.replace(b'@PS5_VERSION@', version.encode())
        add(payload, target / rel, data, 0o755 if path.stat().st_mode & 0o111 else 0o644)


def package_files(source, install, version, stage):
    """Read our literal install list. Never run Make recipes or target scripts."""
    payload = {}
    for line in install.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        command, *args = line.split()
        if not args or not args[-1].startswith('$(1)/'):
            raise ValueError(f'Unsupported install rule: {line}')
        dest = Path(args[-1][len('$(1)/'):])
        if command == '$(INSTALL_DIR)' and len(args) == 1:
            add(payload, dest)
            continue
        if len(args) != 2 or not args[0].startswith(('$(PKG_BUILD_DIR)/', './files/')):
            raise ValueError(f'Unsupported install rule: {line}')
        # Build/Prepare stages the LuCI tree beside the upstream runtime.
        if args[0].startswith(('$(PKG_BUILD_DIR)/luci/', '$(PKG_BUILD_DIR)/web')):
            src = stage / args[0].replace('$(PKG_BUILD_DIR)/', '')
        else:
            src = source / args[0].replace('$(PKG_BUILD_DIR)/', 'src/')
        if '..' in src.parts or src.is_symlink():
            raise ValueError(f'Invalid source: {src}')
        if command == '$(CP)' and args[-1].endswith('/'):
            # cp -R dir/. copies its contents, cp -R dir copies the directory.
            target = dest if args[0].endswith('/.') else dest / src.name
            copy_tree(payload, src, target, version)
        elif command in MODES:
            add(payload, dest, src.read_bytes(), MODES[command])
        else:
            raise ValueError(f'Unsupported install rule: {line}')
    required = {'usr/lib/ps5-manage/server/server.py', 'usr/lib/ps5-manage/UPSTREAM',
                'usr/lib/ps5-manage/server/openwrt_network.py',
                'usr/lib/ps5-manage/server/openwrt_plugin_auto.py',
                'usr/lib/ps5-manage/server/openwrt_plugin_sync.py',
                'usr/lib/ps5-manage/server/openwrt_proxy.py',
                'usr/lib/ps5-manage/server/openwrt_proxy_detect.py',
                'usr/lib/ps5-manage/server/storage.py',
                'usr/lib/lua/luci/view/ps5-manage/network_diag.htm',
                'usr/lib/lua/luci/view/ps5-manage/network_preview.htm',
                'www/luci-static/resources/ps5-manage/network_preview.js',
                'usr/lib/lua/luci/controller/ps5manage.lua', 'usr/lib/lua/luci/model/cbi/ps5manage.lua',
                'usr/lib/lua/luci/ps5manage/compat.lua', 'usr/lib/lua/luci/ps5manage/bridge.lua',
                'usr/lib/lua/luci/ps5manage/diagnostics.lua',
                'usr/lib/lua/luci/ps5manage/network.lua',
                'usr/lib/lua/luci/view/ps5-manage/settings.htm',
                'www/luci-static/resources/ps5-manage/diagnostics.js',
                'usr/lib/lua/luci/view/ps5-manage/overview.htm',
                'www/luci-static/resources/ps5-manage/api.js',
                'usr/share/rpcd/acl.d/luci-app-ps5-manage.json'}
    missing = required.difference(payload)
    if missing:
        raise ValueError('Incomplete combined package: ' + ', '.join(sorted(missing)))
    if b"admin.plugin_schedule.start(" not in payload['usr/lib/ps5-manage/server/server.py'][0]:
        raise ValueError('Outdated OpenWrt integration. Run ./prepare.sh and rebuild.')
    return payload


def package_scripts(blocks):
    # The OpenWrt wrappers run uci-defaults, init scripts and package-specific
    # hooks on the router. In an image build, the target root is IPKG_INSTROOT.
    files = {}
    for action in ('postinst', 'prerm'):
        script = f'''#!/bin/sh
[ "$IPKG_NO_SCRIPT" = 1 ] && exit 0
[ -s "$IPKG_INSTROOT/lib/functions.sh" ] || exit 0
. "$IPKG_INSTROOT/lib/functions.sh"
default_{action} "$0" "$@"
'''
        files[action] = (script.encode(), 0o755)
    # Same cache and ACL refresh as the Makefile's postinst/postrm pair.
    refresh = (blocks['postinst'].replace('$$', '$').encode(), 0o755)
    files['postinst-pkg'] = files['postrm'] = refresh
    return files


def build(stage):
    pkg = PACKAGE
    source = ROOT / pkg
    makefile = (source / 'Makefile').read_text(encoding='utf-8')
    meta = dict(re.findall(r'^[ \t]*([A-Z_]+):=(.+)$', makefile.replace('\\\n', ' '), re.M))
    blocks = dict(re.findall(r'^define Package/' + re.escape(pkg) + r'/(\w+)\n(.*?)^endef',
                             makefile, re.M | re.S))
    version = meta['PKG_VERSION'] + '-r' + meta['PKG_RELEASE']
    arch = meta['PKGARCH']
    if arch != 'all' or meta['PKG_NAME'] != pkg:
        raise ValueError(f'Only data-only packages are supported: {pkg}')
    depends = [meta['EXTRA_DEPENDS']]
    depends.extend(dep.lstrip('+') for dep in meta['DEPENDS'].split())
    for src in (source / 'luci', source / 'src/web'):
        shutil.copytree(src, stage / src.name, symlinks=True, ignore=shutil.ignore_patterns('.*', '__pycache__'))
    subprocess.run([sys.executable, str(source / 'patches/localize.py'), str(stage)], check=True)
    payload = package_files(source, blocks['install'], version, stage)
    scripts = package_scripts(blocks)
    if 'conffiles' in blocks:
        for path in blocks['conffiles'].splitlines():
            if path.lstrip('/') not in payload:
                raise ValueError(f'Configuration file not packaged: {path}')
        scripts['conffiles'] = (blocks['conffiles'].encode(), 0o644)

    data_tar = archive(payload)
    control = f"""Package: {pkg}
Version: {version}
Depends: {', '.join(depends)}
Conflicts: {meta['CONFLICTS']}
Section: {meta['SECTION']}
Architecture: {arch}
Installed-Size: {len(data_tar)}
License: {meta['PKG_LICENSE']}
Maintainer: ps5-manage-openwrt
Description: {meta['TITLE']}
"""
    control_tar = archive({'control': (control.encode(), 0o644), **scripts})
    # OpenWrt 24.10 scripts/ipkg-build wraps three members in a gzip tar.
    package = archive({
        'debian-binary': (b'2.0\n', 0o644),
        'data.tar.gz': (gzip.compress(data_tar, mtime=0), 0o644),
        'control.tar.gz': (gzip.compress(control_tar, mtime=0), 0o644),
    })
    ipk = stage / f'{pkg}_{version}_{arch}.ipk'
    ipk.write_bytes(gzip.compress(package, mtime=0))
    return ipk


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    out = ROOT / 'out'
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(out)) as stage:
        ipk = build(Path(stage))
        ipk.replace(out / ipk.name)
        print('built:', out / ipk.name)


if __name__ == '__main__':
    main()
