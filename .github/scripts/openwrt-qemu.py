"""Boot a pinned OpenWrt image, carrying only test inputs on a read-only virtio disk."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
IMAGES = json.loads((HERE / 'openwrt-images.json').read_text())
BASELINE = ('https://github.com/J0811/ps5-manager-on-openwrt/releases/download/'
            'v0.3.5-beta.15/{arch}-ps5-manage-full_0.3.5-r1_all.ipk')
BASELINE_SHA256 = 'ccfd4c46e40cca4ce4f23e36e391bb28bf13fc21067d7adcedad24343c79f49e'
OPENWRT = 'https://downloads.openwrt.org/releases/'
MIRRORS = ('https://mirrors.ustc.edu.cn/openwrt/releases/',
           'https://mirror.accum.se/mirror/openwrt.org/releases/',
           'https://mirrors.tuna.tsinghua.edu.cn/openwrt/releases/')


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def fetch(path, url, expected):
    if path.exists():
        if digest(path) != expected:
            raise ValueError(f'Incorrect SHA-256 for {path.name}')
        return path
    # A failing CDN edge may repeatedly truncate the same kernel. Only
    # pinned firmware images have alternate origins, never GitHub assets.
    sources = [url]
    if url.startswith(OPENWRT):
        sources.extend(base + url[len(OPENWRT):] for base in MIRRORS)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        part = Path(folder) / path.name
        options = ['curl', '-q', '-fsSL', '--http1.1', '--proto', '=https',
                   '--proto-redir', '=https', '--connect-timeout', '20', '--max-time', '120']
        if len(sources) == 1:
            options.extend(['--retry', '3', '--retry-all-errors', '--retry-max-time', '240'])
        for index, source in enumerate(sources):
            try:
                subprocess.run([*options, '-o', str(part), source], check=True)
                break
            except subprocess.CalledProcessError:
                if index + 1 == len(sources):
                    raise
                print(f'Retrying {path.name} from {sources[index + 1]}', flush=True)
        if digest(part) != expected:
            raise ValueError(f'Incorrect SHA-256 for {path.name}')
        part.replace(path)
    return path


def run_console(cmd, command, lan, run_client=None, *, minimal=False):
    # Do not forward ports or mount a runner directory in the guest.
    marker = secrets.token_hex(16).encode()
    label = 'client' if minimal else 'guest'
    deadline = time.monotonic() + (60 if minimal else 180)
    state = 'boot'
    recent = partial = b''
    with subprocess.Popen(cmd, pass_fds=(lan.fileno(),), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, bufsize=0) as vm, selectors.DefaultSelector() as events:
        events.register(vm.stdout, selectors.EVENT_READ)
        try:
            while time.monotonic() < deadline:
                if not events.select(timeout=2):
                    continue
                chunk = os.read(vm.stdout.fileno(), 8192)
                if not chunk:
                    raise RuntimeError('VM exited without a test result')
                recent = recent[-1024:] + chunk
                # Prefix console lines so they cannot be interpreted as Actions commands.
                lines = (partial + chunk).split(b'\n')
                partial = lines.pop()
                for line in lines:
                    if line.strip():
                        print(label, '|', line.decode('utf-8', 'replace').replace('\r', ''), flush=True)
                    if line.strip() == b'RUN_LAN_CLIENT' and run_client:
                        run_client()
                        run_client = None
                        vm.stdin.write(b'LAN_CLIENT_OK\n')
                if state == 'boot' and b'activate this console' in recent:
                    vm.stdin.write(b'\n')
                    state = 'login'
                prompt = rb'~ # ' if minimal else rb'root@[^\r\n]+# '
                if state in ('boot', 'login') and re.search(prompt, recent):
                    # BusyBox can still be switching the console to line-editing mode.
                    time.sleep(2)
                    vm.stdin.write(f'  {command}; echo {marker.decode()}-$?\n'.encode())
                    state = 'test'
                    deadline = time.monotonic() + (60 if minimal else 1500)
                result = re.search(marker + rb'-(\d+)[\r\n]', recent)
                if result:
                    if result[1] != b'0':
                        raise RuntimeError(f'OpenWrt {label} test failed')
                    if run_client:
                        raise RuntimeError('Skipped LAN DNS tests')
                    return
            raise TimeoutError(f'OpenWrt {state} timed out')
        finally:
            vm.terminate()
            try:
                vm.wait(5)
            except subprocess.TimeoutExpired:
                vm.kill()


def test(args, work):
    arm = args.arch == 'arm64'
    target, cpu, tty = ('armsr/armv8', 'aarch64', 'ttyAMA0') if arm else ('x86/64', 'x86_64', 'ttyS0')
    cache = args.cache or work
    version = args.version
    prefix = f"openwrt-{version}-{target.replace('/', '-')}-generic-"
    url = f'{OPENWRT}{version}/targets/{target}/'
    images = {name: fetch(cache / (prefix + name), url + prefix + name, sha)
              for name, sha in IMAGES[version][args.arch].items()}
    disk = work / 'root.img'
    with gzip.open(images['ext4-rootfs.img.gz']) as src, disk.open('wb') as dst:
        shutil.copyfileobj(src, dst)
    client_disk = work / 'client.img'
    full = not version.startswith('25.12.')
    if full:
        shutil.copyfile(disk, client_disk)
    if shutil.which('resize2fs'):
        with disk.open('r+b') as f:
            f.truncate(512 * 1024**2)
        subprocess.run(['resize2fs', '-f', str(disk)], check=True)

    drive = work / 'tests.tar'
    arguments = f'{version} {target} {cpu}'
    with tarfile.open(drive, 'w', format=tarfile.GNU_FORMAT) as payload:
        payload.add(HERE / 'openwrt-guest.sh', arcname='openwrt-guest.sh')
        if full:
            match = re.fullmatch(rf'{args.arch}-ps5-manage-full_(\d+\.\d+\.\d+-r\d+)_all\.ipk',
                                 args.package.name)
            if not match:
                raise ValueError(f'Wrong IPK for {args.arch}')
            print(f'Testing {args.package.name} SHA256 {digest(args.package)}', flush=True)
            print(f'Installer SHA256 {digest(args.installer)}', flush=True)
            arguments += ' ' + match[1]
            payload.add(args.package, arcname='candidate.ipk')
            payload.add(args.installer, arcname='install.sh')
            baseline_url = BASELINE.format(arch=args.arch)
            original = fetch(cache / baseline_url.rsplit('/', 1)[1], baseline_url, BASELINE_SHA256)
            payload.add(original, arcname='baseline.ipk')
            payload.add(HERE / 'openwrt-luci.py', arcname='openwrt-luci.py')
            payload.add(HERE / 'openwrt-client.sh', arcname='openwrt-client.sh')

    def command(image, link, client=False):
        boot = f'root=/dev/vda rootwait rw console={tty},115200 loglevel=4'
        if client:
            boot += ' init=/bin/sh'
        return [f'qemu-system-{cpu}', '-machine', 'virt' if arm else 'pc',
                '-cpu', 'cortex-a57' if arm else 'max', '-m', '256' if client else '1024', '-smp', '2',
                '-display', 'none', '-serial', 'stdio', '-monitor', 'none', '-no-reboot',
                '-kernel', str(images['kernel.bin']), '-append', boot,
                '-drive', f'if=virtio,format=raw,file={image}',
                '-drive', f'if=virtio,format=raw,readonly=on,file={drive}',
                # Direct kernel boot needs no PXE ROM (absent on minimal ARM runners).
                '-netdev', f'socket,id=lan,fd={link.fileno()}',
                '-device', f'virtio-net-pci,netdev=lan,romfile=,mac=52:54:00:11:22:{1+client:02}']

    # The isolated LAN connects only the two virtio NICs. Only the router
    # gets a second interface for package downloads. Neither VM forwards ports.
    router, peer = socket.socketpair()
    with router, peer:
        def client():
            # This guest uses the same verified image without starting procd,
            # DHCP or dnsmasq. OpenWrt creates device nodes in userspace.
            setup = ('mount -t sysfs sysfs /sys && '
                     'mknod /dev/vdb b $(tr : " " </sys/block/vdb/dev) && '
                     'tar xf /dev/vdb openwrt-client.sh && sh openwrt-client.sh')
            run_console(command(client_disk, peer, True), setup, peer, minimal=True)
            peer.close()  # Let the router see link closure after the last client check.

        cmd = command(disk, router) + ['-netdev', 'user,id=wan',
                                      '-device', 'virtio-net-pci,netdev=wan,romfile=']
        run_console(cmd, f'cd /tmp && tar xf /dev/vdb && sh openwrt-guest.sh {arguments}',
                    router, client if full else None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', choices=IMAGES, required=True)
    parser.add_argument('--arch', choices=['arm64', 'x86_64'], required=True)
    parser.add_argument('--cache', type=Path, help='Existing directory for SHA-256 checked downloads')
    parser.add_argument('--installer', type=Path, help='Release install.sh (required for IPK tests)')
    parser.add_argument('package', type=Path)
    args = parser.parse_args()
    if not args.version.startswith('25.12.') and not (args.installer and args.installer.is_file()):
        parser.error('--installer must point to the matching install.sh for IPK tests')
    with tempfile.TemporaryDirectory() as tmp:
        test(args, Path(tmp))
