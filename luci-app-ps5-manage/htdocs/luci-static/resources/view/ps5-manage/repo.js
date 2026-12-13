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

function bytes(n) {
	n = Number(n) || 0;
	if (n < 1024) return n + ' B';
	if (n < 1048576) return (n / 1024).toFixed(1) + ' KiB';
	return (n / 1048576).toFixed(2) + ' MiB';
}

return view.extend({
	load: function() {
		return api('/api/repo').catch(function(err) { return { error: String(err) }; });
	},

	render: function(data) {
		var items = (data && (data.items || data.payloads)) || [];

		function remove(item) {
			if (!window.confirm(_('删除') + ' ' + (item.filename || item.name) + ' ?')) return;
			api('/api/repo/delete', { filename: item.filename }).then(function() {
				window.location.reload();
			}).catch(function(err) { window.alert(err); });
		}

		function upstream() {
			api('/api/repo/upstream/check', {}).then(function(result) {
				window.alert(JSON.stringify(result, null, 2));
			}).catch(function(err) { window.alert(err); });
		}

		function row(item) {
			return E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td' }, item.name || '—'),
				E('td', { 'class': 'td' }, item.filename || '—'),
				E('td', { 'class': 'td' }, item.version || '—'),
				E('td', { 'class': 'td' }, bytes(item.size)),
				E('td', { 'class': 'td' }, [
					E('button', { 'class': 'cbi-button cbi-button-remove', 'click': function() { remove(item); } }, _('删除'))
				])
			]);
		}

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('插件仓库')),
			E('div', { 'class': 'cbi-map-descr' }, _('Payload Manager 只读仓库，PS5 源地址：http://<本机>:8080/payloads/')),

			E('div', { 'style': 'margin:12px 0' }, [
				E('button', { 'class': 'cbi-button cbi-button-apply', 'click': upstream }, _('检查上游更新')),
				' ',
				E('button', { 'class': 'cbi-button', 'click': function() { window.location.reload(); } }, _('刷新'))
			]),

			data && data.error ? E('p', { 'class': 'alert-message warning' }, data.error) : '',

			E('table', { 'class': 'table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', { 'class': 'th' }, _('名称')),
					E('th', { 'class': 'th' }, _('文件')),
					E('th', { 'class': 'th' }, _('版本')),
					E('th', { 'class': 'th' }, _('大小')),
					E('th', { 'class': 'th' }, _('操作'))
				])
			].concat(items.length ? items.map(row) : [
				E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td', 'colspan': 5 }, _('仓库为空。上传/上游更新会在 Phase 1.1 加入。'))
				])
			])),

			E('p', { 'class': 'secondary-note' }, _('Phase 1 提供列表、删除和上游检查；上传、版本回退会在下一步补齐。'))
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
