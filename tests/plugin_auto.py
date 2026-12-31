"""Exercise the real timer, temporary local repositories and in-process notification queue."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

PACKAGE = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(PACKAGE / d) for d in ('files', 'src/server', 'src/vendor')]
import notify
import openwrt_plugin_auto as auto
from openwrt_plugin_sync import MIRROR
import plugin_updates

with patch.dict(sys.modules, api_console=Mock()):
    from server import RepoManager


class Schedule(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'plugin-auto.json'
        self.repo = RepoManager(self.path.parent / 'repo')
        self.files = {}
        self.entries = []
        self.requests = []
        self.updates = plugin_updates.PluginUpdates(
            self.repo, self.path.parent / 'index.json', opener=self.open)
        self.now = 1800000000
        self.notify = Mock()
        self.notify.emit.return_value = 1
        self.notify.store.list_public.return_value = [
            dict(enabled=True, secret_ok=True, has_secret=True, events=[auto.EVENT]),
            dict(enabled=True, secret_ok=True, has_secret=False, events=[auto.EVENT]),
            dict(enabled=False, secret_ok=True, events=[auto.EVENT]),
            dict(enabled=True, secret_ok=False, events=[auto.EVENT])]
        self.restart()

    def restart(self):
        if hasattr(self, 'plan'):
            self.plan.stop()
        self.plan = auto.PluginSchedule(self.path, self.updates, self.notify, lambda: self.now)
        self.addCleanup(self.plan.stop)
        self.plan.start()

    def open(self, request, timeout):
        url = request.full_url
        self.requests.append(url)
        if url in self.updates.urls:
            return io.BytesIO(json.dumps(self.entries).encode())
        return io.BytesIO(self.files[url])

    def add(self, name, version='1.1'):
        local = self.repo.add(name + '.bin', b'old-' + name.encode(), name, version='1.0')
        filename = name + '_new.bin'
        self.files[MIRROR + filename] = data = b'new-' + name.encode()
        self.entries.append(dict(name=name, filename=filename, version=version,
                                 checksum=hashlib.sha256(data).hexdigest(), url=MIRROR + filename))
        return local

    def save(self, mode, *ids):
        self.plan.save(dict(mode=mode, interval_hours=6, plugins=list(ids)))

    def finish(self, trigger=True):
        if trigger:
            self.plan.trigger()
        with self.plan.cv:
            self.assertTrue(self.plan.cv.wait_for(
                lambda: not self.plan.running and not self.plan.requested
                and self.plan.data['last_run'] == self.now, timeout=8))
        return self.plan.status()['last_result']

    def test_manual_and_invalid_schedules_do_not_spawn(self):
        self.assertEqual(self.plan.status()['mode'], 'manual')
        self.assertEqual(self.plan.status()['choices'], [])
        self.assertEqual(self.plan.status()['subscribers'], 1)
        with self.assertRaises(ValueError):
            self.plan.trigger()
        for mode, ids, hours in [('sync', [], 6), ('sync', ['missing'], 6), ('no', [], 6),
                                 ('notify', ['bad'], 6), ('notify', [], True), ('manual', [], 1)]:
            with self.assertRaises(ValueError):
                self.plan.save(dict(mode=mode, plugins=ids, interval_hours=hours))
        self.assertFalse(self.path.exists())
        self.assertIsNone(self.plan.worker)
        self.path.write_text('{"mode":"sync"}')
        self.restart()
        self.assertIsNone(self.plan.worker)

    def test_due_after_idle_and_restart_no_catchup_storm(self):
        self.save('notify')
        self.assertEqual(self.plan.status()['next_run'], self.now + 21600)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.now += 21600
        with self.plan.cv:
            self.plan.cv.notify_all()
        self.assertEqual(self.finish(False)['status'], 'empty')
        self.plan.stop()
        self.add('first')
        self.now += 8 * 21600
        self.restart()
        self.assertEqual(self.finish(False)['available'], 1)
        self.restart()
        self.assertEqual(self.plan.status()['next_run'], self.now + 21600)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.notify.emit.call_count, 1)

    def test_notification_summary_persisted_dedup_and_new_build(self):
        self.add('first')
        self.add('second')
        self.save('notify')
        self.assertEqual(self.finish()['available'], 2)
        self.assertEqual(self.requests, [plugin_updates.DEFAULT_URL])
        event, _, message = self.notify.emit.call_args.args
        self.assertEqual(event, 'plugin.updates')
        self.assertIn('first', message)
        self.assertIn('second', message)
        self.assertNotIn('https:', message)
        self.assertNotIn('https:', self.path.read_text())
        self.restart()
        self.assertEqual(self.finish()['queued'], 0)
        self.entries[0].update(version='1.2', checksum='a' * 64)
        self.assertEqual(self.finish()['queued'], 1)
        self.assertNotIn('second', self.notify.emit.call_args.args[2])

    def test_unsubscribed_result_not_lost(self):
        self.add('sample')
        self.save('notify')
        self.notify.emit.return_value = 0
        self.assertEqual(self.finish()['queued'], 0)
        self.notify.emit.return_value = 1
        self.assertEqual(self.finish()['queued'], 1)

    def test_real_notifier_subscription(self):
        self.add('sample')
        self.assertNotIn(auto.EVENT, notify.DEFAULT_EVENTS)
        delivered = threading.Event()
        store = Mock()
        subscribed = [
            dict(type='webhook', url='http://127.0.0.1/test', events=[auto.EVENT]),
            dict(type='webhook', url='http://127.0.0.1/other', events=['gateway.error'])]
        messages = []
        def receive(request, timeout):
            messages.append(json.loads(request.data))
            delivered.set()
            return io.BytesIO(b'ok')
        target = Mock()
        target.open.side_effect = receive
        self.notify = notify.Notifier(store, opener=lambda url, use_proxy: target)
        self.addCleanup(self.notify.stop)
        store.list_public.return_value = []
        self.restart()
        self.save('notify')
        store.channels.return_value = []
        self.assertEqual(self.finish()['queued'], 0)
        store.channels.return_value = subscribed
        self.assertEqual(self.finish()['queued'], 1)
        self.assertTrue(delivered.wait(3))
        self.assertEqual([m['event'] for m in messages], [auto.EVENT])

    def test_restored_channels_without_a_key_are_not_subscribed(self):
        store = notify.NotifyStore(self.path.parent / 'channels.json', Mock())
        store.restore({'channels': [dict(id='abc123456789', type='webhook', enabled=True,
                                         events=[auto.EVENT], secret='not-readable-here')]})
        self.assertEqual(store.channels(), [])
        self.assertFalse(store.list_public()[0]['has_secret'])
        self.notify.store = store
        self.assertEqual(self.plan.status()['subscribers'], 0)

    def test_renaming_cannot_authorize_a_different_project(self):
        self.add('sample')
        self.entries[0]['name'] = 'Different'
        self.save('sync', 'sample')
        self.repo.update('sample.bin', name='Different')
        self.assertEqual(self.plan.status()['stale'], 1)
        self.assertEqual(self.finish()['skipped'], 1)
        self.assertEqual(self.requests, [plugin_updates.DEFAULT_URL])

    def test_selected_only_and_rollback_revokes_approval(self):
        item = self.add('first')
        self.add('second')
        self.add('third', '1.2-beta')
        self.save('sync', 'first', 'third')
        result = self.finish()
        self.assertEqual((result['synced'], result['skipped'], result['available']), (1, 1, 1))
        self.assertEqual(self.requests, [plugin_updates.DEFAULT_URL, MIRROR + 'first_new.bin'])
        self.restart()
        self.assertEqual(self.plan.status()['stale'], 0)
        self.repo.rollback('first_new.bin', item['checksum'])
        self.assertEqual(self.plan.status()['stale'], 1)
        self.assertEqual(self.plan.status()['plugins'], ['third'])
        self.entries[0].update(version='1.3', checksum='b' * 64)
        self.assertEqual(self.finish()['synced'], 0)
        self.assertEqual(len(self.requests), 3)

    def test_bad_digest_keeps_old_plugin_and_reports_failure(self):
        self.add('sample')
        self.save('sync', 'sample')
        self.files[self.entries[0]['url']] = b'wrong'
        result = self.finish()
        self.assertEqual((result['status'], result['failed'], result['synced']), ('partial', 1, 0))
        self.assertEqual((self.repo.payloads / 'sample.bin').read_bytes(), b'old-sample')
        self.assertEqual(self.finish()['queued'], 0)

    def test_no_actions_on_stale_cache_or_untrusted_index(self):
        self.add('sample')
        self.updates.check()
        self.save('sync', 'sample')
        self.entries.clear()
        with self.assertLogs(level='WARNING'):
            self.assertEqual(self.finish()['status'], 'failed')
            self.assertEqual(self.finish()['queued'], 0)
            self.updates.url = 'https://example.invalid/private'
            self.requests.clear()
            self.assertEqual(self.finish()['status'], 'failed')
        self.assertEqual(self.requests, [])
        self.assertNotIn('https:', self.path.read_text())
        self.assertEqual(self.notify.emit.call_count, 1)

    def test_busy_and_cancel_during_download(self):
        self.add('sample')
        self.save('sync', 'sample')
        with self.updates.applying, self.assertRaises(auto.Busy):
            self.plan.trigger()
        downloading, resume = threading.Event(), threading.Event()
        def slow(request, timeout):
            if request.full_url.startswith(MIRROR):
                downloading.set()
                resume.wait(5)
            return self.open(request, timeout)
        self.updates.opener = slow
        self.plan.trigger()
        self.assertTrue(downloading.wait(4))
        try:
            with self.assertRaises(auto.Busy):
                self.plan.trigger()
            self.save('manual')
        finally:
            resume.set()
        with self.plan.cv:
            self.assertTrue(self.plan.cv.wait_for(lambda: not self.plan.running, 5))
        self.assertEqual(self.plan.status()['next_run'], 0)
        self.assertEqual((self.repo.payloads / 'sample.bin').read_bytes(), b'old-sample')
        self.notify.emit.assert_not_called()

    def test_save_failure_does_not_enable_plan(self):
        with patch('storage.os.replace', side_effect=OSError('disk full')), self.assertRaises(OSError):
            self.save('notify')
        self.assertEqual(self.plan.status()['mode'], 'manual')
        self.assertIsNone(self.plan.worker)

    def test_restart_during_batch_keeps_first_approval_and_summary(self):
        self.add('first')
        self.add('second')
        self.save('sync', 'first', 'second')
        entered, release = threading.Event(), threading.Event()
        def slow(request, timeout):
            if request.full_url.endswith('second_new.bin'):
                entered.set()
                release.wait(6)
            return self.open(request, timeout)
        self.updates.opener = slow
        self.plan.trigger()
        self.assertTrue(entered.wait(5))
        with self.plan.cv:
            self.plan.stopped = True
        release.set()
        self.plan.stop()
        self.restart()
        state = self.plan.status()
        self.assertEqual(state['stale'], 0)
        self.assertEqual(state['last_result']['synced'], 1)
        self.assertEqual(self.finish()['synced'], 1)
        self.assertIn('first', self.notify.emit.call_args.args[2])
        self.assertIn('second', self.notify.emit.call_args.args[2])
        self.assertEqual(self.requests.count(MIRROR + 'first_new.bin'), 1)

    def test_failed_checkpoint_rolls_back_publication(self):
        self.add('sample')
        self.save('sync', 'sample')
        original = auto.atomic_write_json
        def write(path, data):
            if data.get('pending'):
                raise OSError('full')
            original(path, data)
        with patch.object(auto, 'atomic_write_json', side_effect=write):
            self.assertEqual(self.finish()['failed'], 1)
        self.assertEqual((self.repo.payloads / 'sample.bin').read_bytes(), b'old-sample')
        self.assertFalse((self.repo.payloads / 'sample_new.bin').exists())
        self.assertEqual(self.plan.status()['stale'], 0)

    def test_long_summary_has_counts_and_no_partial_lines(self):
        rows = [dict(name='A' * 55, version='1.23', state='synced') for _ in range(35)]
        _, text = auto._summary(rows, False)
        self.assertLessEqual(len(text), 1000)
        self.assertIn('35', text.splitlines()[0])
        self.assertTrue(text.splitlines()[-1].startswith('… +'))
        self.assertTrue(all(line.endswith('1.23') for line in text.splitlines()[1:-1]))


if __name__ == '__main__':
    unittest.main()
