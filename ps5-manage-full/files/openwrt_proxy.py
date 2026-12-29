"""Per-request proxy policy shared by LuCI and the standalone UI."""
import base64
from contextlib import contextmanager
import http.client
import urllib.parse
import urllib.request

import netproxy
import openwrt_proxy_detect

PURPOSES = ('service', 'webkit', 'index', 'download', 'notify')
PROVIDERS = ('openclash', 'passwall', 'passwall2', 'mihomo', 'singbox')
CHOICES = ('inherit', 'direct', 'configured', 'auto') + PROVIDERS


def _routes(raw):
    if not isinstance(raw, dict) or any(
            key not in PURPOSES or value not in CHOICES for key, value in raw.items()):
        raise netproxy.ProxyError('分项代理配置无效')
    return {key: raw.get(key, 'inherit') for key in PURPOSES}


def validate(raw, existing=None):
    """Accept old clients and partial route edits, keeping sealed credentials."""
    if not isinstance(raw, dict):
        raise netproxy.ProxyError('代理配置格式不正确')
    old = existing or {}
    if 'mode' not in raw and 'routes' in raw:
        raw = dict(old, routes=raw['routes'])
    config = netproxy.validate(raw)
    # Never transfer a stored password to a new server, port or account,
    # even when an old client asks to keep it.
    if (config['mode'] in ('http', 'socks5') and not raw.get('password')
            and raw.get('keep_password', True)
            and all(config[k] == old.get(k) for k in ('mode', 'host', 'port', 'username'))):
        if not old.get('credentials_ok', True):
            raise netproxy.ProxyError('已保存的代理账号无法解密，请重新填写密码')
        config['password'] = old.get('password', '')
    updates = raw.get('routes', {})
    _routes(updates)
    old_routes = {} if len(updates) == len(PURPOSES) else _routes(old.get('routes', {}))
    config['routes'] = _routes({**old_routes, **updates})
    return config


class ExplicitProxyHandler(urllib.request.ProxyHandler):
    """Do not let urllib's process-wide no_proxy override a required proxy."""
    def proxy_open(self, req, proxy, type):
        parts = urllib.parse.urlsplit(proxy)
        if parts.username or parts.password:
            user = urllib.parse.unquote(parts.username or '')
            password = urllib.parse.unquote(parts.password or '')
            auth = base64.b64encode(f'{user}:{password}'.encode()).decode('ascii')
            req.add_unredirected_header('Proxy-Authorization', 'Basic ' + auth)
        req.set_proxy(parts.netloc.rsplit('@', 1)[-1], parts.scheme)


def _resolve(purpose, config, providers=None):
    if purpose not in PURPOSES:
        raise netproxy.ProxyError('不支持的代理用途')
    choice = _routes(config.get('routes', {}))[purpose]
    selected = config
    provider = ''
    if choice == 'direct':
        selected = {'mode': 'direct'}
    elif choice in PROVIDERS or choice == 'auto':
        if providers is None:
            providers = openwrt_proxy_detect.discover(choice=choice)
        available = {p['id']: p for p in providers}
        names = PROVIDERS if choice == 'auto' else (choice,)
        match = next((available[k] for k in names if k in available), None)
        if not match:
            raise netproxy.ProxyError('未检测到可用的本机代理，请检查监听端口和服务状态')
        provider = match['id']
        selected = {'mode': match['mode'], 'host': '127.0.0.1', 'port': match['port']}
    effective = netproxy._resolve(config=selected)
    if effective['error']:
        raise netproxy.ProxyError(effective['error'])
    if choice not in ('inherit', 'direct'):
        if effective['mode'] not in ('http', 'socks5') or not effective['url']:
            raise netproxy.ProxyError('该项要求使用代理，请先配置可用的代理')
        selected = dict(selected, require_proxy=True)
    return selected, {'mode': effective['mode'], 'provider': provider}


def status():
    state = netproxy.status()
    config = netproxy.configured() or {}
    providers = openwrt_proxy_detect.discover()
    try:
        routes = _routes(config.get('routes', {}))
    except netproxy.ProxyError as exc:
        # A broken on-disk policy must not cause silent direct requests.
        state['error'] = str(exc)
        routes = _routes({})
    effective = {}
    for purpose in PURPOSES:
        try:
            _, route = _resolve(purpose, config, providers)
        except netproxy.ProxyError:
            route = {'mode': 'error', 'provider': ''}
        effective[purpose] = route
    return dict(state, routes=routes, providers=providers, effective_routes=effective)


def opener(purpose, redirect):
    try:
        selected, _ = _resolve(purpose, netproxy.configured() or {})
        return netproxy.opener(redirect=redirect, config=selected)
    except netproxy.ProxyError as exc:
        raise OSError(str(exc)) from exc


@contextmanager
def fetch(purpose, request, timeout, redirect):
    try:
        with opener(purpose, redirect).open(request, timeout=timeout) as response:
            yield response
    except http.client.HTTPException:
        raise OSError('代理或目标返回了无效的 HTTP 响应') from None


def hint(purpose):
    routes = (netproxy.configured() or {}).get('routes', {})
    if isinstance(routes, dict) and routes.get(purpose, 'inherit') == 'inherit':
        return netproxy.hint()
    return '；请检查「设置 → 网络代理」中的分项代理设置'


def probe(config, purpose=None):
    if purpose is None:
        return _test(config, netproxy.TEST_URL)
    # Fixed connectivity tests only. Never send a notification or fetch a plugin.
    import updates
    import host_updates
    import plugin_updates
    targets = {'service': updates.LATEST, 'webkit': host_updates.LATEST,
               'index': plugin_updates.DEFAULT_URL, 'download': netproxy.TEST_URL,
               'notify': 'https://api.telegram.org/'}
    if purpose not in PURPOSES:
        raise netproxy.ProxyError('不支持的代理用途')
    try:
        selected, route = _resolve(purpose, config)
    except netproxy.ProxyError as exc:
        return {'ok': False, 'error': str(exc), 'elapsed_ms': 0,
                'route': {'mode': 'error', 'provider': ''}}
    result = _test(selected, targets[purpose])
    result['route'] = route
    return result


def _test(selected, target):
    try:
        result = netproxy.probe(config=selected, url=target)
    except http.client.HTTPException:
        return {'ok': False, 'error': '代理或目标返回了无效的 HTTP 响应', 'elapsed_ms': 0}
    if not result['ok']:
        # Remote HTTP reason phrases may contain arbitrary text.
        error = result.get('error', '')
        if '407' in error:
            result['error'] = '代理认证失败（HTTP 407），请检查用户名和密码'
        elif not error.startswith('目标返回 HTTP '):
            result['error'] = '连接测试失败，请检查代理或目标站点'
    return result
