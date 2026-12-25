(function () {
	'use strict';
	var button = document.getElementById('diag-refresh');
	var download = document.getElementById('diag-export');
	var report;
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

	var installed = { present: '存在', absent: '未检测到' };
	var toggle = { enabled: '已启用', disabled: '未启用' };
	var port = { own: '本服务监听', conflict: '被其他进程占用', free: '未监听' };
	// The same field-specific allowlist drives display and the exported JSON.
	var fields = {
		mode: { management: '仅管理', observe: '只读检查', gateway: '网关控制' },
		target: { configured: '已填写', missing: '未填写', invalid: '地址无效' },
		policy: { absent: '未发现策略表', inactive: '未挂接规则', loaded: '已加载，尚无命中',
			matched: '已记录匹配流量', mismatch: '与当前配置不符' },
		openclash: { running: '运行中', stopped: '未运行', absent: '未检测到', other_clash: '检测到其他 Clash 进程' },
		fake_ip: toggle, dns_hijack: toggle, dns53: { listening: '有监听', free: '未监听' },
		fw3: installed, fw4: installed, nftables: installed, iptables: installed, ipv6: toggle,
		port_dns: port, port_admin: port, port_manual: port, port_repo: port
	};
	var ports = { port_dns: '策略 DNS 端口', port_admin: '管理接口端口', port_manual: '用户手册端口', port_repo: '插件仓库端口' };

	function networkData(source) {
		var result = {};
		Object.keys(fields).forEach(function (key) {
			var value = source && source[key];
			result[key] = typeof value === 'string' && Object.prototype.hasOwnProperty.call(fields[key], value)
				? value : 'unknown';
		});
		return result;
	}

	function networkRows(source) {
		var n = networkData(source), warnings = [];
		function label(key) { return fields[key][n[key]] || '未知'; }
		row('网络模式', label('mode'));
		row('策略目标', label('target'));
		row('本机 PS5 规则', label('policy'));
		row('OpenClash', label('openclash'));
		row('OpenClash 配置', 'Fake-IP ' + label('fake_ip') + ' / DNS 接管 ' + label('dns_hijack'));
		row('本机 DNS 端口 53', label('dns53'));
		row('防火墙程序', 'fw3 ' + label('fw3') + ' / fw4 ' + label('fw4'));
		row('规则工具', 'nftables ' + label('nftables') + ' / iptables ' + label('iptables'));
		row('本机 IPv6 内核支持', label('ipv6'));
		Object.keys(ports).forEach(function (key) {
			if (key === 'port_dns' && (n.mode === 'observe' || n.mode === 'management')) {
				row(ports[key], '当前模式无需监听' + (n[key] === 'conflict' ? '，切换到网关控制前请检查端口占用。' : ''));
				return;
			}
			row(ports[key], label(key));
			if (n[key] === 'conflict') warnings.push(ports[key] + '可能冲突，请核对「网络与端口」及其他服务的监听设置。');
		});
		if (n.policy === 'mismatch') warnings.push('本机 PS5 规则与配置不符，请核对网络模式、策略目标和主服务状态。');
		if (n.mode === 'gateway') {
			if (n.target === 'missing' || n.target === 'invalid') warnings.push('请在「网络与端口」填写有效的策略目标地址。');
			if (n.port_dns === 'free') warnings.push('策略 DNS 端口未监听，请检查主服务，避免重定向后无法解析域名。');
			if (n.nftables === 'absent') warnings.push('未检测到 nftables，无法应用网关访问策略。');
			if (n.policy === 'absent' || n.policy === 'inactive') warnings.push('尚未检测到本机 PS5 网关规则，请检查主服务和防火墙。');
			if (n.openclash === 'running' || n.openclash === 'other_clash')
				warnings.push('若 Clash 已接管 PS5 的流量，请避免重复分流，必要时选用仅管理模式。');
			if (n.dns_hijack === 'enabled' || n.fake_ip === 'enabled')
				warnings.push('请核对 PS5 的 DNS 路径，避免重复接管或将 Fake-IP 用作真实目标地址。');
			if (n.ipv6 === 'enabled') warnings.push('当前网关策略仅覆盖 IPv4，请单独确认 PS5 的 IPv6 路径。');
		}
		warnings.forEach(function (warning) { row('网络提示', warning); });
		return warnings.length;
	}

	// Never serialize API responses, rendered UI, firmware descriptions or errors.
	function buildReport(d, api) {
		function version(s) {
			return typeof s === 'string' && /^v?\d{1,3}\.\d{1,3}(?:\.\d{1,3})?(?:-r\d{1,4})?$/.test(s) ? s : 'unknown';
		}
		function oneOf(s, values) { return values.indexOf(s) >= 0 ? s : 'unknown'; }
		function code(s) { return typeof s === 'string' && /^E10[1-8]$/.test(s) ? s : 'unknown'; }
		function service(s) { return oneOf(s, ['running', 'stopped']); }
		var c = d.capabilities;
		return {
			package: version(download.getAttribute('data-package')),
			release: version(d.release),
			architecture: oneOf(d.architecture, ['x86_64', 'aarch64_generic', 'aarch64_cortex-a53', 'aarch64_cortex-a72']),
			upstream: version(d.upstream),
			runtime: oneOf(c.runtime, ['Lua', 'ucode + Lua']),
			lua: oneOf(c.lua_version, ['Lua 5.1', 'Lua 5.2', 'Lua 5.3', 'Lua 5.4']),
			copcall: c.copcall === true, nixio: c.nixio === true, json: c.json === true,
			python: oneOf(d.python, ['present', 'missing']),
			services: { server: service(d.services.server), host: service(d.services.host), repo: service(d.services.repo) },
			socket: oneOf(d.socket, ['present', 'missing']),
			backend: d.backend.ok === true ? 'ok' : code(d.backend.code),
			bridge: api.data ? 'ok' : code(api.code),
			version: version(api.data),
			network: networkData(d.network)
		};
	}

	function saveReport() {
		if (!report) return;
		var link = document.createElement('a');
		var url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
		try {
			link.href = url;
			link.download = 'ps5-manage-diagnostics.json';
			document.body.appendChild(link);
			link.click();
		} finally {
			link.remove();
			setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
		}
	}

	function render(local, api) {
		var d = local && local.data, version = api && api.data;
		var state = { running: '运行中', stopped: '未运行', unknown: '未知' };
		var path = { present: '存在', missing: '不存在' };
		var problem = '', warningCount = 0;
		function feature(available) { return available ? '支持' : '未检测到'; }
		table.textContent = '';
		if (d) {
			var c = d.capabilities, s = d.services, parts = d.components;
			row('固件', d.firmware);
			if (d.release) row('系统版本', d.release);
			row('架构', d.architecture);
			if (d.network) {
				warningCount = networkRows(d.network);
				if (d.network.mode === 'observe') details.open = true;
			} else if (parts) {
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
		if (problem || warningCount) details.open = true;
		status.classList.toggle('ps5-error', !!problem);
		status.textContent = problem || (d && version ? 'LuCI 已连接本地后端。' : '正在检测…');
		if (warningCount) status.textContent += ' 有 ' + warningCount + ' 条网络提示。';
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
			return { code: e && e.scriptMissing ? 'E108' : e && e.code,
				error: e && e.scriptMissing ? 'E108 · 前端 API 脚本未加载，请强制刷新页面' : message(e && e.code) };
		} finally {
			clearTimeout(timer);
		}
	}

	async function refresh() {
		button.disabled = true;
		report = null;
		if (download) download.disabled = true;
		var local, api;
		render();
		try {
			await Promise.all([
				check(localCheck).then(function (result) { local = result; render(local, api); }),
				check(apiCheck).then(function (result) { api = result; render(local, api); })
			]);
			if (download && local.data) {
				report = buildReport(local.data, api);
				download.disabled = false;
			}
		} finally {
			button.disabled = false;
		}
	}

	button.addEventListener('click', refresh);
	if (download) download.addEventListener('click', saveReport);
	refresh();
})();
