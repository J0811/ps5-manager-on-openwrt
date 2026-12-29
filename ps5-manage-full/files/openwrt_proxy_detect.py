"""Read-only discovery of configured OpenWrt explicit proxies on 127.0.0.1.

Only request individual public UCI options. Never parse subscription files,
node definitions, credentials, or the generated core configuration.
"""
import os
import socket
import subprocess
import time


DISCOVERY_SECONDS = 1.5


def _remaining(deadline, maximum):
    if deadline is None:
        return maximum
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(left, maximum)


def _output(*args, deadline=None, data=None):
    timeout = _remaining(deadline, 1)
    try:
        return subprocess.check_output(
            args, env={'PATH': '/sbin:/usr/sbin:/bin:/usr/bin', 'LC_ALL': 'C'},
            stderr=subprocess.DEVNULL, timeout=timeout, text=True, input=data,
        ).strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return ''


def _port(value):
    s = str(value or '')
    if s.isascii() and s.isdigit() and len(s) <= 5 and 0 < int(s) <= 65535:
        return int(s)
    return None


def _listeners(deadline=None):
    """Map possible IPv4 loopback TCP listeners to their owner PIDs."""
    listeners = {}
    for line in _output('netstat', '-lnpt', deadline=deadline).splitlines():
        fields = line.split()
        if len(fields) < 7 or fields[0] not in ('tcp', 'tcp6') or fields[5] != 'LISTEN':
            continue
        host, _, raw = fields[3].rpartition(':')
        port = _port(raw)
        if not port or host not in ('127.0.0.1', '0.0.0.0', '::', '[::]', '::ffff:127.0.0.1'):
            continue
        pid = fields[6].partition('/')[0]
        listeners.setdefault(port, set()).add(pid if pid.isascii() and pid.isdigit() else None)
    # Fail closed when ownership is unavailable or ambiguous.
    return {port: next(iter(pids)) for port, pids in listeners.items() if len(pids) == 1 and None not in pids}


def _owner(pid):
    try:
        exe = os.readlink('/proc/%s/exe' % pid)
        name = os.path.basename(exe)
        if exe.startswith(('/etc/openclash/', '/tmp/etc/openclash/')):
            return 'openclash' if name in ('clash', 'clash_meta', 'clash_tun', 'clash-meta', 'mihomo') else None
        if name == 'mihomo':
            return 'mihomo'
        if name in ('sing-box', 'xray', 'naive', 'ssr-local', 'sslocal', 'hysteria'):
            # PassWall and PassWall2 launch shared cores via separate symlink
            # directories. Check just the argv[0] prefix, never arguments.
            with open('/proc/%s/cmdline' % pid, 'rb', buffering=0) as stream:
                prefix = bytearray()
                for _ in range(len(b'/tmp/etc/passwall2/bin/')):
                    char = stream.read(1)
                    if char in (b'', b'\0'):
                        break
                    prefix.extend(char)
            for package in ('passwall', 'passwall2'):
                if prefix.startswith(('/tmp/etc/%s/bin/' % package).encode()):
                    return package
            if name == 'sing-box':
                return 'singbox'
    except OSError:
        pass
    return None


def _reachable(port, mode, deadline=None):
    try:
        timeout = _remaining(deadline, 0.3)
        stop = time.monotonic() + timeout
        with socket.create_connection(('127.0.0.1', port), timeout=timeout) as conn:
            conn.settimeout(_remaining(stop, 0.3))
            if mode == 'socks5':
                # No-auth greeting only. No CONNECT, target address or DNS.
                conn.sendall(b'\x05\x01\x00')
                for expected in (b'\x05', b'\x00'):
                    conn.settimeout(_remaining(stop, 0.3))
                    if conn.recv(1) != expected:
                        return False
                return True
            # No target or Host. Reject authentication challenges and
            # non-HTTP services without forwarding a request off the router.
            conn.sendall(b'OPTIONS * HTTP/1.0\r\n\r\n')
            reply = b''
            while b'\n' not in reply and len(reply) < 128:
                conn.settimeout(_remaining(stop, 0.3))
                chunk = conn.recv(128 - len(reply))
                if not chunk:
                    break
                reply += chunk
            status = reply.partition(b'\n')[0].split()
            return (len(status) >= 2 and status[0] in (b'HTTP/1.0', b'HTTP/1.1')
                    and status[1] in (b'200', b'204', b'400', b'403', b'405', b'501'))
    except OSError:
        return False


