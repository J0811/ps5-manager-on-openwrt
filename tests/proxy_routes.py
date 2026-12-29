"""Exercise the prepared outbound call sites offline, including actual HTTP routing."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import http.server
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import urllib.request

PACKAGE = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(PACKAGE / d) for d in ('files', 'src/server')]
import host_updates
import netproxy
import notify
import openwrt_proxy as routing
import openwrt_proxy_detect as detect
import plugin_updates
import updates


class Endpoint(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.server.label)


class Routes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(netproxy.configure, netproxy.configured())
        self.path = Path(tmp.name) / 'proxy.json'
        self.settings = {'mode': 'http', 'host': 'proxy.example', 'port': 8080,
                         'username': 'alice', 'password': 'private-value'}
        self.providers = [
            {'id': k, 'label': k, 'mode': 'socks5', 'port': 7891 + i}
            for i, k in enumerate(reversed(routing.PROVIDERS))]
        detector = patch.object(detect, 'discover', return_value=self.providers)
        self.discover = detector.start()
        self.addCleanup(detector.stop)
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_legacy_configuration_partial_updates_and_secrecy(self):
        box = Mock()
        box.seal.return_value = 'sealed'
        box.open.return_value = ('alice', 'private-value')
        self.path.write_text(json.dumps(dict(mode='http', host='proxy.example',
                                             port=8080, username='alice', secret='sealed')))
        store = netproxy.ProxyStore(self.path, box)
        netproxy.configure(store.get())
        self.assertEqual(set(routing.status()['routes'].values()), {'inherit'})
        store.save({'routes': {'service': 'direct', 'download': 'auto'}})
        store.save(dict(self.settings, password='', keep_password=True))
        store.save({'routes': {'index': 'passwall'}})
        saved = netproxy.ProxyStore(self.path, box).get()
        self.assertEqual(saved['password'], 'private-value')
        self.assertEqual(saved['routes']['index'], 'passwall')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        netproxy.configure(saved)
        state = routing.status()
        self.assertEqual(state['effective_routes']['service']['mode'], 'direct')
        self.assertEqual(state['effective_routes']['download']['provider'], 'openclash')
        self.assertNotIn('private-value', json.dumps(state) + self.path.read_text())
        self.assertNotIn('sealed', json.dumps(state))
        box.open.side_effect = ValueError('cannot decrypt')
        before = self.path.read_bytes()
        with self.assertRaises(netproxy.ProxyError):
            store.save({'routes': {'notify': 'direct'}})
        self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_policy_and_failed_save(self):
        store = netproxy.ProxyStore(self.path)
        store.save({'mode': 'direct'})
        before = store.get()
        for routes in (None, [], {'unknown': 'direct'}, {'service': []}, {'notify': 'ftp'}):
            with self.assertRaises(netproxy.ProxyError):
                store.save({'routes': routes})
        with patch('storage.os.replace', side_effect=OSError('no space')), self.assertRaises(OSError):
            store.save({'routes': {'download': 'auto'}})
        self.assertEqual(store.get(), before)
        self.assertEqual(netproxy.ProxyStore(self.path).get(), before)

    def test_password_bound_to_account_and_endpoint(self):
        blank = dict(self.settings, password='', keep_password=True)
        self.assertEqual(routing.validate(blank, self.settings)['password'], 'private-value')
        for change in ({'mode': 'socks5'}, {'host': 'other.example'}, {'port': '9999'},
                       {'username': 'bob'}, {'keep_password': False}):
            self.assertFalse(routing.validate(dict(blank, **change), self.settings)['password'])

    def test_bad_http_response(self):
        error = http.client.BadStatusLine('private-value')
        with patch.object(netproxy, 'probe', side_effect=error):
            result = routing.probe({'mode': 'direct'}, 'download')
            self.assertFalse(result['ok'])
            self.assertNotIn('private-value', str(result))
        with patch.object(routing, 'opener') as proxy:
            proxy.return_value.open.side_effect = error
            with self.assertRaises(OSError) as caught:
                updates.fetch_bytes(updates.LATEST, 10)
            self.assertNotIn('private-value', str(caught.exception))

    def test_provider_priority_and_no_credential_forwarding(self):
        for key in routing.PROVIDERS + ('auto',):
            config = dict(self.settings, routes={'index': key})
            selected, route = routing._resolve('index', config)
            self.assertEqual(route['provider'], 'openclash' if key == 'auto' else key)
            self.assertEqual(selected['host'], '127.0.0.1')
            self.assertNotIn('username', selected)
            self.assertNotIn('password', selected)
        self.discover.return_value = self.providers[:1]
        for key in ('openclash', 'configured'):
            netproxy.configure({'mode': 'direct', 'routes': {'index': key}})
            with self.assertRaises(OSError):
                routing.opener('index', urllib.request.HTTPRedirectHandler)
        self.discover.return_value = []
        with self.assertRaises(netproxy.ProxyError):
            routing._resolve('service', dict(self.settings, routes={'service': 'auto'}))

    def test_fixed_test_destinations_and_error_redaction(self):
        cfg = routing.validate({'mode': 'direct', 'url': 'http://example.invalid/'})
        with patch.object(netproxy, 'probe', return_value={'ok': True}) as probe:
            for purpose, target in zip(routing.PURPOSES, (
                    updates.LATEST, host_updates.LATEST, plugin_updates.DEFAULT_URL,
                    netproxy.TEST_URL, 'https://api.telegram.org/')):
                state = routing.probe(cfg, purpose)
                self.assertEqual(state['route']['mode'], 'direct')
                self.assertEqual(probe.call_args.kwargs['url'], target)
            with self.assertRaises(netproxy.ProxyError):
                routing.probe(cfg, 'https://example.invalid')
            probe.return_value = {'ok': False, 'error': 'private-value'}
            self.assertNotIn('private-value', str(routing.probe(cfg, 'notify')))
        self.discover.assert_not_called()

    def test_actual_call_sites_and_retry(self):
        op = Mock()
        op.open.side_effect = lambda *args, **kwargs: io.BytesIO(b'xyz')
        fake = Mock(MAX_UPLOAD=100)
        manager = plugin_updates.PluginUpdates(fake, self.path)
        with patch.object(routing, 'opener', return_value=op) as use:
            updates.fetch_bytes(updates.LATEST, 10)
            host_updates.fetch_bytes(host_updates.LATEST, 10)
            manager._fetch(plugin_updates.DEFAULT_URL, 10, 3)
            entry = {'version': '1', 'name': 'test', 'checksum': hashlib.sha256(b'xyz').hexdigest()}
            op.open.side_effect = [OSError('timeout'), io.BytesIO(b'xyz')]
            with patch.object(manager, '_release_urls', return_value=['https://a.invalid', 'https://b.invalid']):
                self.assertEqual(manager._release_bytes(entry, 'test.bin'), b'xyz')
            # Numeric public address keeps DNS policy out of this offline test.
            notify.default_opener('https://1.1.1.1/', True)
            notify.default_opener('https://1.1.1.1/', False)
            notify.default_opener('http://192.168.1.1/', True)
        self.assertEqual([c.args[0] for c in use.call_args_list],
                         ['service', 'webkit', 'index', 'download', 'download', 'notify'])

    def listener(self, label):
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Endpoint)
        server.label = label
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def test_concurrent_routes_without_global_changes(self):
        origin, local = self.listener(b'origin'), self.listener(b'proxy')
        os.environ['NO_PROXY'] = '*'
        config = {'mode': 'http', 'host': '127.0.0.1', 'port': local,
                  'routes': {'index': 'direct', 'download': 'configured', 'notify': 'auto'}}
        netproxy.configure(config)
        self.discover.return_value = [dict(id='openclash', mode='http', port=local)]
        def get(purpose):
            client = routing.opener(purpose, urllib.request.HTTPRedirectHandler)
            with client.open(f'http://127.0.0.1:{origin}/test', timeout=4) as response:
                return response.read()
        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(list(pool.map(get, ['index', 'download', 'notify'] * 3)),
                             [b'origin', b'proxy', b'proxy'] * 3)
        self.assertEqual(netproxy.configured(), config)


if __name__ == '__main__':
    unittest.main()
