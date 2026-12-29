"""Exercise router proxy discovery with synthetic UCI, netstat and socket data."""
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import ANY, MagicMock, call, mock_open, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ps5-manage-full/files'))
import openwrt_proxy_detect as proxy


def listener(port, pid=71, host='127.0.0.1', proto='tcp'):
    return f'{proto} 0 0 {host}:{port} 0.0.0.0:* LISTEN {pid}/core'


class Discovery(unittest.TestCase):
    def test_named_provider_only_and_auto_stops_after_first(self):
        config = {'openclash.config.enable': '1', 'openclash.config.mixed_port': '7001',
                  'passwall2.@global[0].enabled': '1', 'passwall2.@global[0].node_socks_port': '7002'}
        with patch.object(proxy, '_listeners', return_value={7001: '1', 7002: '2'}), \
                patch.object(proxy, '_owner', side_effect={'1': 'openclash', '2': 'passwall2'}.__getitem__), \
                patch.object(proxy, '_reachable', return_value=True):
            for choice, expected in [('auto', 'openclash'), ('passwall2', 'passwall2')]:
                read = MagicMock(side_effect=config.get)
                self.assertEqual([p['id'] for p in proxy.discover(read, choice)], [expected])
                self.assertTrue(all(c.args[0].startswith(expected + '.') for c in read.call_args_list))
            self.assertEqual(proxy.discover(config.get, 'unknown'), [])

    def test_shared_budget_for_subprocess_and_greeting(self):
        now = [0.0]
        def run(args, **kwargs):
            self.assertLessEqual(kwargs['timeout'], proxy.DISCOVERY_SECONDS - now[0])
            now[0] += 0.55
            return listener(7001) if args[0] == 'netstat' else '1'
        with patch.object(proxy.time, 'monotonic', side_effect=lambda: now[0]), \
                patch('subprocess.check_output', side_effect=run) as command:
            self.assertEqual(proxy.discover(), [])
            self.assertEqual(command.call_count, 3)
        conn = MagicMock()
        def drip(_):
            now[0] += 0.08
            return b'H'
        conn.recv.side_effect = drip
        with patch.object(proxy.time, 'monotonic', side_effect=lambda: now[0]), \
                patch('socket.create_connection') as connect:
            connect.return_value.__enter__.return_value = conn
            self.assertFalse(proxy._reachable(7001, 'http', deadline=now[0] + 0.1))
            self.assertEqual(conn.recv.call_count, 2)
            self.assertLessEqual(connect.call_args.kwargs['timeout'], 0.101)

    def test_provider_order_one_endpoint_and_only_public_fields(self):
        config = {
            'openclash.config.enable': '1', 'openclash.config.mixed_port': '7011',
            'openclash.config.socks_port': '7012', 'openclash.config.http_port': '7013',
            'passwall.@global[0].enabled': '1', 'passwall.@global[0].node_socks_port': '7014',
            'passwall2.@global[0].enabled': '1', 'passwall2.@global[0].tcp_node_http_port': '7015',
            'nikki.config.enabled': '1', 'nikki.mixin.socks_port': '7016',
            'homeproxy.infra.mixed_port': '7017',
        }
        rows = '\n'.join(listener(p, p) for p in range(7011, 7018))
        owners = {'7011': 'openclash', '7014': 'passwall', '7015': 'passwall2',
                  '7016': 'mihomo', '7017': 'singbox'}
        with patch.object(proxy, '_output', return_value=rows), \
                patch.object(proxy, '_owner', side_effect=owners.__getitem__), \
                patch.object(proxy, '_reachable', return_value=True) as probe:
            self.assertEqual(proxy.discover(config.get), [
                dict(id='openclash', label='OpenClash', mode='socks5', port=7011),
                dict(id='passwall', label='PassWall', mode='socks5', port=7014),
                dict(id='passwall2', label='PassWall2', mode='http', port=7015),
                dict(id='mihomo', label='Nikki (Mihomo)', mode='socks5', port=7016),
                dict(id='singbox', label='HomeProxy (sing-box)', mode='socks5', port=7017),
            ])
            self.assertEqual(probe.call_count, 5)

    def test_passwall_auxiliary_disabled_sections_and_fallback(self):
        config = {'passwall2.@global[0].socks_enabled': '1',
                  'passwall2.@socks[0]': 'socks', 'passwall2.@socks[0].enabled': '0',
                  'passwall2.@socks[0].port': '7001',
                  'passwall2.@socks[1]': 'socks', 'passwall2.@socks[1].enabled': '1',
                  'passwall2.@socks[1].port': '7002', 'passwall2.@socks[1].http_port': '7003'}
        with patch.object(proxy, '_listeners', return_value={p: '42' for p in (7001, 7002, 7003)}), \
                patch.object(proxy, '_owner', return_value='passwall2'), \
                patch.object(proxy, '_reachable', side_effect=[False, True]) as probe:
            self.assertEqual(proxy.discover(config.get), [
                dict(id='passwall2', label='PassWall2', mode='http', port=7003)])
            self.assertEqual(probe.call_args_list, [call(7002, 'socks5', ANY), call(7003, 'http', ANY)])

    def test_passwall_batch_uses_only_specific_public_options(self):
        rows = ("passwall2.cfg111.enabled='0'\npasswall2.cfg111.port='7001'\n"
                "passwall2.mylocal.enabled='1'\npasswall2.mylocal.http_port='7002'\n")
        with patch('subprocess.check_output', side_effect=[
                listener(7001) + '\n' + listener(7002), '0', '1', rows]) as run, \
                patch.object(proxy, '_owner', return_value='passwall2'), \
                patch.object(proxy, '_reachable', return_value=True) as probe:
            self.assertEqual(proxy.discover(choice='passwall2'), [
                dict(id='passwall2', label='PassWall2', mode='http', port=7002)])
            probe.assert_called_once_with(7002, 'http', ANY)
            self.assertEqual(run.call_count, 4)
            self.assertEqual(run.call_args.args[0], ('/sbin/uci', '-q', 'batch'))
            self.assertEqual(run.call_args.kwargs['input'].splitlines(), [
                f'show passwall2.@socks[{i}].{key}' for i in range(16)
                for key in ('enabled', 'port', 'http_port')] + ['exit'])

    def test_no_guessing_or_control_and_transparent_ports(self):
        config = {'openclash.config.enable': '1', 'openclash.config.proxy_port': '7892',
                  'openclash.config.tproxy_port': '7895', 'openclash.config.dns_port': '7874',
                  'openclash.config.cn_port': '9090', 'openclash.config.http_port': '9090',
                  'openclash.config.socks_port': '7892', 'openclash.config.mixed_port': '7895',
                  'homeproxy.infra.mixed_port': '5331', 'homeproxy.infra.redirect_port': '5331',
                  'nikki.config.enabled': '1', 'nikki.mixin.api_listen': '[::]:9090',
                  'nikki.mixin.http_port': '9090', 'passwall.@global[0].enabled': '0',
                  'passwall.@global[0].node_socks_port': '1070'}
        ports = [53, 5353, 7874, 7890, 7891, 7892, 7893, 7895, 9090, 5331, 1070]
        with patch.object(proxy, '_listeners', return_value=dict.fromkeys(ports, '11')), \
                patch.object(proxy, '_owner') as owner, patch.object(proxy, '_reachable') as probe:
            self.assertEqual(proxy.discover(config.get), [])
            for value in ('', '-1', '0', '53', '5353', '65536', '7890 ', '1;echo', '１', '1.0'):
                config['openclash.config.mixed_port'] = value
                self.assertEqual(proxy.discover(config.get), [])
            owner.assert_not_called()
            probe.assert_not_called()

    def test_disabled_client_with_another_singbox_listener(self):
        with patch.object(proxy, '_listeners', return_value={5330: '71'}), \
                patch.object(proxy, '_owner', return_value='singbox'), \
                patch.object(proxy, '_reachable', return_value=True) as probe:
            config = {'homeproxy.infra.mixed_port': '5330', 'homeproxy.config.main_node': 'nil'}
            self.assertEqual(proxy.discover(config.get), [])
            config['homeproxy.config.routing_mode'] = 'custom'
            config['homeproxy.routing.default_outbound'] = 'nil'
            self.assertEqual(proxy.discover(config.get), [])
            probe.assert_not_called()

    def test_listener_identity_and_loopback(self):
        rows = '\n'.join([
            listener(8000, 1), listener(8001, 2, '0.0.0.0'), listener(8002, 3, '::', 'tcp6'),
            listener(8003, 4, '[::]'), listener(8004, 5, '::1', 'tcp6'),
            listener(8005, 6, '192.0.2.1'), listener(8006, 7, proto='udp'),
            listener(8007, '-'), listener(8008, 8), listener(8008, 9, '::'),
            listener(8009).replace('LISTEN', 'ESTABLISHED'), 'invalid',
        ])
        with patch.object(proxy, '_output', return_value=rows), \
                patch.object(proxy, '_owner', return_value='passwall'), \
                patch.object(proxy, '_reachable') as probe:
            self.assertEqual(proxy._listeners(), {8000: '1', 8001: '2', 8002: '3', 8003: '4'})
            # Occupied by the wrong service, despite stale UCI configuration.
            self.assertEqual(proxy.discover({'homeproxy.infra.mixed_port': '8000'}.get), [])
            probe.assert_not_called()

    def test_identify_shared_cores_and_exclude_non_proxy_processes(self):
        for exe, argv0, owner in (
            ('/tmp/etc/openclash/core/clash_meta', '', 'openclash'),
            ('/usr/bin/mihomo', '', 'mihomo'),
            ('/usr/bin/sing-box', '/tmp/etc/passwall/bin/sing-box', 'passwall'),
            ('/usr/bin/xray', '/tmp/etc/passwall2/bin/xray', 'passwall2'),
            ('/usr/bin/sing-box', '/usr/bin/sing-box', 'singbox'),
            ('/usr/bin/xray', '/usr/bin/xray', None),
            ('/usr/sbin/dnsmasq', '/tmp/etc/passwall/bin/dnsmasq', None),
        ):
            with self.subTest(exe=exe, argv0=argv0), patch('os.readlink', return_value=exe), \
                    patch('builtins.open', mock_open(read_data=argv0.encode() + b'\x00')):
                self.assertEqual(proxy._owner('11'), owner)
        with patch('os.readlink', side_effect=FileNotFoundError):
            self.assertIsNone(proxy._owner('11'))

    def test_only_loopback_no_auth_or_remote_target(self):
        for hello, success in ((b'\x05\x00', True), (b'\x05\x02', False), (b'', False)):
            conn = MagicMock()
            conn.recv.side_effect = io.BytesIO(hello).read
            with patch('socket.create_connection') as connect:
                connect.return_value.__enter__.return_value = conn
                self.assertEqual(proxy._reachable(1234, 'socks5'), success)
                connect.assert_called_once_with(('127.0.0.1', 1234), timeout=0.3)
                conn.sendall.assert_called_once_with(b'\x05\x01\x00')
        for reply, success in ((b'HTTP/1.1 400 Bad Request', True),
                               (b'HTTP/1.0 407 Proxy Authentication Required', False), (b'junk', False)):
            conn = MagicMock()
            conn.recv.side_effect = io.BytesIO(reply).read
            with patch('socket.create_connection') as connect:
                connect.return_value.__enter__.return_value = conn
                self.assertEqual(proxy._reachable(1234, 'http'), success)
                conn.sendall.assert_called_once_with(b'OPTIONS * HTTP/1.0\r\n\r\n')
        with patch('socket.create_connection', side_effect=ConnectionRefusedError):
            self.assertFalse(proxy._reachable(1234, 'http'))

    def test_only_read_individual_options_and_handle_missing_tools(self):
        with patch('subprocess.check_output', side_effect=[listener(2001)] + [''] * 12) as run:
            self.assertEqual(proxy.discover(), [])
            for command in run.call_args_list[1:]:
                args = command.args[0]
                self.assertEqual(args[:3], ('/sbin/uci', '-q', 'get'))
                self.assertRegex(args[-1], r'\.(enable|enabled|socks_enabled|mixed_port)$')
                self.assertIn('/sbin', command.kwargs['env']['PATH'])
        for error in (FileNotFoundError, subprocess.TimeoutExpired('netstat', 1)):
            with patch('subprocess.check_output', side_effect=error):
                self.assertEqual(proxy.discover(), [])


if __name__ == '__main__':
    unittest.main()

