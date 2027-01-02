"""Offline fixtures for the independent OpenWrt dependency monitor."""
import base64
from contextlib import redirect_stdout
import gzip
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


script = Path(__file__).resolve().parents[1] / '.github/scripts/check-feeds.py'
spec = importlib.util.spec_from_file_location('check_feeds', script)
feeds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(feeds)


class FeedTests(unittest.TestCase):
    def test_all_direct_dependencies_are_monitored(self):
        text = (feeds.ROOT / 'ps5-manage-full/Makefile').read_text().replace('\\\n', ' ')
        deps = dict(re.findall(r'^[ \t]*((?:EXTRA_)?DEPENDS):=(.+)$', text, re.M))
        names = {x.lstrip('+') for x in (deps['EXTRA_DEPENDS'] + ' ' + deps['DEPENDS']).split()}
        self.assertFalse(names - {feeds.CRYPTO}.union(*feeds.REQUIRED.values()))

    def test_monitor_targets_the_installers_mirror_and_key(self):
        text = (feeds.ROOT / 'scripts/install.sh.in').read_text().splitlines()
        self.assertIn(f'MIRROR={feeds.MIRROR}/{feeds.GENERIC}/packages', text)
        self.assertIn(f'FALLBACK_IPK={self.filename}', text)
        self.assertIn(f'KEY=/etc/opkg/keys/{feeds.KEY[2:10].hex()}', text)
        pin, until = feeds.fallback_policy()
        self.assertEqual(len(pin), 64)
        self.assertGreater(until, 0)

    def setUp(self):
        self.body = b'fixture'
        self.sha = hashlib.sha256(self.body).hexdigest()
        self.filename = 'python3-cryptography_41.0.7-r1_aarch64_generic.ipk'
        self.record = (f'Package: {feeds.CRYPTO}\nArchitecture: {feeds.GENERIC}\n'
                       f'Version: 41.0.7-r1\nFilename: {self.filename}\n'
                       f'Size: {len(self.body)}\nSHA256sum: {self.sha}\n')
        self.task = (feeds.GENERIC, 'packages', self.sha)

    def verify(self, record, *, data=None, body=None, key_id=b'Ed12345678'):
        key = Ed25519PrivateKey.generate()
        public = b'Ed12345678' + key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        sig = key_id + key.sign(record.encode())
        files = {'Packages.gz': gzip.compress((data or record).encode()),
                 'Packages.sig': b'untrusted comment: test\n' + base64.b64encode(sig) + b'\n',
                 self.filename: body or self.body}
        with patch.object(feeds, 'KEY', public), patch.object(
                feeds, 'fetch', side_effect=lambda url: files[url.rsplit('/', 1)[-1]]):
            return feeds.probe(self.task)

    def test_verified_fallback_and_partial_index(self):
        self.assertEqual(self.verify(self.record), set())
        self.assertEqual(self.verify('Package: another\n'), {feeds.CRYPTO})

    def test_untrusted_input_is_not_a_missing_package(self):
        self.assertIn('signature', self.verify(self.record, data='Package: another\n'))
        self.assertIn('key', self.verify(self.record, key_id=b'Ed00000000'))
        with patch.object(feeds, 'fetch', return_value=b'::error::bad\n'):
            self.assertEqual(feeds.probe(self.task), 'invalid or unreadable feed')
        self.assertIn('mismatch', self.verify(self.record, body=b'fixture2'))
        self.assertIn('mismatch', self.verify(self.record, body=b'changed'))
        self.assertIn('approved', self.verify(self.record.replace(self.sha, '0' * 64)))

    def test_unexpected_or_duplicate_metadata(self):
        self.assertIn('metadata', self.verify(self.record.replace('aarch64_generic', 'x86_64')))
        self.assertIn('metadata', self.verify(self.record.replace(self.filename, '../' + self.filename)))
        self.assertIn('ambiguous', self.verify(self.record + '\n' + self.record))

    def test_virtual_nftables_and_shared_packages(self):
        records = ['Package: nftables-nojson\nArchitecture: x86_64\nProvides: nftables',
                   'Package: ca-bundle\nArchitecture: all']
        with patch.object(feeds, 'signed_index', return_value='\n\n'.join(records)):
            self.assertEqual(feeds.inspect('x86_64', 'base'),
                             feeds.REQUIRED['base'] - {'ca-bundle', 'nftables'})

    def check_report(self, outcomes, until=2000000000):
        out = io.StringIO()
        with patch.object(feeds, 'fallback_policy', return_value=(self.sha, until)), \
                patch.object(feeds, 'probe', side_effect=lambda task: outcomes.get(task, set())), \
                patch.object(feeds.time, 'time', return_value=1800000000), \
                patch.dict(os.environ, GITHUB_STEP_SUMMARY=''), redirect_stdout(out):
            result = feeds.main()
        return result, out.getvalue()

    def test_recovery_and_observational_architecture(self):
        result, text = self.check_report({('aarch64_cortex-a72', 'packages', None): {feeds.CRYPTO}})
        self.assertEqual(result, 0)
        self.assertIn('::warning::aarch64_cortex-a72', text)
        self.assertIn('no fallback needed', text)

    def test_missing_package_requires_valid_unexpired_fallback(self):
        missing = {(feeds.GENERIC, 'packages', None): {feeds.CRYPTO}}
        self.assertEqual(self.check_report(missing)[0], 0)
        self.assertEqual(self.check_report(missing, until=1800000000)[0], 1)
        self.assertEqual(self.check_report({**missing, self.task: 'download failed'})[0], 1)
        self.assertEqual(self.check_report({('x86_64', 'packages', None): {feeds.CRYPTO}})[0], 1)
        self.assertEqual(self.check_report({(feeds.GENERIC, 'packages', None): 'signature verification failed'})[0], 1)


if __name__ == '__main__':
    unittest.main()
