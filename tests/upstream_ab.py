"""Offline regression checks for the selected upstream fixes after prepare.sh."""
import ftplib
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
import zipfile

PACKAGE = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(PACKAGE / d) for d in ('files', 'src/server', 'src/vendor')]
from activity import LabelsStore
from backup import BackupError, BackupService
import cheats_manager
import game_services
import netproxy
import notify
import plugin_updates
import saves_manager as saves
import storage

# The host runner need not install the console's Remote Play dependencies.
with patch.dict(sys.modules, api_console=Mock()):
    from server import AuthManager, change_password


class LocalState(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_failed_replace_preserves_disk_and_memory(self):
        path = self.root / 'labels.json'
        labels = LabelsStore(path)
        labels.set('domain:example.org', 'original')
        before = labels.all()
        with patch.object(storage.os, 'replace', side_effect=OSError('no space')), self.assertRaises(OSError):
            labels.set('domain:example.org', 'replacement')
        self.assertEqual(labels.all(), before)
        self.assertEqual(json.loads(path.read_text()), before)
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_change_password_revokes_sessions_after_restart(self):
        credentials = self.root / 'credentials.json'
        sessions = self.root / 'sessions.json'
        initial = self.root / 'initial-password'
        initial.write_text('temporary-password')
        auth = AuthManager(AuthManager.make_credentials(initial.read_text()), sessions)
        token, csrf = auth.login('local', initial.read_text())
        self.assertEqual(AuthManager(auth.credentials, sessions).session(token)['csrf'], csrf)
        change_password(auth, credentials, initial.read_text(), 'replacement-password')
        self.assertFalse(initial.exists())
        self.assertIsNone(auth.session(token))
        restarted = AuthManager(json.loads(credentials.read_text()), sessions)
        self.assertIsNone(restarted.session(token))
        self.assertTrue(restarted.verify('replacement-password'))
        self.assertFalse(restarted.verify('temporary-password'))

    def test_password_stays_unchanged_if_persisted_revocation_fails(self):
        credentials = self.root / 'credentials.json'
        auth = AuthManager(AuthManager.make_credentials('temporary-password'), self.root / 'sessions.json')
        storage.atomic_write_json(credentials, auth.credentials)
        before = credentials.read_bytes()
        with patch.object(storage.os, 'replace', side_effect=OSError('no space')), self.assertRaises(OSError):
            change_password(auth, credentials, 'temporary-password', 'replacement-password')
        self.assertEqual(credentials.read_bytes(), before)
        self.assertTrue(auth.verify('temporary-password'))

    def test_in_flight_login_cannot_revive_an_old_password(self):
        auth = AuthManager({'version': 'old'})

        def change_during_validation(creds, password):
            auth.credentials = {'version': 'new'}
            return True

        with patch.object(auth, '_verify_credentials', change_during_validation), self.assertRaises(PermissionError):
            auth.login('local', 'stale')
        self.assertFalse(auth.sessions)

    def test_malformed_session_records_are_ignored(self):
        path = self.root / 'sessions.json'
        storage.atomic_write_json(path, {'sessions': [None, {'key': 'x', 'csrf': 'y', 'expires': 'later'}]})
        self.assertFalse(AuthManager({}, path).sessions)

    def test_channel_validation_never_saves_invalid_data(self):
        store = notify.NotifyStore(self.root / 'notify.json', Mock())
        for raw in ({'type': 'webhook', 'url': 'https://example.org/bad\npath'},
                    {'type': 'ntfy', 'topic': 'events', 'token': 'a\rb'},
                    {'type': 'bark', 'device_key': 'invalid/key'}):
            with self.subTest(kind=raw['type']), self.assertRaises(notify.NotifyError):
                store.save(raw)
        self.assertFalse(store.path.exists())
        self.assertEqual(store.list_public(), [])

    def test_parallel_restore_discards_only_second_upload(self):
        service = BackupService(self.root, Mock(), Mock())
        current = service.receive(io.BytesIO(b'first'), 5)
        pending = service.receive(io.BytesIO(b'second'), 6)
        with service._restore_lock, self.assertRaises(BackupError):
            service.restore(pending)
        self.assertFalse(pending.exists())
        self.assertEqual(current.read_bytes(), b'first')


class Outbound(unittest.TestCase):
    def test_invalid_proxy_cannot_fall_back_to_direct(self):
        config = {'mode': 'http', 'host': 'localhost', 'port': 8080, 'credentials_ok': False}
        with self.assertRaises(netproxy.ProxyError):
            netproxy.opener(config=config)
        self.assertFalse(netproxy.probe(config=config)['ok'])

    def test_socks_handshake_uses_one_deadline(self):
        sock = Mock()
        sock.recv.return_value = b'x'
        with patch.object(netproxy.time, 'monotonic', side_effect=[1, 3]), self.assertRaises(OSError):
            netproxy._recv_exact(sock, 2, deadline=2)
        sock.recv.assert_called_once_with(2)

    def test_release_outranks_candidate_and_beta(self):
        for newer, older in [('v1.13', 'v1.13-rc2'), ('v1.13-rc1', 'v1.13-beta4')]:
            self.assertTrue(plugin_updates.local_is_newer(newer, older))
            self.assertFalse(plugin_updates.local_is_newer(older, newer))

    def test_plugin_redirect_requires_https(self):
        request = urllib.request.Request('https://example.org/catalog')
        with self.assertRaises(urllib.error.HTTPError):
            plugin_updates._HttpsOnlyRedirect().redirect_request(
                request, None, 302, 'Found', {}, 'http://example.org/catalog')

    def test_notification_redirect_checks_origin(self):
        request = urllib.request.Request('https://example.org/event', headers={'Authorization': 'Bearer test'})
        redirect = notify._SameScheme()
        with patch.object(notify, 'is_private', side_effect=lambda host: host == 'localhost'):
            with self.assertRaises(urllib.error.HTTPError):
                redirect.redirect_request(request, None, 302, 'Found', {}, 'https://localhost/')
            other = redirect.redirect_request(request, None, 302, 'Found', {}, 'https://other.example.org/')
            self.assertFalse(other.has_header('Authorization'))


class Restore(unittest.TestCase):
    def test_only_confirmed_empty_slot_can_skip_safety_backup(self):
        with tempfile.TemporaryDirectory() as root:
            manager = saves.SavesManager(Mock(), Mock(), root, client_factory=Mock())
            manager._open_ftp = Mock(return_value=(Mock(), 2120))
            job = dict(nas_id='nas', nas_path='/backup.zip', target_user='10000000',
                       safety_backup=True, host='console', bytes_done=0)
            extracted = [('slot', Path(root) / 'slot')]
            with patch.object(saves, '_nas_read_to_file'), \
                    patch.object(saves, '_extract_zip_strict', return_value=({}, extracted, 'PPSA01342')), \
                    patch.object(saves, '_ftp_upload_file') as upload:
                for failure in (saves.SaveError('FTP failed'), saves.NasError('NAS full')):
                    with patch.object(manager, '_pack_save_to_zip', side_effect=failure), \
                            self.assertRaises(type(failure)):
                        manager._exec_restore(job, threading.Event())
                upload.assert_not_called()
                with patch.object(manager, '_pack_save_to_zip', side_effect=saves._NoSaveData('empty')):
                    manager._exec_restore(job, threading.Event())
                upload.assert_called_once()
                self.assertEqual(job['state'], 'done')

    def test_ftp_listing_failure_does_not_mean_empty(self):
        for parent, error in (([{'name': 'PPSA01342'}], saves.SaveError), ([], saves._NoSaveData)):
            with patch.object(saves, '_ftp_entries', side_effect=[ftplib.error_perm('550'), parent]), \
                    self.assertRaises(error) as raised:
                list(saves._ftp_walk(Mock(), '/saves/PPSA01342', strict=True))
            self.assertIs(type(raised.exception), error)

    def test_save_expansion_is_checked_against_bytes_actually_read(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / 'backup.zip'
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('PPSA01342/slot', b'x')
            with patch.object(saves, 'MAX_SAVE_ZIP', 4), \
                    patch.object(zipfile.ZipFile, 'open', return_value=io.BytesIO(b'12345')), \
                    self.assertRaises(saves.SaveError):
                saves._extract_zip_strict(source, Path(root) / 'out')

    def test_cheat_zip_expansion_is_bounded(self):
        source = io.BytesIO()
        with zipfile.ZipFile(source, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('etaHEN/cheats/json/CUSA12345.json', b' ' * 6000)
        with patch.object(zipfile.ZipFile, 'open') as member:
            result = game_services.parse_cheat_zip(source.getvalue(), max_zip_bytes=4096, max_member_bytes=8192)
        member.assert_not_called()
        self.assertFalse(result['files'])
        self.assertTrue(any('上限' in warning for warning in result['warnings']))

    def test_restore_zip_skips_members_above_remaining_budget(self):
        source = io.BytesIO()
        with zipfile.ZipFile(source, 'w') as archive:
            archive.writestr('json/CUSA12345.json', b'123')
            archive.writestr('json/CUSA12346.json', b'456')
        manager = Mock()
        manager.write_file.return_value = {'path': 'CUSA12345.json'}
        with patch.object(cheats_manager, 'CHEAT_ZIP_MAX', 4), \
                patch.object(zipfile.ZipFile, 'open', autospec=True, side_effect=zipfile.ZipFile.open) as member:
            written, warnings = cheats_manager.CheatsManager._restore_zip_bytes(manager, source.getvalue())
        self.assertEqual(written, ['CUSA12345.json'])
        self.assertTrue(warnings)
        member.assert_called_once()


if __name__ == '__main__':
    unittest.main()
