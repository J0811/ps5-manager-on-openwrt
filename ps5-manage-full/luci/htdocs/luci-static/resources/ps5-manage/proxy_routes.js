/* Shared by the LuCI and standalone settings forms. */
window.PS5ProxyRoutes = function (root, form) {
	'use strict';

	var purposes = {
		service: '服务版本检查', webkit: 'WebKit 版本检查', index: '插件索引',
		download: '插件下载', notify: '通知'
	};
	var providers = {
		openclash: 'OpenClash', passwall: 'PassWall', passwall2: 'PassWall2',
		mihomo: 'Nikki (Mihomo)', singbox: 'HomeProxy (sing-box)'
	};
	var choices = Object.assign({
		inherit: '沿用全局设置', direct: '应用直连', configured: '强制使用全局代理', auto: '自动选择本机代理'
	}, providers);
	var rows = {}, controls = [], locked = true, saved = null;

	function add(parent, tag, text, css) {
		var el = document.createElement(tag);
		if (text) el.textContent = text;
		if (css) el.className = css;
		parent.appendChild(el);
		return el;
	}

	function button(parent, text, action) {
		var el = add(parent, 'button', text, form.buttonClass);
		el.type = 'button';
		el.addEventListener('click', action);
		controls.push(el);
		return el;
	}

	function describe(route) {
		if (!route || route.mode === 'error') return '代理不可用，请求已阻止';
		if (route.mode === 'direct') return '应用直连';
		var name = providers[route.provider];
		return (name ? name + ' · ' : '') + String(route.mode).toUpperCase();
	}

	function show(row, text, error) {
		row.status.textContent = text;
		row.status.classList.toggle('ps5-error', !!error);
	}

	function changed(key) {
		show(rows[key], '尚未保存');
		form.changed();
	}

	async function test(key) {
		if (locked || !saved) return;
		var row = rows[key];
		form.lock(true);
		show(row, '测试中…');
		try {
			var result = await form.test(key);
			if (!result.ok) throw new Error(result.error || '代理测试失败');
			show(row, '测试通过' + ' · ' + describe(result.route) + ' · ' + (Number(result.elapsed_ms) || 0) + ' ms');
		} catch (err) {
			show(row, err.error || err.detail || err.message || '代理测试失败', true);
		} finally {
			form.lock(false);
		}
	}

	add(root, 'strong', '分项代理');
	add(root, 'p', '应用直连仍可能受透明代理影响。强制、自动或指定的代理不可用时，会阻止该项请求。', 'field-help');
	add(root, 'p', '测试使用当前表单，不会保存。前两项访问实际版本接口，插件索引访问实际索引。下载和通知仅测试 GitHub 和 Telegram 连通性，不下载插件或发送通知。', 'field-help');
	add(root, 'p', '仅启用代理的通知渠道使用此设置。', 'field-help');
	var detected = add(root, 'p', '', 'field-help');
	button(root, '检查直连，下载自动', function () {
		if (locked) return;
		['service', 'webkit', 'index', 'download'].forEach(function (key) {
			rows[key].select.value = key === 'download' ? 'auto' : 'direct';
			changed(key);
		});
	});

	Object.keys(purposes).forEach(function (key) {
		var group = add(root, 'div', '', 'ps5-route');
		var label = add(group, 'label', purposes[key]);
		var select = add(group, 'select');
		select.id = label.htmlFor = 'proxy-route-' + key;
		controls.push(select);
		select.addEventListener('change', function () { changed(key); });
		var check = button(group, '测试', function () { return test(key); });
		check.setAttribute('aria-label', purposes[key] + ' · ' + '测试');
		var status = add(group, 'span', '', 'field-help');
		status.setAttribute('role', 'status');
		rows[key] = { select: select, status: status };
	});

	function populate(data) {
		saved = data && data.routes ? data : null;
		root.hidden = !saved;
		if (!saved) return;
		var available = (data.providers || []).map(function (provider) {
			return provider.label + ' · ' + describe({ mode: provider.mode }) + ':' + provider.port;
		});
		detected.textContent = available.length ? '已检测到本机代理' + ' · ' + available.join(' / ') : '未检测到可用的本机代理';
		Object.keys(rows).forEach(function (key) {
			var row = rows[key], value = data.routes[key] || 'inherit';
			row.select.textContent = '';
			Object.keys(choices).forEach(function (id) {
				add(row.select, 'option', choices[id]).value = id;
			});
			// Preserve unknown values when a newer backend adds another provider.
			if (!Object.prototype.hasOwnProperty.call(choices, value)) add(row.select, 'option', value).value = value;
			row.select.value = value;
			var route = data.effective_routes && data.effective_routes[key];
			show(row, route ? describe(route) : '', route && route.mode === 'error');
		});
	}

	return {
		populate: populate,
		lock: function (value) {
			locked = value;
			controls.forEach(function (el) { el.disabled = locked; });
		},
		globalChanged: function () {
			if (!saved) return;
			Object.keys(rows).forEach(function (key) {
				if (['inherit', 'configured'].indexOf(rows[key].select.value) >= 0) show(rows[key], '尚未保存');
			});
		},
		values: function () {
			if (!saved) return {};
			var routes = Object.assign({}, saved.routes);
			Object.keys(rows).forEach(function (key) { routes[key] = rows[key].select.value; });
			return { routes: routes };
		},
		summary: function (data) {
			var routes = (data && data.effective_routes) || (saved && saved.effective_routes);
			if (!routes) return '';
			return ['service', 'webkit'].map(function (key) {
				return purposes[key] + ' · ' + describe(routes[key]);
			}).join(' / ');
		}
	};
};
