"""Offline checks for scripts/benchmark-openwrt.py. No router or real sockets."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'benchmark', Path(__file__).resolve().parents[1] / 'scripts/benchmark-openwrt.py')
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


class BenchmarkTests(unittest.TestCase):
    def test_service_pids(self):
        responses = [json.dumps({name: {'instances': {
            'old': {'running': False},
            'network_check': {'running': True, 'pid': 20},
            'current': {'running': True, 'pid': index, 'command': ['private']}}}})
                     for index, name in enumerate(bench.SERVICES, 1)]
        with patch.object(bench, 'command', side_effect=responses):
            self.assertEqual(bench.service_pids(), dict(zip(bench.SERVICES, [1, 2, 3])))
        with patch.object(bench, 'command', return_value='{"ps5-manage":{"instances":{}}}'):
            with self.assertRaises(ValueError):
                bench.service_pids()

    def test_proc_fields(self):
        stat = b'42 (name ) with spaces) S ' + b' '.join(str(i).encode() for i in range(4, 24))
        with patch.object(Path, 'read_bytes', return_value=stat):
            self.assertEqual(bench.cpu(42), (22, 29))
        with patch.object(Path, 'read_bytes', return_value=b'Rss:  1536 kB\nPss: 1024 kB\nPss_Anon: 512 kB\n'):
            self.assertEqual(bench.memory(42), (1536, 1024))
        with patch.object(Path, 'read_bytes', side_effect=[PermissionError(), b'VmRSS:\t4096 kB\n']):
            self.assertEqual(bench.memory(42), (4096, None))

    def test_sample_units_and_nearest_ranks(self):
        pids = dict(zip(bench.SERVICES, [10, 11, 12]))
        counters = [(5, 0)] * 3 + [(5, 10), (5, 100), (5, 0)] * 2
        with (patch.object(bench, 'service_pids', return_value=pids),
              patch.object(bench, 'cpu', side_effect=counters),
              patch.object(bench, 'memory', side_effect=[(100, 80), (200, None), (50, 40)]),
              patch.object(bench.os, 'sysconf', return_value=100),
              patch.object(bench.time, 'monotonic', side_effect=[50.0, 60.0]),
              patch.object(bench.time, 'sleep') as sleep,
              patch.object(bench, 'version_request', side_effect=[9999] + list(range(20, 0, -1))),
              patch.object(bench, 'command', return_value=b'ps5-manage-full - 0.3.2-r1\n')):
            result = bench.sample(10, 20)
            sleep.assert_called_once_with(10)
        self.assertEqual(result['package'], '0.3.2-r1')
        self.assertEqual(result['services']['ps5-manage']['cpu_pct_one_core'], 1.0)
        self.assertEqual(result['total'], dict(cpu_pct_one_core=11.0, rss_kib=350, pss_kib=None))
        self.assertEqual(result['unix_version_http'], dict(requests=20, p50_ms=10, p95_ms=19))

    def test_detect_restart(self):
        pids = dict(zip(bench.SERVICES, [10, 11, 12]))
        with (patch.object(bench, 'service_pids', return_value=pids),
              patch.object(bench, 'cpu', side_effect=[(10, 2)] * 3 + [(20, 3)] * 3),
              patch.object(bench.time, 'sleep')):
            with self.assertRaises(ValueError):
                bench.sample(5, 20)

    def test_http_must_be_ready(self):
        with patch.object(bench.socket, 'socket') as factory:
            sock = factory.return_value.__enter__.return_value
            for ready in (True, False):
                data = json.dumps({'version': 'test', 'ready': ready}).encode()
                sock.makefile.return_value = io.BytesIO(
                    b'HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n' % len(data) + data)
                if ready:
                    self.assertGreaterEqual(bench.version_request(), 0)
                else:
                    with self.assertRaises(ValueError):
                        bench.version_request()
            self.assertEqual(sock.connect.call_args.args[0], '/var/run/ps5-manage/luci.sock')
            self.assertTrue(sock.sendall.call_args.args[0].startswith(b'GET /api/version '))

    def test_poll_timer(self):
        with (patch.object(bench, 'version_request', side_effect=[OSError(), 1]),
              patch.object(bench.time, 'monotonic', side_effect=[1, 1, 1.1, 1.132]),
              patch.object(bench.time, 'sleep')):
            self.assertEqual(bench.wait_ready(5), 132.0)

    def test_error_output_is_redacted(self):
        output = io.StringIO()
        with (patch.object(bench.sys, 'argv', ['benchmark-openwrt.py']),
              patch.object(bench, 'sample', side_effect=ValueError('private')),
              contextlib.redirect_stdout(output)):
            self.assertEqual(bench.main(), 1)
        self.assertEqual(json.loads(output.getvalue())['error'], 'ValueError')
        self.assertNotIn('private', output.getvalue())


if __name__ == '__main__':
    unittest.main()
