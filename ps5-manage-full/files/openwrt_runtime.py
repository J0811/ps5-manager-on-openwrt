"""OpenWrt adaptations for the packaged upstream server."""
from functools import lru_cache
import ipaddress
import json
import logging
import os
from pathlib import Path
import secrets
import socketserver
import subprocess
import tempfile
import threading
import time

from dns_service import LimitedThreads
from policy import Firewall, LOCAL_DOMAINS, validate_config

SOCKET = Path('/var/run/ps5-manage/luci.sock')


@lru_cache(maxsize=1)
def _luci_languages(inode, modified_ns):
    """Cache only committed LuCI language metadata, never an HTTP preference."""
    result = subprocess.run(['/sbin/uci', '-q', 'show', 'luci'], check=True, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=2)
    language, installed = 'auto', set()
    for line in result.stdout.splitlines():
        key, _, value = line.partition('=')
        if key == 'luci.main.lang':
            language = value.strip("'").lower() or 'auto'
        elif key.startswith('luci.languages.'):
            installed.add(key.split('.', 2)[2].lower())
    return language, frozenset(installed)


def web_index(headers):
    """Mirror LuCI's request language selection for the standalone page."""
    try:
        config = os.stat('/etc/config/luci')
        language, installed = _luci_languages(config.st_ino, config.st_mtime_ns)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        language, installed = 'en', ()
    if language == 'auto':
        # LuCI walks the request in order, trying the region before the base tag.
        for entry in headers.get('Accept-Language', '').split(','):
            tag = entry.partition(';')[0].strip().lower().split('-')
            if '_'.join(tag[:2]) in installed or tag[0] in installed:
                language = tag[0]
                break
    code = language.replace('_', '-').partition('-')[0]
    return {'zh': 'index.html', 'ja': 'index.ja.html'}.get(code, 'index.en.html')


def _secret(path, value):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as tmp:
        tmp.write(value)
    os.replace(tmp.name, path)


def credentials(data, make_credentials):
    # Keep existing installations intact. Never log the initial password.
    path = data / 'credentials.json'
    if not path.exists():
        password = secrets.token_urlsafe(20)
        encoded = make_credentials(password)
        _secret(data / 'initial-password', password + '\n')
        _secret(path, json.dumps(encoded) + '\n')
    return json.loads(path.read_text())


def units(app):
    cached = getattr(app, '_units', None)
    now = time.monotonic()
    if cached and now - cached[0] < 10:
        return cached[1]
    result = {}
    for role, suffix in [('server', ''), ('host', '-host'), ('repo', '-repo')]:
        name = 'ps5-manage' + suffix
        try:
            query = subprocess.run(['ubus', 'call', 'service', 'list', json.dumps({'name': name})],
                                   capture_output=True, text=True, check=True, timeout=3)
            instances = json.loads(query.stdout).get(name, {}).get('instances', {})
            active = any(item.get('running') for key, item in instances.items() if key != 'network_check')
            state = 'active' if active else 'inactive'
        except (OSError, subprocess.SubprocessError, ValueError):
            state = 'unknown'
        result[role] = {'name': name, 'state': state}
    app._units = now, result
    return result


class LocalServer(LimitedThreads, socketserver.UnixStreamServer):
    SLOTS = 16

    def server_close(self):
        super().server_close()
        SOCKET.unlink(missing_ok=True)


def start_bridge(admin, handler):
    # Use a separate handler on a root-only local socket. The public HTTPS
    # handler always requires upstream's own credentials and session.
    class LuCIHandler(handler):
        def do_GET(self):
            # Never expose the network revision on the unauthenticated HTTPS endpoint.
            if self.path == '/api/openwrt/health':
                engine = self.server.app.engine
                fw = engine.firewall
                settings = self.server.app.settings
                return self.send_body(200, {
                    'revision': os.getenv('PS5_MANAGE_REVISION', ''),
                    'ok': not (engine.gateway_error or fw.console_error),
                    'host': fw.host_ip,
                    'ports': [settings.admin_port, settings.repo_port, settings.https_port],
                })
            return super().do_GET()

        def guard(self):
            return self.path.startswith('/api/')

        def require_session(self, write=False):
            return {'csrf': ''}

        def serve_static(self):
            self.send_body(404, {'error': '上游未提供此接口'})

    def handle(conn, address, listener):
        # Share the application, sessions, jobs and storage with the HTTPS UI.
        LuCIHandler(conn, ('local', 0), admin)

    SOCKET.parent.mkdir(mode=0o700, exist_ok=True)
    if SOCKET.parent.is_symlink() or SOCKET.parent.stat().st_uid != 0:
        raise RuntimeError('invalid LuCI socket directory')
    SOCKET.parent.chmod(0o700)
    SOCKET.unlink(missing_ok=True)
    bridge = LocalServer(str(SOCKET), handle)
    SOCKET.chmod(0o600)
    threading.Thread(target=bridge.serve_forever, daemon=True).start()
    return bridge


