"""OpenWrt adaptations for the packaged upstream server."""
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
from policy import Firewall, validate_config

SOCKET = Path('/var/run/ps5-manage/luci.sock')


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
            active = any(item.get('running') for item in instances.values())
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
        if self.mode != 'gateway' or not self.console:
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
        lines += [
            '  chain prerouting {',
            '    type nat hook prerouting priority dstnat - 5; policy accept;',
            f'    {match} udp dport 53 counter dnat ip to {self.host_ip}:{self.dns}',
            f'    {match} tcp dport 53 counter dnat ip to {self.host_ip}:{self.dns}',
            f'    {match} ip daddr {self.host_ip} tcp dport 443 counter dnat ip to {self.host_ip}:{self.manual}',
            '  }',
            '  chain console_v4 {',
            f'    ip daddr {self.lan} return',
            '    meta l4proto { tcp, udp } th dport { 53, 853 } counter drop',
            '    ip daddr @static_v4 counter return',
            '    ip daddr @dynamic_v4 counter return',
            '    counter drop',
            '  }',
            '  chain forward {',
            '    type filter hook forward priority filter - 5; policy accept;',
            f'    {match} jump console_v4',
            '  }',
        ]
        return '\n'.join(lines + ['}', ''])

    def apply(self, config, leases):
        rules = self.render(config, leases)
        if self.mode != 'gateway':
            return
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
        if self.console:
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
