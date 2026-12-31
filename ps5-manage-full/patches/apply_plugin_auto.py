"""Wire the opt-in plugin worker into the authenticated upstream API."""
from pathlib import Path
import sys

root = Path(sys.argv[1]) / 'server'


def patch(filename, changes):
    path = root / filename
    text = path.read_text(encoding='utf-8')
    for old, new in changes:
        if text.count(old) != 1:
            raise SystemExit(f'Unexpected plugin schedule integration point in {filename}: {old!r}')
        text = text.replace(old, new)
    compile(text, filename, 'exec')
    path.write_text(text, encoding='utf-8')


# The worker acquires this lock without blocking before calling check().
patch('plugin_updates.py', [
    ('self.lock = threading.Lock()', 'self.lock = threading.RLock()'),
    ('Nothing here runs on a timer:', 'In the upstream manual flow,'),
])
patch('notify.py', [
    ("    'gateway.error': '网关出错',", "    'gateway.error': '网关出错', 'plugin.updates': '插件更新摘要',"),
    ("                    found.append({**item, **self._secrets(item)})",
     "                    values = self._secrets(item)\n"
     "                    if values.get(REQUIRED_SECRET[item['type']]):\n"
     "                        found.append({**item, **values})"),
    ("            if count:\n                self._ensure_worker()\n            return count",
     "            if count:\n                self._ensure_worker()\n"
     "            else:\n                with self.cond:\n                    self.recent.pop(dedup, None)\n"
     "            return count"),
])
patch('server.py', [
    ('import openwrt_proxy\n', 'import openwrt_proxy\nfrom openwrt_plugin_auto import PluginSchedule, Busy as ScheduleBusy\n'),
    ('    def get_repo(self):', """    def get_plugin_schedule(self):
        try:
            state = self.server.plugin_schedule.status()
        except (OSError, ValueError):
            self.send_body(500, {'error': '无法读取插件更新计划'})
            return
        self.send_body(200, state)

    def post_plugin_schedule(self, body):
        try:
            if self.path.split('?', 1)[0].endswith('/run'):
                self.server.plugin_schedule.trigger()
            else:
                self.server.plugin_schedule.save(body)
        except ScheduleBusy:
            self.send_body(409, {'error': '插件更新任务正在运行'})
            return
        except OSError:
            self.send_body(500, {'error': '无法保存插件更新计划'})
            return
        self.get_plugin_schedule()

    def get_repo(self):"""),
    ("    '/api/repo': Route('get_repo', exact=True),",
     "    '/api/repo': Route('get_repo', exact=True),\n"
     "    '/api/repo/auto': Route('get_plugin_schedule', exact=True),"),
    ("    '/api/repo/upstream/check': _json_route('post_upstream_check'),",
     "    '/api/repo/upstream/check': _json_route('post_upstream_check'),\n"
     "    '/api/repo/auto': _json_route('post_plugin_schedule'),\n"
     "    '/api/repo/auto/run': _json_route('post_plugin_schedule'),"),
    ('    admin.app.updates = UpdateManager(data,',
     "    admin.plugin_schedule = PluginSchedule(data / 'plugin-auto.json', admin.plugin_updates,\n"
     "                                           admin.app.console.notifier)\n"
     '    admin.app.updates = UpdateManager(data,'),
    ('    admin.app.console.saves_auto.start()', '    admin.app.console.saves_auto.start()\n    admin.plugin_schedule.start()'),
    ('    stop.wait()\n    stop_event.set()', '    stop.wait()\n    admin.plugin_schedule.stop()\n    stop_event.set()'),
])
