"""Standalone language selection and UCI cache invalidation, without an OpenWrt host."""
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'ps5-manage-full'
sys.path[:0] = [str(ROOT / d) for d in ('files', 'src/server', 'src/vendor')]
import openwrt_runtime as runtime


class Language(unittest.TestCase):
    def setUp(self):
        runtime._luci_languages.cache_clear()
        self.addCleanup(runtime._luci_languages.cache_clear)
        self.config = SimpleNamespace(st_ino=1, st_mtime_ns=1)
        self.stat = patch.object(runtime.os, 'stat', return_value=self.config)
        self.run = patch.object(runtime.subprocess, 'run')
        self.stat.start()
        self.addCleanup(self.stat.stop)
        self.command = self.run.start()
        self.addCleanup(self.run.stop)

    def configure(self, code):
        self.config.st_mtime_ns += 1
        self.command.return_value.stdout = (
            f"luci.main.lang='{code}'\nluci.languages.zh_cn='Chinese'\n"
            "luci.languages.ja='Japanese'\nluci.languages.fr='French'\n"
        )

    def test_config_change(self):
        headers = {'Accept-Language': 'zh-CN', 'Cookie': 'ps5_language=ja'}
        for code, expected in [('en', 'index.en.html'), ('ja', 'index.ja.html'),
                               ('zh_TW', 'index.html'), ('de', 'index.en.html'),
                               ('../ja', 'index.en.html')]:
            self.configure(code)
            self.assertEqual(runtime.web_index(headers), expected)
            self.assertEqual(runtime.web_index({}), expected)
        self.assertEqual(self.command.call_count, 5)

    def test_auto(self):
        self.configure('auto')
        for accept, expected in [('zh-CN,ja', 'index.html'), ('ja-JP,zh-CN', 'index.ja.html'),
                                 ('xx,ja;q=0.9', 'index.ja.html'), ('fr,ja', 'index.en.html'),
                                 ('xx', 'index.en.html'), ('', 'index.en.html')]:
            self.assertEqual(runtime.web_index({'Accept-Language': accept}), expected)
        self.command.assert_called_once()

    def test_transient_error(self):
        self.configure('ja')
        self.command.side_effect = subprocess.TimeoutExpired('uci', 2)
        self.assertEqual(runtime.web_index({}), 'index.en.html')
        self.command.side_effect = None
        self.assertEqual(runtime.web_index({}), 'index.ja.html')


if __name__ == '__main__':
    unittest.main()