def dns_check(host, port):
    """Check both real listeners before routing even one client packet to them."""
    import dns.message
    import dns.query
    import dns.rdatatype
    for ask in (dns.query.udp, dns.query.tcp):
        reply = ask(dns.message.make_query(LOCAL_DOMAINS[0], 'A'), host, port=port, timeout=2)
        if not any(item.address == host for rr in reply.answer
                   if rr.rdtype == dns.rdatatype.A for item in rr):
            raise ValueError('incorrect policy DNS answer')


def start_gateway(engine, start_dns, initialize):
    """Failure here must never prevent LuCI or the admin HTTPS service starting."""
    fw = engine.firewall
    servers = []
    try:
        if fw.console_error:
            raise ValueError(fw.console_error)
        if fw.gateway_dns:
            fw.dns_state = 'error'
            servers = start_dns(engine, fw.host_ip, fw.dns)
            # The DNS handlers take the policy lock. Do not hold it while probing.
            dns_check(fw.host_ip, fw.dns)
            fw.dns_state = 'running'
        with engine.store.lock:
            if initialize(engine):
                return servers
        message = engine.gateway_error or '网关初始化失败'
    except Exception as exc:
        message = fw.console_error or (
            f'策略 DNS {fw.dns} 启动失败，请检查 TCP 和 UDP 占用或更换端口（{type(exc).__name__}）')
    for server in servers:
        server.shutdown()
        server.server_close()
    if fw.gateway_dns:
        fw.dns_state = 'error'
    if fw.mode == 'gateway':
        try:
            fw.retire()
        except Exception:
            message += '。旧规则清理失败，请核对 ps5guard'
    engine.last_error = engine.gateway_error = message
    logging.error('%s', message)
    return []


def ipv6_risk(ctx):
    """Only report evidence local to this router. Another RA can select a different gateway."""
    evidence = []
    unknown = False
    try:
        forwarding = ctx.probes.read_text('/proc/sys/net/ipv6/conf/all/forwarding').strip()
        if forwarding == '1':
            evidence.append('本机已开启 IPv6 转发')
        elif forwarding != '0':
            unknown = True
    except OSError:
        unknown = True
    try:
        code, routes = ctx.probes.run(['ip', '-6', 'route', 'show', 'default'])
        if code:
            unknown = True
        elif routes.strip():
            evidence.append('本机存在 IPv6 默认路由')
    except (OSError, subprocess.SubprocessError):
        unknown = True
    if evidence:
        return dict(status='warn', code='ipv6_possible', detail='；'.join(evidence) +
                    '。IPv4 策略不覆盖 IPv6，尚未确认 PS5 的实际路径。',
                    fix='请核对主路由的 RA 通告和设备级 IPv6 设置。')
    return dict(status='skip', code='ipv6_unknown' if unknown else 'ipv6_unseen',
                detail=('无法完整读取本机 IPv6 状态' if unknown else '本机未见 IPv6 转发或默认路由') +
                '。其他网关路径未验证。', fix='')


