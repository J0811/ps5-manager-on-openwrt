"""Check the packaged OpenWrt files without installing or executing them."""
import io
import sys
import tarfile
from email.parser import BytesHeaderParser
from pathlib import Path


def inner(package, name):
    content = package.extractfile(f"./{name}.tar.gz").read()
    return tarfile.open(fileobj=io.BytesIO(content), mode="r:gz")


def check(path):
    with tarfile.open(path, "r:gz") as package:
        if package.extractfile("./debian-binary").read() != b"2.0\n":
            raise ValueError("Invalid IPK format")
        with inner(package, "control") as control:
            meta = BytesHeaderParser().parsebytes(control.extractfile("./control").read())
            if meta["Package"] != "ps5-manage-full" or meta["Architecture"] != "all":
                raise ValueError("Expected the architecture-independent ps5-manage-full IPK")
            if not meta["Version"] or path.name != f"ps5-manage-full_{meta['Version']}_all.ipk":
                raise ValueError("IPK filename and control metadata disagree")
            deps = {name.strip() for name in meta["Depends"].split(",")}
            if "python3-cryptography" not in deps:
                raise ValueError("The IPK must declare python3-cryptography even when already installed")
            if "nftables" not in deps or deps.intersection({"nftables-json", "nftables-nojson"}):
                raise ValueError("Depend on the virtual nftables package to preserve the installed variant")

        with inner(package, "data") as data:
            for name in (
                "./etc/init.d/ps5-manage",
                "./usr/sbin/ps5-manage-doctor",
                "./usr/lib/ps5-manage/server/server.py",
                "./usr/lib/ps5-manage/server/openwrt_network.py",
                "./usr/lib/ps5-manage/server/openwrt_plugin_auto.py",
                "./usr/lib/ps5-manage/server/openwrt_plugin_sync.py",
                "./usr/lib/ps5-manage/server/openwrt_proxy.py",
                "./usr/lib/ps5-manage/server/openwrt_proxy_detect.py",
                "./usr/lib/ps5-manage/server/storage.py",
                "./usr/lib/ps5-manage/web/index.html",
                "./usr/lib/lua/luci/controller/ps5manage.lua",
                "./usr/lib/lua/luci/ps5manage/compat.lua",
                "./usr/lib/lua/luci/ps5manage/bridge.lua",
                "./usr/lib/lua/luci/ps5manage/diagnostics.lua",
                "./usr/lib/lua/luci/ps5manage/network.lua",
                "./usr/lib/lua/luci/view/ps5-manage/common.htm",
                "./usr/lib/lua/luci/view/ps5-manage/overview.htm",
                "./usr/lib/lua/luci/view/ps5-manage/settings.htm",
                "./usr/lib/lua/luci/view/ps5-manage/network_diag.htm",
                "./usr/lib/lua/luci/view/ps5-manage/network_preview.htm",
                "./usr/lib/lua/luci/view/ps5-manage/diagnostics_panel.htm",
                "./www/luci-static/resources/ps5-manage/network_preview.js",
                "./www/luci-static/resources/ps5-manage/api.js",
                "./www/luci-static/resources/ps5-manage/diagnostics.js",
                "./usr/share/rpcd/acl.d/luci-app-ps5-manage.json",
            ):
                member = data.getmember(name)
                if not member.isfile() or not member.size:
                    raise ValueError(f"Missing or empty file: {name}")
            for script in ("./etc/init.d/ps5-manage", "./usr/sbin/ps5-manage-doctor"):
                if not data.getmember(script).mode & 0o111:
                    raise ValueError(f"Script is not executable: {script}")
            if b"--dependencies" not in data.extractfile("./usr/sbin/ps5-manage-doctor").read():
                raise ValueError("Doctor is missing offline dependency diagnostics")
            for member in data:
                if member.isfile() and data.extractfile(member).read(4) == b"\x7fELF":
                    raise ValueError(f"Unexpected native binary in all IPK: {member.name}")
    print(f"Verified {path.name}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
        sys.exit("Expected exactly one IPK")
    check(Path(sys.argv[1]))
