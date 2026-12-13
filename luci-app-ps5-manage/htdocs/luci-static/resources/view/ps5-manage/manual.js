'use strict';
'require view';
'require uci';

function api(path, body) {
	var opts = { method: body === undefined ? 'GET' : 'POST', headers: {} };
	if (body !== undefined) {
		opts.headers['Content-Type'] = 'application/json';
		opts.body = JSON.stringify(body);
	}
	return fetch('/cgi-bin/ps5-manage-api?path=' + encodeURIComponent(path), opts)
		.then(function(res) { return res.json(); });
}

return view.extend({
	load: function() {
		return Promise.all([
			uci.load('ps5-manage'),
			api('/api/state').catch(function() { return {}; })
		]);
	},

	render: function(data) {
		var host = uci.get('ps5-manage', 'main', 'host_ip') || '192.168.0.11';
		var manual = uci.get('ps5-manage', 'main', 'manual_port') || '9443';
		var ps5 = uci.get('ps5-manage', 'main', 'ps5_ip') || '192.168.0.5';
		var status = (data[1] && data[1].status) || {};
		var url = 'https://' + host + ':' + manual + '/';

		function row(name, value) {
			return E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td' }, name),
				E('td', { 'class': 'td' }, value)
			]);
		}

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('用户手册')),
			E('div', { 'class': 'cbi-map-descr' }, _('把 PS5 的“用户手册”劫持到本地 WebKit autoloader 页面。')),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('入口')),
				E('p', {}, [
					E('a', { 'class': 'cbi-button cbi-button-apply', 'href': url, 'target': '_blank' }, url)
				]),
				E('p', { 'class': 'secondary-note' }, _('你的电脑直接用 ' + manual + ' 端口预览；PS5 访问 manuals.playstation.net 时由 443 端口代理到 ' + manual + '。'))
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('状态')),
				E('table', { 'class': 'table' }, [
					row(_('手册宿主'), status.host === 'running' ? _('运行中') : _('未运行')),
					row(_('主机地址'), host),
					row(_('PS5'), ps5),
					row(_('监听端口'), manual + '（PS5 侧仍是 443）'),
					row(_('证书'), '/etc/ps5-manage/tls/manuals.crt')
				])
			]),

			E('p', { 'class': 'secondary-note' }, _('PS5 端：网关和 DNS 都指向 ' + host + '，打开“用户手册”即可进入。证书是自签的，PS5 可能提示证书。'))
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
