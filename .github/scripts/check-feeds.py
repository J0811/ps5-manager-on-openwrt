"""Read-only monitoring of the shared OpenWrt 24.10 feeds. No package is installed."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import zlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


ROOT = Path(__file__).resolve().parents[2]
OFFICIAL = 'https://downloads.openwrt.org/releases/packages-24.10'
MIRROR = 'https://mirrors.aliyun.com/openwrt/releases/packages-24.10'
GENERIC = 'aarch64_generic'
ARCHES = (GENERIC, 'x86_64', 'aarch64_cortex-a53', 'aarch64_cortex-a72')
CRYPTO = 'python3-cryptography'
# Direct dependencies plus the Python and OpenSSL components of the fallback.
# libc and kernel modules are firmware-specific and checked at install time.
REQUIRED = {
    'base': {'ca-bundle', 'libopenssl3', 'libopenssl-legacy', 'openssl-util', 'nftables'},
    'luci': {'luci-compat', 'luci-lua-runtime', 'luci-lib-nixio', 'luci-lib-jsonc'},
    'packages': {'python3', 'python3-sqlite3', 'python3-openssl', 'python3-light',
                 'python3-cffi', 'python3-email', 'python3-urllib', 'conntrack', 'curl'},
}
# https://github.com/openwrt/keyring/blob/fbae29d730f81c892f52e0ff00fe867444aeeae6/usign/d310c6f2833e97f7
# Pin both the usign algorithm/key ID (10 bytes) and the 24.10 public key.
KEY = base64.b64decode('RWTTEMbygz6X95lKDAulctZy3aj15823THXfyrfXgwGbxZlXBd2brNcw')
MAX_SIZE = 8 * 1024 * 1024


class FeedError(Exception):
    """Only locally defined text may appear in Actions annotations."""


def fetch(url):
    # File output lets curl truncate partial downloads when retrying.
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / 'download'
        result = subprocess.run([
            'curl', '-qfsL', '--http1.1', '--proto', '=https', '--proto-redir', '=https',
            '--connect-timeout', '10', '--max-time', '45', '--max-filesize', str(MAX_SIZE),
            '--retry', '2', '--retry-all-errors', '--retry-max-time', '90',
            '-o', str(target), url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise FeedError('download failed')
        return target.read_bytes()


def signed_index(url):
    with gzip.GzipFile(fileobj=io.BytesIO(fetch(url + 'Packages.gz'))) as stream:
        data = stream.read(MAX_SIZE + 1)
    if not data or len(data) > MAX_SIZE:
        raise FeedError('invalid index size')
    lines = fetch(url + 'Packages.sig').splitlines()
    if len(lines) != 2:
        raise FeedError('invalid signature file')
    signature = base64.b64decode(lines[1], validate=True)
    if len(signature) != 74 or signature[:10] != KEY[:10]:
        raise FeedError('unexpected signing key or signature format')
    Ed25519PublicKey.from_public_bytes(KEY[10:]).verify(signature[10:], data)
    return data.decode('utf-8')


def check_ipk(url, arch, entry, pin):
    version = entry.get('Version', '')
    filename = f'{CRYPTO}_{version}_{arch}.ipk'
    digest = entry.get('SHA256sum', '')
    size = int(entry.get('Size', 0))
    if (entry.get('Architecture') != arch or not re.fullmatch(r'[0-9A-Za-z.+~-]+', version)
            or entry.get('Filename') != filename or not 0 < size <= MAX_SIZE
            or not re.fullmatch(r'[0-9a-f]{64}', digest)):
        raise FeedError('invalid cryptography package metadata')
    if pin and (digest != pin or version != '41.0.7-r1'):
        raise FeedError('mirror differs from the approved fallback')
    body = fetch(url + filename)
    if len(body) != size or hashlib.sha256(body).hexdigest() != digest:
        raise FeedError('IPK size or digest mismatch')


def inspect(arch, feed, pin=None):
    """Return missing dependencies only after a successful signed-index check."""
    url = f'{MIRROR if pin else OFFICIAL}/{arch}/{feed}/'
    available = set()
    crypto = None
    for block in signed_index(url).split('\n\n'):
        entry = dict(line.split(': ', 1) for line in block.splitlines() if ': ' in line)
        if entry.get('Package') == CRYPTO:
            if crypto is not None:
                raise FeedError('ambiguous cryptography package')
            crypto = entry
        if entry.get('Architecture') in ('all', arch):
            available.add(entry.get('Package'))
            if 'nftables' in entry.get('Provides', '').split(', '):
                available.add('nftables')
    missing = set() if pin else REQUIRED[feed] - available
    if feed == 'packages':
        if crypto is None:
            missing.add(CRYPTO)
        else:
            check_ipk(url, arch, crypto, pin)
    return missing


def probe(task):
    try:
        return inspect(*task)
    except FeedError as exc:
        return str(exc)
    except InvalidSignature:
        return 'signature verification failed'
    except (ValueError, EOFError, OSError, zlib.error):
        return 'invalid or unreadable feed'


def fallback_policy():
    template = (ROOT / 'scripts/install.sh.in').read_text()
    pin, = re.findall(r'^FALLBACK_SHA=([0-9a-f]{64})$', template, re.M)
    until, = re.findall(r'^FALLBACK_UNTIL=(\d{10})$', template, re.M)
    return pin, int(until)


def main():
    pin, until = fallback_policy()
    tasks = [(arch, feed, None) for arch in ARCHES for feed in REQUIRED]
    tasks.append((GENERIC, 'packages', pin))
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = dict(zip(tasks, pool.map(probe, tasks)))
    remaining = until - time.time()
    expires = datetime.fromtimestamp(until, timezone.utc).date()
    lines = ['## OpenWrt 24.10 signed feeds', '',
             'Official sources take priority. Only generic ARM64 has a fallback.',
             'The Cortex-A53 and Cortex-A72 feeds are monitored for information only.',
             f'Fallback review deadline: {expires} UTC.', '',
             '| Package architecture | Feed | Result |', '|---|---|---|']
    failed = False
    for (arch, feed, digest), result in results.items():
        name = 'fallback' if digest else feed
        warning = False
        if isinstance(result, str):
            status = result
        elif result:
            status = 'missing ' + ', '.join(sorted(result))
            warning = (not digest and arch == GENERIC and result == {CRYPTO}
                       and results[(GENERIC, 'packages', pin)] == set() and remaining > 0)
            if warning:
                status += ' (verified fallback available)'
        elif digest and remaining <= 0:
            status = 'fallback expired'
        elif digest and remaining < 14 * 86400:
            status, warning = 'fallback verified, review due within 14 days', True
        else:
            status = 'OK'
            if feed == 'packages' and not digest:
                status += ' (official cryptography IPK verified, no fallback needed)'
                if arch == GENERIC:
                    print('::notice::Official generic ARM64 package available. The installer can use the live feed.')
        if not status.startswith('OK'):
            warning |= arch not in (GENERIC, 'x86_64')
            failed |= not warning
            print(f'::{"warning" if warning else "error"}::{arch} {name} - {status}')
        lines.append(f'| {arch} | {name} | {status} |')
    report = '\n'.join(lines)
    print(report)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            print(report, file=summary)
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
