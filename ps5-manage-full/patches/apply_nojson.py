#!/usr/bin/env python3
"""Make ps5-manage's policy.py work with nftables-nojson.

Usage: apply_nojson.py <src-dir>
"""
import pathlib
import sys

path = pathlib.Path(sys.argv[1]) / 'server' / 'policy.py'
text = path.read_text(encoding='utf-8')

old_apply = '''        with self.lock:
            tables = json.loads(self._run(["nft", "-j", "list", "tables"]).stdout)
            exists = any(row.get("table", {}).get("family") == "inet" and
                         row.get("table", {}).get("name") == "ps5guard"
                         for row in tables["nftables"])
'''
new_apply = '''        with self.lock:
            probe = self.runner(["nft", "list", "table", "inet", "ps5guard"],
                                 capture_output=True, text=True, timeout=10)
            exists = probe.returncode == 0
'''

old_counters = '''        with self.lock:
            result = json.loads(self._run(["nft", "-j", "list", "table", "inet", "ps5guard"]).stdout)
            if not isinstance(result, (dict, list)):
                raise ValueError("nft counters response must be a JSON object or array")
            return result
'''
new_counters = '''        with self.lock:
            try:
                result = json.loads(self._run(["nft", "-j", "list", "table", "inet", "ps5guard"]).stdout)
            except Exception:
                return {}
            if not isinstance(result, (dict, list)):
                return {}
            return result
'''

if old_apply not in text:
    raise SystemExit('apply() block not found; upstream policy.py changed')
if old_counters not in text:
    raise SystemExit('counters() block not found; upstream policy.py changed')

text = text.replace(old_apply, new_apply).replace(old_counters, new_counters)
path.write_text(text, encoding='utf-8')
print('patched', path)
