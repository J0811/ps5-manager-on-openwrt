"""Offline checks of candidate selection, mirror downloads and repository transactions."""
from contextlib import contextmanager, nullcontext
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request

PACKAGE = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(PACKAGE / d) for d in ('files', 'src/server', 'src/vendor')]
import openwrt_plugin_sync as sync
import plugin_updates

with patch.dict(sys.modules, api_console=Mock()):
    from server import RepoManager


class LocalSync(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = RepoManager(self.root / 'repo')
        self.local = self.repo.add('sample.elf', b'original', 'Sample', version='v1.9')
        self.content = b'new version for the local repository'
        self.entry = {'name': 'Sample', 'version': '1.10', 'filename': 'sample_1.10.elf',
                      'checksum': hashlib.sha256(self.content).hexdigest(),
                      'source_direct': 'https://unused.invalid/build',
                      'url': sync.MIRROR + 'sample_1.10.elf'}
        self.index = [self.entry]
        self.requests = []
        self.updates = plugin_updates.PluginUpdates(self.repo, self.root / 'index.json', opener=self.fetch)

    def fetch(self, request, timeout):
        url = request.full_url
        self.requests.append(url)
        if url in sync.INDEXES:
            return io.BytesIO(json.dumps({'payloads': self.index}).encode())
        return io.BytesIO(self.content)

    def choices(self):
        self.updates.check()
        return sync.candidates(self.updates)

    def files(self):
        return {p: p.read_bytes() for p in self.repo.root.rglob('*') if p.is_file()}

    def test_update_uses_only_mirror_preserves_id_and_manual_rollback(self):
        choice, = self.choices()
        self.assertEqual(choice['id'], self.local['id'])
        self.assertEqual(choice['local_checksum'], self.local['checksum'])
        self.assertTrue(choice['eligible'])
        self.assertTrue(sync.sync(self.updates, choice, nullcontext))
        self.assertEqual(self.requests, [plugin_updates.DEFAULT_URL, self.entry['url']])
        self.assertIsNone(self.updates.progress())
        current, = self.repo.catalog()['payloads']
        self.assertEqual(current['id'], self.local['id'])
        self.assertEqual(current['version'], self.entry['version'])
        self.assertEqual((self.repo.payloads / current['filename']).read_bytes(), self.content)
        self.assertEqual(self.choices(), [])
        restored = self.repo.rollback(current['filename'], self.local['checksum'])
        self.assertEqual(restored['filename'], self.local['filename'])
        self.assertEqual((self.repo.payloads / restored['filename']).read_bytes(), b'original')
        self.assertFalse(self.choices()[0]['eligible'], 'manual rollback must persist')

    def test_explicit_binding_allows_renamed_display_title(self):
        doc = self.repo.catalog()
        doc['payloads'][0].update(upstream='Sample', name='My local display name')
        self.repo._write_catalog(doc)
        self.assertTrue(self.choices()[0]['eligible'])
        doc['payloads'][0].update(upstream='obsolete', name='Sample')
        self.repo._write_catalog(doc)
        self.assertFalse(self.choices()[0]['eligible'])

    def test_ambiguous_match_is_notification_only(self):
        self.repo.update('sample.elf', name='Another')
        self.assertFalse(self.choices()[0]['eligible'], 'fallback by ID alone')
        self.repo.update('sample.elf', name='Sample')
        for conflict in ({'name': 'SAMPLE', 'filename': 'other.elf'},
                         {'name': 'Other'}, {'name': 'Other', 'filename': 'other.elf'}):
            self.index = [self.entry, dict(self.entry, **conflict)]
            self.assertFalse(any(item['eligible'] for item in self.choices()))
        self.index = [self.entry]
        self.repo.add('sample-other.elf', b'other', 'SAMPLE', version='1.1')
        self.assertEqual([item['eligible'] for item in self.choices()], [False, False])

    def test_require_new_stable_version_and_same_format(self):
        for version in ('v1.9', '1.9.0', '1.9.0.0', 'v2.0-rc1', 'nightly', '', '2.0b', '1.8'):
            with self.subTest(version=version):
                self.entry['version'] = version
                self.assertFalse(any(item['eligible'] for item in self.choices()))
        self.entry.update(version='2.0', filename='sample.bin', url=sync.MIRROR + 'sample.bin')
        self.assertFalse(self.choices()[0]['eligible'])
        self.repo.update('sample.elf', version='')
        self.entry.update(filename='sample.elf', url=sync.MIRROR + 'sample.elf')
        self.assertFalse(self.choices()[0]['eligible'])

    def test_untrusted_sources_and_stale_cache_are_not_used(self):
        for url in ('https://example.invalid/sample.elf', sync.MIRROR + 'other.elf',
                    self.entry['url'] + '?token=ignored'):
            self.index = [dict(self.entry, url=url)]
            choice, = self.choices()
            self.assertFalse(sync.sync(self.updates, choice, nullcontext))
        self.index = [self.entry]
        self.choices()
        cache = self.updates._cache()
        self.updates._save_cache(dict(cache, url='https://other.invalid/index.json'))
        self.assertFalse(sync.candidates(self.updates)[0]['eligible'])
        self.updates._save_cache(dict(cache, error='temporary outage'))
        self.assertFalse(sync.candidates(self.updates))
        self.assertEqual(set(self.requests), {plugin_updates.DEFAULT_URL})

    def test_redirect_domains(self):
        req = urllib.request.Request(self.entry['url'])
        handler = sync._ReleaseRedirect()
        for url in ('http://release-assets.githubusercontent.com/asset',
                    'https://example.invalid/asset', 'https://user@objects.githubusercontent.com/a',
                    'https://objects.githubusercontent.com.invalid/a', 'https://127.0.0.1/a'):
            with self.assertRaises(urllib.error.HTTPError):
                handler.redirect_request(req, None, 302, 'Found', {}, url)
        remote = 'https://release-assets.githubusercontent.com/files/asset?signature=discarded'
        self.assertEqual(handler.redirect_request(req, None, 302, 'Found', {}, remote).full_url, remote)

    def test_default_download_uses_download_proxy_and_strict_redirects(self):
        choice, = self.choices()
        self.updates.opener = plugin_updates._open
        with patch.object(sync.openwrt_proxy, 'fetch', return_value=io.BytesIO(self.content)) as fetch:
            self.assertTrue(sync.sync(self.updates, choice, nullcontext))
        purpose, request, _, redirect = fetch.call_args.args
        self.assertEqual(purpose, 'download')
        self.assertEqual(request.full_url, self.entry['url'])
        self.assertIs(redirect, sync._ReleaseRedirect)

    def test_bad_checksum_or_size_never_replaces_local_file(self):
        choice, = self.choices()
        before = self.files()
        for data in (b'wrong', b'oversized' * 500):
            self.repo.MAX_UPLOAD = 500
            self.content = data
            with self.assertRaises(plugin_updates.PluginUpdateError):
                sync.sync(self.updates, choice, nullcontext)
            self.assertEqual(self.files(), before)
            self.assertIsNone(self.updates.progress())

    def test_another_manual_check_during_download_blocks_publication(self):
        choice, = self.choices()
        before = self.files()
        held, done = threading.Event(), threading.Event()

        def manual():
            with self.updates.lock:
                held.set()
                done.wait(5)

        thread = threading.Thread(target=manual)
        thread.start()
        try:
            self.assertTrue(held.wait(3))
            self.assertFalse(sync.sync(self.updates, choice, nullcontext))
        finally:
            done.set()
            thread.join()
        self.assertEqual(self.files(), before)
        self.assertIsNone(self.updates.progress())

    def test_multiple_updates_from_one_checked_index(self):
        other = self.repo.add('second.elf', b'old second', 'Second', version='1.3')
        second = b'new second'
        self.index.append(dict(self.entry, name='Second', filename='second_1.10.elf',
                               url=sync.MIRROR + 'second_1.10.elf',
                               checksum=hashlib.sha256(second).hexdigest()))
        first, another = self.choices()
        self.assertTrue(sync.sync(self.updates, first, nullcontext))
        self.content = second
        self.assertTrue(sync.sync(self.updates, another, nullcontext))
        self.assertEqual(self.choices(), [])
        for row in (self.local, other):
            self.assertEqual(self.repo.history()[row['id']][0]['checksum'], row['checksum'])

    def test_revoke_permission_while_downloading(self):
        @contextmanager
        def revoked():
            raise PermissionError
            yield
        before = self.files()
        with self.assertRaises(PermissionError):
            sync.sync(self.updates, self.choices()[0], revoked)
        self.assertEqual(self.files(), before)

    def test_recheck_catalog_and_local_file_before_writing(self):
        choice, = self.choices()
        payload = self.repo.payloads / self.local['filename']

        @contextmanager
        def renamed():
            self.repo.update('sample.elf', name='Changed by user')
            yield
        self.assertFalse(sync.sync(self.updates, choice, renamed))
        self.repo.update('sample.elf', name='Sample')
        payload.write_bytes(b'changed outside the application')
        self.assertFalse(sync.sync(self.updates, choice, nullcontext))
        self.assertEqual(payload.read_bytes(), b'changed outside the application')
        self.assertFalse(self.repo.history())

    def test_no_space_or_metadata_write_failure_preserves_original_files(self):
        for name in ('sample.elf', 'sample_1.10.elf'):
            self.entry.update(filename=name, url=sync.MIRROR + name)
            choice, = self.choices()
            before = self.files()
            with patch.object(sync.shutil, 'disk_usage', return_value=Mock(free=0)), self.assertRaises(OSError):
                sync.sync(self.updates, choice, nullcontext)
            self.assertEqual(self.files(), before)
            for method in ('_save_payload', '_write_catalog', '_write_history'):
                with self.subTest(name=name, method=method), \
                        patch.object(self.repo, method, side_effect=OSError('disk full')), self.assertRaises(OSError):
                    sync.sync(self.updates, choice, nullcontext)
                self.assertEqual(self.files(), before)

    def test_rollback_even_after_pruning_on_a_filesystem_without_hardlinks(self):
        for num in range(1, 5):
            self.repo.add('sample.elf', bytes([num]), 'Sample', version=f'1.{num}', replace=True)
        before = self.files()
        prune = self.repo._prune_versions

        def failed(history):
            prune(history)
            raise OSError('late failure')

        choice, = self.choices()
        with patch.object(sync.os, 'link', side_effect=OSError('not supported')), \
                patch.object(self.repo, '_prune_versions', side_effect=failed), self.assertRaises(OSError):
            sync.sync(self.updates, choice, nullcontext)
        self.assertEqual(self.files(), before)


if __name__ == '__main__':
    unittest.main()
