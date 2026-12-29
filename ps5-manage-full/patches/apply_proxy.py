"""Attach route selection to the pinned runtime after upstream backports."""
from pathlib import Path
import sys

root = Path(sys.argv[1]) / 'server'


def patch(name, changes):
    path = root / name
    source = path.read_text(encoding='utf-8')
    for old, new, *count in changes:
        if source.count(old) != (count[0] if count else 1):
            raise SystemExit(f'Unexpected proxy integration point in {name}: {old!r}')
        source = source.replace(old, new)
    compile(source, name, 'exec')
    path.write_text(source, encoding='utf-8')


patch('netproxy.py', [
    ("'secret': str(document.get('secret') or ''),",
     "'secret': str(document.get('secret') or ''), 'routes': document.get('routes', {}),"),
    ("'password': '', 'credentials_ok': True}", "'password': '', 'credentials_ok': True,\n"
     "                      'routes': data.get('routes', {})}"),
    ("        _atomic_json(self.path, document)",
     "        from storage import atomic_write_json\n"
     "        atomic_write_json(self.path, document, indent=1)"),
    ("        return validate(raw, existing)", "        from openwrt_proxy import validate\n"
     "        return validate(raw, existing)"),
    ("config = validate(raw, existing)", "config = self.validate(raw, existing)"),
    ("document = {'version': 1, 'mode': config['mode'],",
     "document = {'version': 1, 'routes': config['routes'], 'mode': config['mode'],"),
    ("    if not effective['url'] or effective['mode'] in ('direct', ''):\n        handlers",
     "    required = (config or {}).get('require_proxy')\n"
     "    if not effective['url'] or effective['mode'] in ('direct', ''):\n"
     "        if required:\n            raise ProxyError('该项要求使用代理，请先配置可用的代理')\n"
     "        handlers"),
    ("        handlers = [urllib.request.ProxyHandler({'http': effective['url'],",
     "        from openwrt_proxy import ExplicitProxyHandler\n"
     "        handler = ExplicitProxyHandler if required else urllib.request.ProxyHandler\n"
     "        handlers = [handler({'http': effective['url'],"),
])

patch('server.py', [
    ('import netproxy\n', 'import netproxy\nimport openwrt_proxy\n'),
    ('netproxy.status()', 'openwrt_proxy.status()', 2),
    ('            store.save(body)\n        except netproxy.ProxyError as exc:',
     '            with store.lock:\n                store.save(body)\n'
     '                netproxy.configure(store.get())\n'
     "        except OSError:\n            self.send_body(500, {'error': '无法写入代理配置'})\n"
     '            return\n        except netproxy.ProxyError as exc:'),
    ('        netproxy.configure(store.get())\n        state =', '        state ='),
    ('            config = store.validate(body, store.get())',
     '            config = store.validate(body, store.get())\n'
     "            result = openwrt_proxy.probe(config, body.get('purpose'))"),
    ("""        result = netproxy.probe(config)
        if result.get('ok'):
            self.send_body(200, result)
        else:
            self.send_body(502, {'error': result.get('error') or '代理测试失败',
                                 'elapsed_ms': result.get('elapsed_ms', 0)})""",
     "        self.send_body(200 if result.get('ok') else 502, result)"),
])

for name, purpose in (('updates.py', 'service'), ('host_updates.py', 'webkit')):
    patch(name, [
        ('import netproxy\n', 'import netproxy\nimport openwrt_proxy\n'),
        ('netproxy.opener(redirect=GithubRedirect).open(request, timeout=30)',
         f"openwrt_proxy.fetch('{purpose}', request, 30, GithubRedirect)"),
        ('netproxy.hint()', f'openwrt_proxy.hint("{purpose}")', 2),
    ])

patch('notify.py', [
    ('        import netproxy\n        return netproxy.opener(redirect=_SameScheme)',
     "        import openwrt_proxy\n        return openwrt_proxy.opener('notify', redirect=_SameScheme)"),
])

patch('plugin_updates.py', [
    ('import netproxy\n', 'import openwrt_proxy\n'),
    ('def _open(request, timeout):', "def _open(request, timeout, purpose='index'):"),
    ('netproxy.opener(redirect=_HttpsOnlyRedirect).open(request, timeout=timeout)',
     'openwrt_proxy.fetch(purpose, request, timeout, _HttpsOnlyRedirect)'),
    ('def _fetch(self, url, limit, timeout, progress=None):',
     "def _fetch(self, url, limit, timeout, progress=None, purpose='index'):"),
    ('with self.opener(request, timeout=timeout) as response:',
     "with (_open(request, timeout, purpose) if self.opener is _open else\n"
     "                  self.opener(request, timeout=timeout)) as response:"),
    ('self._fetch(url, self.repo.MAX_UPLOAD, self.download_timeout,',
     "self._fetch(url, self.repo.MAX_UPLOAD, self.download_timeout, purpose='download',"),
    ('netproxy.hint()', 'openwrt_proxy.hint(purpose)'),
])
