"""Check procd policy selection against the real generated nftables rules, offline."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

PACKAGE = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(PACKAGE / d) for d in ('files', 'src/server', 'src/vendor')]
from openwrt_runtime import RouterFirewall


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
            printf "%s|%s|%s" "$network_mode" "$ps5_ip" "$policy_ip"
        ''', 'test', str(PACKAGE / 'files/ps5-manage-common.sh'), mode, address], text=True)
        selected, saved, effective = output.split('|')
        self.assertEqual(saved, address)
        env = dict(PS5_MANAGE_CONSOLE_IP=effective, PS5_MANAGE_PORT_DNS='5353',
                   PS5_MANAGE_PORT_HTTPS='9443')
        with patch.dict(os.environ, env):
            fw = RouterFirewall(host_ip='192.0.2.1', lan='192.0.2.0/24', interface='br-lan')
        return selected, fw.render({}, {})

    def test_management(self):
        for mode, saved in [('', ''), ('management', ''), ('management', '192.0.2.8'),
                            ('invalid', '192.0.2.8'), ('gateway', '')]:
            with self.subTest(mode=mode, saved=saved):
                selected, rules = self.policy(mode, saved)
                self.assertEqual(selected, mode or 'management')
                self.assertNotIn('hook ', rules)
                self.assertNotIn('dnat ', rules)
                self.assertNotIn('drop', rules)

    def test_explicit_and_legacy_gateway(self):
        for mode in ('gateway', ''):
            selected, rules = self.policy(mode, '192.0.2.8')
            self.assertEqual(selected, 'gateway')
            self.assertIn('ip saddr 192.0.2.8 jump console_v4', rules)
            self.assertIn('udp dport 53 counter dnat ip to 192.0.2.1:5353', rules)
            self.assertIn('tcp dport 443 counter dnat ip to 192.0.2.1:9443', rules)

    def test_outdated_address_cannot_apply(self):
        for ip in ('192.0.2.1', '192.0.2.255', '198.51.100.2', 'bad'):
            with self.assertLogs(level='WARNING'):
                _, rules = self.policy('gateway', ip)
            self.assertNotIn('hook ', rules)


if __name__ == '__main__':
    unittest.main()
