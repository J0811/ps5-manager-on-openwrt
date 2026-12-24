(function () {
	'use strict';
	var button = document.getElementById('diag-refresh');
	var status = document.getElementById('diag-status');
	var details = document.getElementById('diag-details');
	var table = document.getElementById('diag-table');
	var hints = {
		E101: '主服务未运行，请检查启动项和系统日志',
		E102: '本地套接字不存在，请检查后端是否已启动',
		E103: '本地套接字连接失败，请检查服务状态和权限',
		E104: '请求超时，请稍后重试',
		E105: '响应转发异常，请检查 LuCI 和服务日志',
		E106: '返回的数据格式异常，请检查前后端版本',
		E107: '登录失效或权限不足，请重新登录 LuCI',
		E108: '缺少运行组件，请检查软件包依赖'
	};

	function message(code) {
		return /^E10[1-8]$/.test(code) ? code + ' · ' + hints[code] : '请求失败，请检查 LuCI 服务和网络';
	}

	function row(title, value) {
		var tr = table.insertRow();
		tr.insertCell().textContent = title;
		tr.insertCell().textContent = value || '未知';
	}

	function render(local, api) {
		var d = local && local.data, version = api && api.data;
		var state = { running: '运行中', stopped: '未运行', unknown: '未知' };
		var path = { present: '存在', missing: '不存在' };
		var problem = '';
		function feature(available) { return available ? '支持' : '未检测到'; }
		table.textContent = '';
		if (d) {
			var c = d.capabilities, s = d.services, parts = d.components;
			row('固件', d.firmware);
			if (d.release) row('系统版本', d.release);
			row('架构', d.architecture);
			if (parts) {
				row('防火墙程序', 'fw3 ' + (path[parts.fw3] || '未知') + ' / fw4 ' + (path[parts.fw4] || '未知'));
				row('OpenClash 启动脚本', path[parts.openclash]);
				if (parts.fw3 === 'present' && parts.fw4 === 'missing') {
					row('防火墙提示', '仅检测到 fw3。访问策略依赖 nftables，启用前请确认防火墙兼容性。');
				}
				if (parts.openclash === 'present') {
					row('分流提示', '若 OpenClash 已接管 PS5 的 DNS 或透明代理，请避免重复设置访问策略。');
				}
			}
			row('Python 3 程序', path[d.python]);
			row('LuCI 运行环境', c.runtime + ' · ' + c.lua_version);
			row('接口支持', 'copcall ' + feature(c.copcall) + ' / nixio ' + feature(c.nixio) + ' / JSON ' + feature(c.json));
			row('上游版本', d.upstream);
			row('服务（procd）', '主服务 ' + state[s.server] + ' / 手册 ' + state[s.host] + ' / 仓库 ' + state[s.repo]);
			row('Unix 套接字', path[d.socket]);
			row('本地后端', d.backend.ok ? 'HTTP ' + d.backend.status : message(d.backend.code));
			if (!d.backend.ok) problem = '本地后端检测失败，' + message(d.backend.code);
			else if (s.server === 'stopped' || s.host === 'stopped' || s.repo === 'stopped') problem = '部分服务未运行，请查看下方详情。';
		} else {
			if (local) problem = '本地诊断接口失败，' + local.error;
			row('本地诊断接口', local ? local.error : '检测中…');
		}
		row('LuCI API 桥', version ? '已连接，后端版本 ' + version : (api ? api.error : '检测中…'));
		if (api && api.error && !problem) {
			problem = (d ? '本地后端可用，' : '') + 'LuCI API 桥检测失败，' + api.error;
		}
		if (problem) details.open = true;
		status.classList.toggle('ps5-error', !!problem);
		status.textContent = problem || (d && version ? 'LuCI 已连接本地后端。' : '正在检测…');
	}

	async function localCheck(signal) {
		if (!window.PS5_DIAGNOSTICS_URL) throw { code: 'E108' };
		var res = await fetch(window.PS5_DIAGNOSTICS_URL, { credentials: 'same-origin', cache: 'no-store', signal: signal });
		if (res.redirected || res.status === 401 || res.status === 403) throw { code: 'E107' };
		var data;
		try { data = await res.json(); } catch (_) { throw { code: 'E106' }; }
		if (!res.ok) throw data;
		if (!data || !data.capabilities || !data.services || !data.backend) throw { code: 'E106' };
		return data;
	}

	async function apiCheck(signal) {
		if (!window.PS5API || typeof window.PS5API.get !== 'function') throw { scriptMissing: true };
		var data = await window.PS5API.get('/api/version', signal);
		if (!data || typeof data.version !== 'string' || !data.version) throw { code: 'E106' };
		return data.version;
	}

	// Always finish the other check, including when one route fails or stalls.
	async function check(probe) {
		var ctrl = window.AbortController && new AbortController(), timer;
		try {
			var timeout = new Promise(function (_, reject) {
				timer = setTimeout(function () {
					reject({ code: 'E104' });
					if (ctrl) ctrl.abort();
				}, 8000);
			});
			return { data: await Promise.race([probe(ctrl && ctrl.signal), timeout]) };
		} catch (e) {
			return { error: e && e.scriptMissing ? 'E108 · 前端 API 脚本未加载，请强制刷新页面' : message(e && e.code) };
		} finally {
			clearTimeout(timer);
		}
	}

	async function refresh() {
		button.disabled = true;
		var local, api;
		render();
		try {
			await Promise.all([
				check(localCheck).then(function (result) { local = result; render(local, api); }),
				check(apiCheck).then(function (result) { api = result; render(local, api); })
			]);
		} finally {
			button.disabled = false;
		}
	}

	button.addEventListener('click', refresh);
	refresh();
})();
