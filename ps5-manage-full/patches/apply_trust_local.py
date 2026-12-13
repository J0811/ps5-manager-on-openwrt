#!/usr/bin/env python3
"""Allow the local LuCI API bridge (127.0.0.1) to call the admin API.

Only the local bridge is trusted; LAN clients on 8443 still need the normal
ps5-manage password/session.
"""
import pathlib
import sys

path = pathlib.Path(sys.argv[1]) / 'server' / 'server.py'
text = path.read_text(encoding='utf-8')

old = '''    def require_session(self, write=False):
        session = self.server.auth.session(self.token())
'''
new = '''    def require_session(self, write=False):
        settings = getattr(getattr(self.server, 'app', None), 'settings', None)
        host_ip = getattr(settings, 'host_ip', '')
        if self.client_address[0] in ('127.0.0.1', '::1', host_ip):
            # Local LuCI bridge: the LuCI session is checked by the CGI.
            return {'csrf': self.headers.get('X-CSRF-Token', '')}
        session = self.server.auth.session(self.token())
'''

if old not in text:
    raise SystemExit('require_session() block not found; upstream server.py changed')

path.write_text(text.replace(old, new, 1), encoding='utf-8')
print('patched', path)
