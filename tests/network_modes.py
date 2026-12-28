"""Check procd policy selection against the real generated nftables rules, offline."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

PACKAGE = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(PACKAGE / d) for d in ('files', 'src/server', 'src/vendor')]
from openwrt_runtime import RouterFirewall
from ps5 import HostManager


class Modes(unittest.TestCase):
    def policy(self, mode, address):
        # Exercise the shell selector that supplies procd. No UCI or nft writes.
        output = subprocess.check_output(['sh', '-eu', '-c', '''
            . "$1"
            logger() { :; }
            network_mode="$2"
            ps5_ip="$3"
            policy_ip=stale
            ps5_select_policy
            printf "%s|%s|%s|%s" "$network_mode" "$ps5_ip" "$policy_ip" "$observe_ip"
        ''', 'test', str(PACKAGE / 'files/ps5-manage-common.sh'), mode, address], text=True)
        selected, saved, effective, observed = output.split('|')
        self.assertEqual(saved, address)
        self.assertEqual(observed, address if selected == 'observe' else '')
        self.assertEqual(effective, address if selected == 'gateway' else '')
        env = dict(PS5_MANAGE_CONSOLE_IP=effective, PS5_MANAGE_PORT_DNS='5353',
                   PS5_MANAGE_NETWORK_MODE=selected, PS5_MANAGE_OBSERVE_IP=observed,
                   PS5_MANAGE_PORT_HTTPS='9443')
        with patch.dict(os.environ, env):
            fw = RouterFirewall(host_ip='192.0.2.1', lan='192.0.2.0/24', interface='br-lan', runner=Mock())
        self.assertEqual(fw.mode, selected)
        return fw

    def test_management(self):
        for mode, saved in [('', ''), ('management', ''), ('management', '192.0.2.8'),
                            ('invalid', '192.0.2.8'), ('observe', ''),
                            ('observe', '192.0.2.8')]:
            with self.subTest(mode=mode, saved=saved):
                fw = self.policy(mode, saved)
                self.assertEqual(fw.mode, mode if mode == 'observe' else 'management')
                self.assertEqual(fw.render({}, {}), '')
                fw.apply({}, {})
                fw.add_leases({'203.0.113.2': 30})
                if not fw.observe_ip:
                    self.assertIsNone(fw.observed_connections())
                fw.runner.assert_not_called()

    def test_observe_count(self):
        fw = self.policy('observe', '192.0.2.8')
        fw.runner.return_value.stdout = (
            'tcp src=192.0.2.8 dst=203.0.113.1 src=203.0.113.1 dst=192.0.2.1\n'
            'udp src=192.0.2.8 dst=192.0.2.3 src=192.0.2.3 dst=203.0.113.1\n'
            'udp src=192.0.2.9 dst=203.0.113.1 src=192.0.2.8 dst=203.0.113.1\n'
            'tcp src=192.0.2.8 dst=bad\n')
        self.assertEqual(fw.observed_connections(), 1)
        fw.runner.assert_called_once_with(['conntrack', '-L', '-f', 'ipv4', '-s', '192.0.2.8'],
                                          capture_output=True, text=True, check=True, timeout=2)
        fw.runner.return_value.stdout = ''
        self.assertEqual(fw.observed_connections(), 0)
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('conntrack', 2)):
            fw.runner.side_effect = error
            self.assertIsNone(fw.observed_connections())

    def test_manual_target(self):
        manager = SimpleNamespace(config=SimpleNamespace(host_ip='192.0.2.1', subnet='192.0.2.0/24'))
        for text in ('192.0.2.0', '192.0.2.1', '192.0.2.255', '198.51.100.8', 'malformed'):
            with self.assertRaises(ValueError):
                HostManager.validate_ip(manager, text)
        self.assertEqual(HostManager.validate_ip(manager, '192.0.2.8'), '192.0.2.8')

    def test_explicit_and_legacy_gateway(self):
        for mode in ('gateway', ''):
            fw = self.policy(mode, '192.0.2.8')
            self.assertEqual(fw.mode, 'gateway')
            rules = fw.render({}, {})
            self.assertIn('ip saddr 192.0.2.8 counter jump console_v4', rules)
            self.assertIn('udp dport 53 counter dnat ip to 192.0.2.1:5353', rules)
            self.assertIn('tcp dport 443 counter dnat ip to 192.0.2.1:9443', rules)

    def test_outdated_address_cannot_apply(self):
        for ip in ('192.0.2.1', '192.0.2.255', '198.51.100.2', 'bad'):
            with self.assertLogs(level='WARNING'):
                gateway = self.policy('gateway', ip)
                observe = self.policy('observe', ip)
            self.assertNotIn('hook ', gateway.render({}, {}))
            self.assertIsNone(observe.observed_connections())
            observe.runner.assert_not_called()

    def test_gateway_only_retires_its_own_rules(self):
        fw = self.policy('gateway', '')
        self.assertEqual(fw.render({}, {}), '')
        listing = SimpleNamespace(stdout='table inet ps5guard\n')
        fw.runner.side_effect = [listing, SimpleNamespace(stdout='set unrelated')]
        with self.assertRaises(RuntimeError):
            fw.apply({}, {})
        self.assertEqual(fw.runner.call_count, 2)
        fw.runner.side_effect = [listing, SimpleNamespace(stdout='set static_v4 { } set dynamic_v4 { }'), None]
        fw.apply({}, {})
        self.assertEqual(fw.runner.call_args.args[0], ['nft', 'delete', 'table', 'inet', 'ps5guard'])


if __name__ == '__main__':
    unittest.main()
