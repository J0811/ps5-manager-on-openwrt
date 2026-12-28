"""Local OpenWrt network checks and bounded recovery for ps5-manage only."""
import errno
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

CONFIG = Path('/etc/config/ps5-manage')
STORE = Path('/etc/ps5-manage/.network')
SOCKET = '/var/run/ps5-manage/luci.sock'
DEFAULT_DNS = 15353
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError,
          http.client.HTTPException)


def run(*cmd):
    # Older LuCI workers can omit /sbin from PATH. Only use OpenWrt system
    # directories, independent of the web server's environment.
    return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=4,
                                   env={'PATH': '/sbin:/usr/sbin:/bin:/usr/bin'}).strip()


def option(key, default=''):
    try:
        return run('uci', '-q', 'get', 'ps5-manage.main.' + key) or default
    except subprocess.CalledProcessError:
        return default


def probe(host, port):
    """Check both transports independently. Do not listen, reuse, send or receive."""
    states = {}
    for name, kind in [('tcp', socket.SOCK_STREAM), ('udp', socket.SOCK_DGRAM)]:
        try:
            with socket.socket(socket.AF_INET, kind) as sock:
                sock.bind((host, port))
            states[name] = 'free'
        except OSError as exc:
            states[name] = 'conflict' if exc.errno == errno.EADDRINUSE else 'unknown'
    return states


def check_ports(port):
    if not 1 <= port <= 65535:
        raise ValueError('port')
    host = option('host_ip')
    if not host:
        lan = json.loads(run('ubus', 'call', 'network.interface.lan', 'status'))
        host = lan['ipv4-address'][0]['address']
    address = ipaddress.IPv4Address(host)
    if address.is_unspecified or address.is_multicast:
        raise ValueError('lan')
    reserved = {int(option(name + '_port', default)) for name, default in
                [('admin', 8443), ('repo', 8080), ('manual', 9443)]}
    states = probe(host, port)
    # The recommendation is advisory. Bind both sockets again at application time.
    candidates = (p for p in range(DEFAULT_DNS, DEFAULT_DNS + 32) if p not in reserved)
    suggested = next((p for p in candidates if set(probe(host, p).values()) == {'free'}), 0)
    return dict(ok=True, **states, recommended=suggested, configured=int(option('dns_port', DEFAULT_DNS)))


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def revision(raw):
    return hashlib.sha256(raw).hexdigest()


def directory():
    STORE.mkdir(mode=0o700, exist_ok=True)
    if STORE.is_symlink() or STORE.stat().st_uid != os.geteuid():
        raise ValueError('invalid state directory')
    STORE.chmod(0o700)


def read_saved(path):
    return path.read_bytes() if path.is_file() and not path.is_symlink() else None


def update(expected, action, mode=None):
    """Keep exactly two verified, root-only snapshots. Never overwrite a newer edit."""
    directory()
    good, previous = STORE / 'last-good', STORE / 'previous'
    with (STORE / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        raw = CONFIG.read_bytes()
        if not raw or CONFIG.is_symlink() or revision(raw) != expected or run('uci', 'changes', 'ps5-manage'):
            return {'ok': False, 'error': '配置已变化或有未提交的修改，请刷新后重试'}
        saved = read_saved(good)
        if action == 'confirm':
            if raw != saved:
                if saved:
                    atomic(previous, saved)
                atomic(good, raw)
            metadata = (expected + ' ' + mode).encode()
            if read_saved(STORE / 'verified-mode') != metadata:
                atomic(STORE / 'verified-mode', metadata)
            return {'ok': True}
        if action == 'auto':
            if not saved or saved == raw:
                return {'ok': False, 'error': '没有其他可恢复配置'}
            # Never silently re-enable gateway control after the user turned it off.
            verified = read_saved(STORE / 'verified-mode')
            if mode != 'gateway' and verified not in (
                    (revision(saved) + ' management').encode(), (revision(saved) + ' observe').encode()):
                return {'ok': False, 'error': '非网关模式需要手动确认恢复'}
        elif action == 'rollback':
            if saved == raw:
                saved = read_saved(previous)
        else:
            raise ValueError('action')
        if not saved or raw == saved:
            return {'ok': False, 'error': '没有其他已验证的网络配置可恢复'}
        if CONFIG.read_bytes() != raw:
            return {'ok': False, 'error': '配置已更改，请重新读取'}
        atomic(CONFIG, saved)
        try:
            run('ubus', 'call', 'service', 'event',
                '{"type":"config.change","data":{"package":"ps5-manage"}}')
        except ERRORS:
            if CONFIG.read_bytes() == saved:
                atomic(CONFIG, raw)
            raise
        return {'ok': True, 'reloading': True}


def health():
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        sock.connect(SOCKET)
        sock.sendall(b'GET /api/openwrt/health HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n')
        with http.client.HTTPResponse(sock) as response:
            response.begin()
            if response.status != 200 or not 0 < (response.length or 0) < 4096:
                raise ValueError('health response')
            return json.loads(response.read())


def listeners_ready(state):
    # A different daemon accepting TCP connections on the chosen port is
    # not evidence of a healthy instance. Match /proc listener inodes to procd.
    address = socket.inet_aton(state['host'])[::-1].hex().upper()
    listeners = {}
    for line in Path('/proc/net/tcp').read_text().splitlines()[1:]:
        parts = line.split()
        if parts[3] == '0A':
            listeners[parts[1]] = 'socket:[' + parts[9] + ']'
    for suffix, port in zip(('', '-repo', '-host'), state['ports']):
        inode = listeners.get(f'{address}:{port:04X}')
        if not inode:
            return False
        name = 'ps5-manage' + suffix
        service = json.loads(run('ubus', 'call', 'service', 'list', json.dumps({'name': name})))[name]
        pids = [v['pid'] for k, v in service['instances'].items() if k != 'network_check' and v.get('running')]
        if not any(os.readlink(fd) == inode for pid in pids for fd in Path(f'/proc/{pid}/fd').iterdir()):
            return False
    return True


def verify(expected, mode):
    """Transient procd instance. A reboot with identical UCI must not cycle configs."""
    deadline = time.monotonic() + 75
    first_failure = None
    while time.monotonic() < deadline:
        if revision(CONFIG.read_bytes()) != expected:
            return
        try:
            state = health()
            if state['revision'] == expected:
                if not state['ok']:
                    if first_failure is None:
                        first_failure = time.monotonic()
                    if time.monotonic() - first_failure >= 20:
                        break
                elif listeners_ready(state):
                    if update(expected, 'confirm', mode)['ok']:
                        return
        except ERRORS:
            pass  # procd may still be replacing the previous process
        time.sleep(1)
    result = update(expected, 'auto', mode)
    run('logger', '-t', 'ps5-manage', 'Network validation failed. ' +
        ('Restoring verified settings.' if result['ok'] else 'Check network settings in LuCI.'))


if __name__ == '__main__':
    try:
        if sys.argv[1] == 'verify':
            verify(sys.argv[2], sys.argv[3])
            sys.exit(0)
        if sys.argv[1] == 'ports':
            result = check_ports(int(sys.argv[2]))
        elif sys.argv[1] == 'rollback':
            result = update(revision(CONFIG.read_bytes()), 'rollback')
        else:
            raise ValueError('action')
    except ERRORS:
        result = {'ok': False, 'error': '网络配置检查失败，请确认 LAN 地址、服务及配置状态'}
    print(json.dumps(result, ensure_ascii=False))
