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

function stateText(host) {
	if (!host) return '—';
	if (host.online) return _('在线');
	var power = host.power && host.power.state;
	return power === 'standby' ? _('待机') : _('离线');
}

return view.extend({
	load: function() {
		return api('/api/ps5').catch(function(err) { return { error: String(err) }; });
	},

	render: function(data) {
		var hosts = (data && data.hosts) || [];
		var self = this;

		function scan() {
			api('/api/ps5/scan', {}).then(function() {
				window.location.reload();
			}).catch(function(err) { window.alert(err); });
		}

		function attach(host) {
			api('/api/ps5/attach', { ip: host.ip }).then(function(result) {
				if (result && result.ok === false) window.alert(result.error || '接入失败');
				window.location.reload();
			}).catch(function(err) { window.alert(err); });
		}

		function row(host) {
			return E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td' }, host.ip || '—'),
				E('td', { 'class': 'td' }, host.name || '—'),
				E('td', { 'class': 'td' }, host.firmware || '—'),
				E('td', { 'class': 'td' }, stateText(host)),
				E('td', { 'class': 'td' }, [
					E('button', {
						'class': 'cbi-button cbi-button-action',
						'click': function() { attach(host); }
					}, _('接入仓库'))
				])
			]);
		}

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('PS5 主机')),
			E('div', { 'class': 'cbi-map-descr' }, _('发现局域网中的 PS5，接入插件仓库并管理载荷。')),

			E('div', { 'style': 'margin:12px 0' }, [
				E('button', { 'class': 'cbi-button cbi-button-apply', 'click': scan }, _('扫描主机')),
				' ',
				E('button', { 'class': 'cbi-button', 'click': function() { window.location.reload(); } }, _('刷新'))
			]),

			data && data.error ? E('p', { 'class': 'alert-message warning' }, data.error) : '',

			E('table', { 'class': 'table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', { 'class': 'th' }, _('IP')),
					E('th', { 'class': 'th' }, _('名称')),
					E('th', { 'class': 'th' }, _('固件')),
					E('th', { 'class': 'th' }, _('状态')),
					E('th', { 'class': 'th' }, _('操作'))
				])
			].concat(hosts.length ? hosts.map(row) : [
				E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td', 'colspan': 5 }, _('还没有发现主机，点“扫描主机”。'))
				])
			])),

			E('p', { 'class': 'secondary-note' }, _('“接入仓库”需要 PS5 上已经运行 pldmgr 或 elfldr。安装/运行/停止载荷会在 Phase 1.1 加入。'))
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