def _clash(get, section, excluded):
    blocked = {_port(str(get(section + key) or '').rpartition(':')[2]) for key in excluded}
    for key in ('mixed_port', 'socks_port', 'http_port'):
        port = _port(get(section + key))
        if port and port not in blocked:
            yield port, 'http' if key == 'http_port' else 'socks5'


def _socks_sections(package, deadline):
    # Older UCI versions skip missing values in batch get. Ask for these
    # individual options only, then group by the returned section name.
    options = ('enabled', 'port', 'http_port')
    data = ''.join('show %s.@socks[%d].%s\n' % (package, i, key)
                   for i in range(16) for key in options)
    output = _output('/sbin/uci', '-q', 'batch', data=data + 'exit\n', deadline=deadline)
    sections = {}
    for line in output.splitlines():
        name, _, value = line.partition('=')
        section, _, key = name.rpartition('.')
        if section.startswith(package + '.') and key in options:
            sections.setdefault(section, {})[key] = value.strip("'")
    return sections.values()


def _passwall(get, package, batch):
    section = package + '.@global[0].'
    if get(section + 'enabled') == '1':
        for key, mode in (('node_socks_port', 'socks5'), ('node_http_port', 'http')):
            yield _port(get(section + key) or get(section + 'tcp_' + key)), mode
    if get(section + 'socks_enabled') == '1':
        # Independent SOCKS services may run even if routing is disabled.
        if batch:
            for service in batch(package):
                if service.get('enabled') == '1':
                    yield _port(service.get('port')), 'socks5'
                    yield _port(service.get('http_port')), 'http'
            return
        for i in range(16):
            service = '%s.@socks[%d]' % (package, i)
            if get(service) != 'socks':
                break
            if get(service + '.enabled') == '1':
                yield _port(get(service + '.port')), 'socks5'
                yield _port(get(service + '.http_port')), 'http'


def _configured(get, choice, batch):
    if choice in (None, 'openclash') and get('openclash.config.enable') == '1':
        # OpenClash's proxy_port is REDIR, not HTTP.
        yield 'openclash', 'OpenClash', _clash(
            get, 'openclash.config.', ('proxy_port', 'tproxy_port', 'dns_port', 'cn_port'))
    for package, label in (('passwall', 'PassWall'), ('passwall2', 'PassWall2')):
        if choice in (None, package):
            yield package, label, _passwall(get, package, batch)
    if (choice in (None, 'mihomo') and get('nikki.config.enabled') == '1'
            and get('nikki.config.core_only') != '1'):
        yield 'mihomo', 'Nikki (Mihomo)', _clash(
            get, 'nikki.mixin.', ('redir_port', 'tproxy_port', 'dns_listen', 'api_listen'))
    if choice not in (None, 'singbox'):
        return
    port = _port(get('homeproxy.infra.mixed_port'))
    if not port:
        return
    # HomeProxy can run a server alone, with the client explicitly disabled.
    custom = get('homeproxy.config.routing_mode') == 'custom'
    if get('homeproxy.routing.default_outbound' if custom else 'homeproxy.config.main_node') == 'nil':
        return
    if all(port != _port(get('homeproxy.infra.' + key))
           for key in ('redirect_port', 'tproxy_port', 'dns_port')):
        yield 'singbox', 'HomeProxy (sing-box)', [(port, 'socks5')]


def discover(get=None, choice=None):
    """List verified services, restrict to one provider or stop at the first for auto."""
    deadline = time.monotonic() + DISCOVERY_SECONDS

    def read(key):
        if get is None:
            return _output('/sbin/uci', '-q', 'get', key, deadline=deadline)
        _remaining(deadline, 1)
        return get(key)

    results = []
    try:
        listeners = _listeners(deadline)
        if not listeners:
            return []
        batch = (lambda package: _socks_sections(package, deadline)) if get is None else None
        for provider, label, candidates in _configured(read, None if choice == 'auto' else choice, batch):
            for port, mode in candidates:
                _remaining(deadline, 1)
                pid = listeners.get(port)
                if not pid or port in (53, 5353) or _owner(pid) != provider:
                    continue
                if _reachable(port, mode, deadline):
                    results.append(dict(id=provider, label=label, mode=mode, port=port))
                    if choice == 'auto':
                        return results
                    break
    except TimeoutError:
        pass  # Retain only providers already verified within the shared budget.
    return results