class RouterFirewall(Firewall):
    """Own only inet ps5guard. Other clients and masquerading belong to OpenWrt."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        target = os.getenv('PS5_MANAGE_CONSOLE_IP')
        self.mode = os.getenv('PS5_MANAGE_NETWORK_MODE') or ('gateway' if target else 'management')
        if self.mode not in ('management', 'observe', 'gateway'):
            self.mode = 'management'
        self.observe_ip = ''
        if self.mode != 'gateway':
            target = os.getenv('PS5_MANAGE_OBSERVE_IP') if self.mode == 'observe' else None
        self.console = ''
        self.console_error = ''
        if target:
            lan = ipaddress.IPv4Network(self.lan)
            try:
                addr = ipaddress.IPv4Address(target)
            except ValueError:
                addr = None
            if (addr is None or addr not in lan or str(addr) == self.host_ip
                    or addr.is_loopback or addr.is_multicast or addr.is_reserved or addr.packed[0] == 0
                    or addr in (lan.network_address, lan.broadcast_address)):
                # The LAN can change after a valid console was saved. Retire
                # obsolete rules but keep storage and management available.
                self.console_error = f'PS5 地址与当前局域网 {lan} 不匹配，访问限制已停用。请检查「网络与端口」。'
                logging.warning('%s', self.console_error)
            elif self.mode == 'observe':
                self.observe_ip = str(addr)
            else:
                self.console = str(addr)
        elif self.mode == 'gateway':
            self.console_error = '网关控制未指定 PS5 地址，访问限制已停用。'
        self.dns = int(os.environ['PS5_MANAGE_PORT_DNS'])
        self.manual = int(os.environ['PS5_MANAGE_PORT_HTTPS'])
        if not all(1 <= port <= 65535 for port in (self.dns, self.manual)):
            raise ValueError('invalid DNS or manual port')
        def enabled(name):
            return bool(self.console) and os.getenv('PS5_MANAGE_GATEWAY_' + name, '1') == '1'
        self.gateway_dns = enabled('DNS')
        self.gateway_manual = enabled('MANUAL')
        self.gateway_filter = enabled('FILTER')
        self.dns_state = 'disabled'
        if self.console and not any((self.gateway_dns, self.gateway_manual, self.gateway_filter)):
            self.console_error = '网关控制至少需要启用一项功能。'

    def observed_connections(self):
        """Count only this router's original-direction IPv4 flows. Never probe a host."""
        if not self.observe_ip:
            return None
        try:
            result = self.runner(['conntrack', '-L', '-f', 'ipv4', '-s', self.observe_ip],
                                 capture_output=True, text=True, check=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            return None
        lan = ipaddress.IPv4Network(self.lan)
        count = 0
        for row in result.stdout.splitlines():
            # A conntrack line also contains a reverse tuple. Use the first one only.
            fields = row.split()
            src = next((v[4:] for v in fields if v.startswith('src=')), None)
            dst = next((v[4:] for v in fields if v.startswith('dst=')), None)
            if src == self.observe_ip and dst:
                try:
                    count += int(ipaddress.IPv4Address(dst) not in lan)
                except ValueError:
                    continue
        return count

    def render(self, config, leases):
        if self.mode != 'gateway' or not self.console or self.console_error:
            return ''
        static = ', '.join(validate_config(config)['networks'])
        dynamic = ', '.join(item for _, item in sorted(self._lease_elements(leases)))
        lines = ['table inet ps5guard {']
        for name, flags, values in [('static_v4', 'interval; auto-merge', static),
                                    ('dynamic_v4', 'timeout', dynamic)]:
            lines += [f'  set {name} {{', f'    type ipv4_addr; flags {flags};']
            if values:
                lines.append(f'    elements = {{ {values} }}')
            lines.append('  }')
        match = f'iifname "{self.interface}" ip saddr {self.console}'
        if self.gateway_dns or self.gateway_manual:
            lines += ['  chain prerouting {', '    type nat hook prerouting priority dstnat - 5; policy accept;']
            if self.gateway_dns:
                for proto in ('udp', 'tcp'):
                    lines.append(f'    {match} {proto} dport 53 counter dnat ip to {self.host_ip}:{self.dns}')
            if self.gateway_manual:
                lines.append(f'    {match} ip daddr {self.host_ip} tcp dport 443 counter dnat ip to {self.host_ip}:{self.manual}')
            lines.append('  }')
        if self.gateway_filter:
            lines += [
                '  chain console_v4 {',
                f'    ip daddr {self.lan} return',
                '    meta l4proto { tcp, udp } th dport { 53, 853 } counter drop',
                '    ip daddr @static_v4 counter return',
                '    ip daddr @dynamic_v4 counter return',
                '    counter drop',
                '  }',
                '  chain forward {',
                '    type filter hook forward priority filter - 5; policy accept;',
                f'    {match} counter jump console_v4',
                '  }',
            ]
        return '\n'.join(lines + ['}', ''])

    def apply(self, config, leases):
        if self.mode != 'gateway':
            return
        if self.gateway_dns and self.dns_state != 'running':
            raise ValueError('策略 DNS 不可用，不能安装重定向')
        self._replace(self.render(config, leases))

    def retire(self):
        self._replace('')

    def _replace(self, rules):
        with self.lock:
            # A LAN change can invalidate a saved target on procd reload.
            # Retire stale rules, but leave a foreign table of the same name alone.
            tables = self._run(['nft', 'list', 'tables']).stdout.splitlines()
            if 'table inet ps5guard' in tables:
                old = self._run(['nft', '-t', 'list', 'table', 'inet', 'ps5guard']).stdout
                if not all(name in old for name in ('set static_v4', 'set dynamic_v4')):
                    raise RuntimeError('已存在其他程序的 ps5guard 表，拒绝覆盖')
                if not rules:
                    self._run(['nft', 'delete', 'table', 'inet', 'ps5guard'])
            if not rules:
                return
            # "add table" succeeds whether or not it already exists. Replace
            # in one nft transaction and keep the old policy on failure.
            script = 'add table inet ps5guard\ndelete table inet ps5guard\n' + rules
            self._run(['nft', '-c', '-f', '-'], input=script)
            self._run(['nft', '-f', '-'], input=script)

    def add_leases(self, leases, refresh=()):
        if self.gateway_filter and self.gateway_dns and self.dns_state == 'running':
            return super().add_leases(leases, refresh)

    def counters(self):
        if self.console_error:
            raise ValueError(self.console_error)
        if not self.console:
            return {}
        with self.lock:
            if getattr(self, '_json', True):
                try:
                    return json.loads(self._run(['nft', '-j', 'list', 'table', 'inet', 'ps5guard']).stdout)
                except (ValueError, subprocess.CalledProcessError):
                    self._json = False
            self._run(['nft', 'list', 'table', 'inet', 'ps5guard'])
            return {}
