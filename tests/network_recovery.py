"""Offline regression tests for policy startup, port collisions and UCI recovery."""
import itertools
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

PACKAGE = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(PACKAGE / d) for d in ('files', 'src/server', 'src/vendor')]
import openwrt_network as net
import openwrt_runtime as runtime
from dns_service import DNSPolicy, start_dns
from policy import ConfigStore
from selfcheck import check_gateway, check_ipv6


class Gateway(unittest.TestCase):
    def firewall(self, switches=(True, True, True), port=15353):
        env = dict(PS5_MANAGE_CONSOLE_IP='192.0.2.8', PS5_MANAGE_PORT_DNS=str(port),
                   PS5_MANAGE_NETWORK_MODE='gateway', PS5_MANAGE_PORT_HTTPS='9443')
        for name, enabled in zip(('DNS', 'MANUAL', 'FILTER'), switches):
            env['PS5_MANAGE_GATEWAY_' + name] = str(int(enabled))
        with patch.dict(os.environ, env):
            fw = runtime.RouterFirewall(host_ip='192.0.2.1', lan='192.0.2.0/24',
                                        interface='br-lan', runner=Mock())
        fw.runner.return_value.stdout = 'table inet fw4\n'
        return fw

    def test_defaults(self):
        self.assertEqual(net.DEFAULT_DNS, 15353)
        for path, token in (
            ('files/ps5-manage-common.sh', 'config_get dns_port main dns_port 15353'),
            ('files/ps5-manage.uci', "option dns_port '15353'"),
            ('luci/luasrc/model/cbi/ps5manage.lua', '"15353"'),
            ('luci/luasrc/ps5manage/network.lua', '15353'),
        ):
            self.assertIn(token, (PACKAGE / path).read_text())

    def test_independent_features(self):
        for switches in itertools.product((False, True), repeat=3):
            dns, manual, restrict = switches
            fw = self.firewall(switches)
            rules = fw.render({}, {})
            self.assertEqual('hook prerouting' in rules, dns or manual)
            self.assertEqual('hook forward' in rules, restrict)
            self.assertEqual('dport 443 counter dnat' in rules, manual)
            self.assertEqual('counter jump console_v4' in rules, restrict)
            self.assertEqual(rules.count('dport 53 counter dnat'), 2 if dns else 0)
            self.assertEqual(bool(fw.console_error), not any(switches))
            if dns:
                with self.assertRaises(ValueError):
                    fw.apply({}, {})
                fw.runner.assert_not_called()

    def test_dns_failure_never_installs_redirects(self):
        fw = self.firewall()
        engine = SimpleNamespace(firewall=fw)
        servers = [Mock(), Mock()]
        initialize = Mock()
        with self.assertLogs(level='ERROR'), patch.object(runtime, 'dns_check', side_effect=TimeoutError()):
            self.assertEqual(runtime.start_gateway(engine, Mock(return_value=servers), initialize), [])
        initialize.assert_not_called()
        for server in servers:
            server.shutdown.assert_called_once()
            server.server_close.assert_called_once()
        self.assertEqual(fw.dns_state, 'error')
        self.assertIn('DNS', engine.gateway_error)
        self.assertFalse(any('input' in call.kwargs for call in fw.runner.call_args_list))

    def test_local_ipv6_is_not_gateway_failure(self):
        fw = self.firewall()
        ctx = Mock()
        ctx.engine = SimpleNamespace(firewall=fw, gateway_error=None)
        ctx.get.side_effect = lambda key, default=None: {'interface':'br-lan', 'host_ip':fw.host_ip}.get(key, default)
        ctx.probes.read_text.return_value = '1\n'
        ctx.probes.run.return_value = (0, 'inet 192.0.2.1/24')
        self.assertEqual(check_gateway(ctx)['status'], 'ok')
        self.assertEqual(check_ipv6(ctx)['code'], 'ipv6_possible')
        ctx.probes.read_text.return_value = '0'
        ctx.probes.run.return_value = (0, '')
        self.assertEqual(check_gateway(ctx)['status'], 'fail')
        self.assertEqual(check_ipv6(ctx)['code'], 'ipv6_unseen')
        ctx.probes.run.return_value = (127, '')
        self.assertEqual(check_ipv6(ctx)['code'], 'ipv6_unknown')

    def test_real_sockets_and_dns(self):
        # Use loopback exclusively. No client traffic or outside resolver needed.
        for kind, busy, free in ((socket.SOCK_DGRAM, 'udp', 'tcp'), (socket.SOCK_STREAM, 'tcp', 'udp')):
            with socket.socket(socket.AF_INET, kind) as other:
                other.bind(('127.0.0.1', 0))
                if kind == socket.SOCK_STREAM:
                    other.listen(1)
                port = other.getsockname()[1]
                self.assertEqual(net.probe('127.0.0.1', port), {busy:'conflict', free:'free'})
                with self.assertRaises(OSError):
                    start_dns(Mock(), '127.0.0.1', port)
                self.assertEqual(net.probe('127.0.0.1', port)[free], 'free')
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(Path(tmp) / 'config.json')
            engine = DNSPolicy(store, self.firewall(), host_ip='127.0.0.1', lan='127.0.0.0/8')
            servers = start_dns(engine, '127.0.0.1', port)
            try:
                runtime.dns_check('127.0.0.1', port)
            finally:
                for server in servers:
                    server.shutdown()
                    server.server_close()

    def test_luci_without_sbin(self):
        with patch.dict(os.environ, {'PATH': '/bin:/usr/bin'}, clear=True), \
                patch.object(subprocess, 'check_output', return_value='15353\n') as call:
            self.assertEqual(net.option('dns_port'), '15353')
            self.assertEqual(call.call_args.args[0][0], 'uci')
            self.assertIn('/sbin', call.call_args.kwargs['env']['PATH'].split(':'))
            self.assertEqual(os.environ['PATH'], '/bin:/usr/bin')

    def test_port_recommendation(self):
        opts = {'host_ip':'192.0.2.1', 'manual_port':'15354', 'dns_port':'5353'}
        with patch.object(net, 'option', side_effect=lambda k, default='': opts.get(k, default)), \
                patch.object(net, 'probe', side_effect=lambda host, p: {
                    'tcp':'free', 'udp':'conflict' if p <= 15353 else 'free'}):
            self.assertEqual(net.check_ports(5353)['recommended'], 15355)
            for port in (0, -1, 65536):
                with self.assertRaises(ValueError):
                    net.check_ports(port)


class Recovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        self.command = Mock(return_value='')
        patches = patch.multiple(net, CONFIG=path/'config', STORE=path/'saved', run=self.command)
        patches.start()
        self.addCleanup(patches.stop)
        self.save(b'management', 'management')

    def save(self, body, mode):
        net.CONFIG.write_bytes(body)
        self.assertTrue(net.update(net.revision(body), 'confirm', mode)['ok'])

    def test_automatic_then_manual(self):
        net.CONFIG.write_bytes(b'bad')
        self.assertTrue(net.update(net.revision(b'bad'), 'auto', 'gateway')['ok'])
        self.assertEqual(net.CONFIG.read_bytes(), b'management')
        self.save(b'observe', 'observe')
        self.assertTrue(net.update(net.revision(b'observe'), 'rollback')['ok'])
        self.assertEqual(net.CONFIG.read_bytes(), b'management')
        self.assertEqual(net.CONFIG.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.command.call_args.args[:4], ('ubus', 'call', 'service', 'event'))

    def test_no_automatic_reactivation(self):
        self.save(b'gateway', 'gateway')
        net.CONFIG.write_bytes(b'new')
        self.assertFalse(net.update(net.revision(b'new'), 'auto', 'observe')['ok'])
        self.assertEqual(net.CONFIG.read_bytes(), b'new')

    def test_failure_and_races(self):
        net.CONFIG.write_bytes(b'bad')
        self.assertFalse(net.update(net.revision(b'stale'), 'auto', 'gateway')['ok'])
        self.command.return_value = 'pending changes'
        self.assertFalse(net.update(net.revision(b'bad'), 'rollback')['ok'])
        self.command.side_effect = ['', subprocess.CalledProcessError(1, ['ubus'])]
        with self.assertRaises(subprocess.CalledProcessError):
            net.update(net.revision(b'bad'), 'auto', 'gateway')
        self.assertEqual(net.CONFIG.read_bytes(), b'bad')


if __name__ == '__main__':
    unittest.main()
