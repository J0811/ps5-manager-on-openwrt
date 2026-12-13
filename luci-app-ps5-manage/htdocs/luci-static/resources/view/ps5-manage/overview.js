'use strict';
'require view';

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
			api('/api/state').catch(function() { return {}; }),
			api('/api/version').catch(function() { return {}; })
		]);
	},

	render: function(data) {
		var state = data[0] || {};
		var version = data[1] || {};
		var status = state.status || {};
		var service = state.service || {};

		function badge(ok) {
			return E('span', { 'style': ok ? 'color:#2e7d32;font-weight:600' : 'color:#c62828;font-weight:600' },
				ok ? _('运行中') : _('未运行'));
		}

		function card(title, value) {
			return E('div', { 'class': 'cbi-section', 'style': 'width:31%;min-width:220px;display:inline-block;vertical-align:top;margin:0 1% 12px 0' }, [
				E('h3', {}, title),
				E('div', { 'style': 'font-size:1.4em;font-weight:600' }, value)
			]);
		}

		function serviceRow(name, value, ok) {
			return E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td' }, name),
				E('td', { 'class': 'td' }, badge(ok)),
				E('td', { 'class': 'td' }, value || '—')
			]);
		}

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('PS5 Manage')),
			E('div', { 'class': 'cbi-map-descr' }, _('策略 DNS、网关、用户手册、插件仓库与 PS5 文件管理。')),

			card(_('服务版本'), version.version || service.version || '—'),
			card(_('主机地址'), status.host_ip || '—'),
			card(_('运行时间'), status.uptime || '—'),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('服务状态')),
				E('table', { 'class': 'table' }, [
					E('tr', { 'class': 'tr table-titles' }, [
						E('th', { 'class': 'th' }, _('服务')),
						E('th', { 'class': 'th' }, _('状态')),
						E('th', { 'class': 'th' }, _('说明'))
					]),
					serviceRow(_('策略 DNS'), status.dns, status.dns === 'running'),
					serviceRow(_('网关策略'), status.gateway, status.gateway === 'active'),
					serviceRow(_('用户手册宿主'), status.host, status.host === 'running')
				])
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('快捷入口')),
				E('p', {}, [
					E('a', { 'class': 'cbi-button', 'href': L.url('admin/services/ps5-manage/ps5') }, _('PS5 主机')),
					' ',
					E('a', { 'class': 'cbi-button', 'href': L.url('admin/services/ps5-manage/repo') }, _('插件仓库')),
					' ',
					E('a', { 'class': 'cbi-button', 'href': L.url('admin/services/ps5-manage/manual') }, _('用户手册')),
					' ',
					E('a', { 'class': 'cbi-button', 'href': L.url('admin/services/ps5-manage/settings') }, _('设置与自检')),
					' ',
					E('a', { 'class': 'cbi-button', 'href': 'https://' + (status.host_ip || '192.168.0.11') + ':8443/', 'target': '_blank' }, _('原版高级设置'))
				])
			]),

			E('p', { 'class': 'secondary-note' }, _('PS5 的网关和 DNS 指向本机；只有 192.168.0.5 会走端口代理，不会影响其它设备。'))
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
