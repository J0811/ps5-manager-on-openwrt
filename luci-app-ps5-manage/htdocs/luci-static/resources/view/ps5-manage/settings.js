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
			api('/api/state').catch(function() { return {}; }),
			api('/api/selfcheck').catch(function() { return {}; })
		]);
	},

	render: function(data) {
		var state = data[1] || {};
		var check = data[2] || {};
		var status = state.status || {};

		function value(key, fallback) {
			return uci.get('ps5-manage', 'main', key) || fallback;
		}

		function row(name, val) {
			return E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td' }, name),
				E('td', { 'class': 'td' }, val)
			]);
		}

		function runCheck() {
			api('/api/selfcheck', {}).then(function() {
				window.location.reload();
			}).catch(function(err) { window.alert(err); });
		}

		var checkText = check && check.last ? JSON.stringify(check.last, null, 2) : _('还没有自检结果，点“运行自检”。');

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('设置与自检')),
			E('div', { 'class': 'cbi-map-descr' }, _('Phase 1 只读展示；修改配置请编辑 /etc/config/ps5-manage 和 /etc/ps5-manage/config.toml，再重启服务。')),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('当前配置')),
				E('table', { 'class': 'table' }, [
					row(_('本机地址'), value('host_ip', '192.168.0.11')),
					row(_('PS5 地址'), value('ps5_ip', '192.168.0.5')),
					row(_('管理端口'), value('admin_port', '8443')),
					row(_('DNS 端口'), value('dns_port', '5353')),
					row(_('仓库端口'), value('repo_port', '8080')),
					row(_('手册端口'), value('manual_port', '9443')),
					row(_('网关状态'), status.gateway || '—'),
					row(_('DNS 状态'), status.dns || '—'),
					row(_('动态地址'), status.dynamic_addresses != null ? status.dynamic_addresses + ' 个' : '—'),
					row(_('上次应用'), status.last_applied || '—')
				])
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('自检')),
				E('p', {}, [
					E('button', { 'class': 'cbi-button cbi-button-apply', 'click': runCheck }, _('运行自检')),
					' ',
					E('button', { 'class': 'cbi-button', 'click': function() { window.location.reload(); } }, _('刷新'))
				]),
				E('pre', { 'style': 'max-height:420px;overflow:auto;white-space:pre-wrap' }, checkText)
			]),

			E('p', { 'class': 'secondary-note' }, _('命令行自检：ps5-manage-doctor；配置路径：/etc/config/ps5-manage、/etc/ps5-manage/config.toml。'))
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
