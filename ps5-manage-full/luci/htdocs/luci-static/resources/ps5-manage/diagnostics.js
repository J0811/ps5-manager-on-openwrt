(function () {
	'use strict';
	var button = document.getElementById('diag-refresh');
	var download = document.getElementById('diag-export');
	var report;
	var status = document.getElementById('diag-status');
	var details = document.getElementById('diag-details');
	var table = document.getElementById('diag-table');
	var runtime = document.getElementById('diag-runtime');
	var dependencyButton = document.getElementById('diag-dependencies');
	var dependencyStatus = document.getElementById('diag-dependency-status');
	var dependencyTable = document.getElementById('diag-dependency-table');
	var dependencyReport;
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

	function row(title, value, destination) {
		var tr = (destination || table).insertRow();
		tr.insertCell().textContent = title;
		tr.insertCell().textContent = value || '未知';
	}

	var installed = { present: '存在', absent: '未检测到' };
	var toggle = { enabled: '已启用', disabled: '未启用' };
	var port = { own: '本服务监听', conflict: '被其他进程占用', free: '未发现占用冲突' };
	var bind = { lan: 'LAN 地址', wildcard: '通配地址', loopback: '仅回环', other: '其他地址', none: '无监听' };
	var hits = { matched: '已命中', idle: '尚未命中', disabled: '未启用' };
	// The same field-specific allowlist drives display and the exported JSON.
	var fields = {
		mode: { management: '仅管理', observe: '只读检查', gateway: '网关控制' },
		target: { configured: '已填写', missing: '未填写', invalid: '地址无效' },
		policy: { absent: '未发现策略表', inactive: '未挂接规则', loaded: '已加载，尚无命中',
			matched: '已记录匹配流量', mismatch: '与当前配置不符' },
		openclash: { running: '运行中', stopped: '未运行', absent: '未检测到', other_clash: '检测到其他 Clash 进程' },
		fake_ip: toggle, dns_hijack: toggle, transparent_proxy: toggle, dns53: { listening: '有监听', free: '未监听' },
		fw3: installed, fw4: installed, nftables: installed, iptables: installed, ipv6: toggle,
		ipv6_forwarding: toggle, ipv6_default_route: { enabled: '存在', disabled: '未发现' }, ipv6_ra: toggle,
		gateway_dns: toggle, gateway_manual: toggle, gateway_filter: toggle,
		dns_hits: hits, manual_hits: hits, forward_hits: hits,
		port_dns_tcp: port, port_dns_udp: port, port_dns_tcp_bind: bind, port_dns_udp_bind: bind,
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
		function evidence(prefix) {
			var packets = source[prefix + '_packets'], key = prefix + '_hits';
			var counted = n[key] === 'matched' || n[key] === 'idle';
			return label(key) + (counted && Number.isSafeInteger(packets) && packets >= 0 ? ' · ' + packets + ' 个包' : '');
		}
		var needsDNS = n.mode === 'gateway' && n.gateway_dns !== 'disabled';
		var dnsPorts = [n.port_dns, n.port_dns_tcp, n.port_dns_udp];
		row('网络模式', label('mode'));
		row('策略目标', label('target'));
		row('已配置的网关开关', '策略 DNS ' + label('gateway_dns') + ' / 手册 ' + label('gateway_manual') +
			' / IPv4 限制 ' + label('gateway_filter') + '（仅网关控制模式生效）');
		row('本机 PS5 规则', label('policy'));
		row('DNS 重定向', evidence('dns'));
		row('手册重定向', evidence('manual'));
		row('IPv4 转发规则', evidence('forward'));
		row('OpenClash', label('openclash'));
		row('OpenClash 配置', 'Fake-IP ' + label('fake_ip') + ' / DNS 接管 ' + label('dns_hijack'));
		row('透明代理配置线索', label('transparent_proxy') + '，实际分流路径需另行确认');
		row('本机 DNS 端口 53', label('dns53'));
		row('防火墙程序', 'fw3 ' + label('fw3') + ' / fw4 ' + label('fw4'));
		row('规则工具', 'nftables ' + label('nftables') + ' / iptables ' + label('iptables'));
		row('本机 IPv6 内核支持', label('ipv6'));
		row('本机 IPv6 转发', label('ipv6_forwarding'));
		row('本机 IPv6 默认路由', label('ipv6_default_route'));
		row('本机 LAN 路由器通告（RA）配置', label('ipv6_ra'));
		row('IPv6 覆盖范围', '本插件不限制 IPv6。无法仅凭本机状态推断 PS5 能否出网，其他路径未验证。');
		row('策略 DNS · TCP', label('port_dns_tcp') + ' · ' + label('port_dns_tcp_bind'));
		row('策略 DNS · UDP', label('port_dns_udp') + ' · ' + label('port_dns_udp_bind'));
		Object.keys(ports).forEach(function (key) {
			if (key === 'port_dns' && !needsDNS && n.mode !== 'unknown') {
				row(ports[key], (n.mode === 'gateway' ? '策略 DNS 已关闭' : '当前模式无需监听') +
					(dnsPorts.includes('conflict') ? (n.mode === 'gateway' ? '，启用前请检查端口占用。' : '，切换到网关控制前请检查端口占用。') : ''));
				return;
			}
			row(ports[key], label(key));
			if (key === 'port_dns' ? dnsPorts.includes('conflict') : n[key] === 'conflict')
				warnings.push(ports[key] + '可能冲突，请核对「网络与端口」及其他服务的监听设置。');
		});
		if (n.policy === 'mismatch') warnings.push('本机 PS5 规则与配置不符，请核对网络模式、策略目标和主服务状态。');
		if (n.mode === 'gateway') {
			if (n.target === 'missing' || n.target === 'invalid') warnings.push('请在「网络与端口」填写有效的策略目标地址。');
			if (needsDNS && dnsPorts.includes('free')) warnings.push('策略 DNS 需要同时监听 TCP 和 UDP，请检查主服务，避免重定向后无法解析域名。');
			if (!needsDNS && n.gateway_filter === 'enabled') warnings.push('策略 DNS 已关闭，IPv4 限制只能使用静态白名单。');
			if (n.nftables === 'absent') warnings.push('未检测到 nftables，无法应用网关访问策略。');
			if (n.policy === 'absent' || n.policy === 'inactive') warnings.push('尚未检测到本机 PS5 网关规则，请检查主服务和防火墙。');
			if (n.openclash === 'running' || n.openclash === 'other_clash')
				warnings.push('若 Clash 已接管 PS5 的流量，请避免重复分流，必要时选用仅管理模式。');
			if (needsDNS && (n.dns_hijack === 'enabled' || n.fake_ip === 'enabled'))
				warnings.push('请核对 PS5 的 DNS 路径，避免重复接管或将 Fake-IP 用作真实目标地址。');
			if (n.gateway_filter !== 'disabled') warnings.push('当前网关策略仅覆盖 IPv4，请单独确认 PS5 的 IPv6 路径。');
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
		var snapshot = Object.assign({}, report, { dependencies: dependencyReport });
		var url = URL.createObjectURL(new Blob([JSON.stringify(snapshot, null, 2)], { type: 'application/json' }));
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
		if (runtime || problem || warningCount) details.open = true;
		status.classList.toggle('ps5-error', !!problem);
		status.textContent = problem || (d && version ? 'LuCI 已连接本地后端。' : '正在检测…');
		if (warningCount) status.textContent += ' 有 ' + warningCount + ' 条网络提示。';
	}

	async function localCheck(signal, dependencies) {
		if (!window.PS5_DIAGNOSTICS_URL) throw { code: 'E108' };
		var url = window.PS5_DIAGNOSTICS_URL + (dependencies ? '?scope=dependencies' : '');
		var res = await fetch(url, { credentials: 'same-origin', cache: 'no-store', signal: signal });
		if (res.redirected || res.status === 401 || res.status === 403) throw { code: 'E107' };
		var data;
		try { data = await res.json(); } catch (_) { throw { code: 'E106' }; }
		if (!res.ok) throw data;
		if (dependencies) {
			if (!data || typeof data.code !== 'string') throw { code: 'E106' };
			return data;
		}
		if (!data || !data.capabilities || !data.services || !data.backend) throw { code: 'E106' };
		return data;
	}

	async function checkDependencies() {
		dependencyButton.disabled = true;
		dependencyTable.textContent = '';
		dependencyTable.hidden = true;
		dependencyStatus.textContent = '正在检查本地依赖…';
		dependencyReport = undefined;
		try {
			var result = await check(function (signal) { return localCheck(signal, true); });
			if (!result.data) { dependencyStatus.textContent = result.error; return; }
			var data = result.data;
			var modules = { ok: '加载正常', missing: '未检测到', broken: '加载失败' };
			var packages = { installed: '已安装', missing: '未安装' };
			var index = { listed: '已收录', unlisted: '未收录' };
			var advice = {
				ok: '依赖检查通过。',
				D201: '未找到 Python 3，请检查固件软件源并安装 python3。',
				D202: 'Python 3 无法运行，请检查解释器和运行库。',
				D203: '未安装 python3-cryptography，请用配套安装助手检查依赖。',
				D204: '加密组件无法加载，请核对 Python、OpenSSL 和软件包架构。',
				D205: '本地索引未收录 python3-cryptography。已安装且可用的组件无需重装。'
			};
			function known(value, labels) {
				return typeof value === 'string' && Object.prototype.hasOwnProperty.call(labels, value) ? value : 'unknown';
			}
			// Keep storage figures and all raw diagnostic fields out of the report.
			var d = dependencyReport = { python: known(data.python, modules), package: known(data.package, packages),
				cryptography: known(data.cryptography, modules), index: known(data.index, index), code: known(data.code, advice) };
			var note = advice[d.code] || '部分信息不可用，请检查本地软件包列表。';
			dependencyStatus.textContent = (d.code[0] === 'D' ? d.code + ' · ' : '') + note +
				' 仅读取本地缓存，未联网刷新软件源。';
			row('软件包架构', data.architecture === 'unknown' ? '' : data.architecture, dependencyTable);
			row('系统分区可用空间', Number.isSafeInteger(data.free_kib) && data.free_kib >= 0 ?
				(data.free_kib / 1024).toFixed(1) + ' MiB' : '', dependencyTable);
			row('Python 3', modules[d.python], dependencyTable);
			row('python3-cryptography', packages[d.package], dependencyTable);
			row('加密组件导入', modules[d.cryptography], dependencyTable);
			row('本地索引 openwrt_packages', index[d.index], dependencyTable);
			dependencyTable.hidden = false;
		} finally {
			dependencyButton.disabled = false;
		}
	}

	async function apiCheck(signal) {
		if (!window.PS5API || typeof window.PS5API.get !== 'function') throw { scriptMissing: true };
		var data = await window.PS5API.get('/api/version', signal);
		if (!data || typeof data.version !== 'string' || !data.version) throw { code: 'E106' };
		return data.version;
	}

	async function runtimeCheck(signal) {
		if (!window.PS5API || !window.PS5UI) throw { scriptMissing: true };
		var data = await window.PS5API.get('/api/state', signal);
		if (!data || !data.service || !data.status) throw { code: 'E106' };
		var net = window.PS5UI.gatewayStatus(data);
		return [net.mode, '网关状态 ' + net.gateway, '策略 DNS ' + net.dns, '手册重定向 ' + net.manual,
			'IPv4 限制 ' + net.filter, net.error].filter(Boolean).join(' · ');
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
			var checks = [
				check(localCheck).then(function (result) { local = result; render(local, api); }),
				check(apiCheck).then(function (result) { api = result; render(local, api); })
			];
			if (runtime) {
				runtime.textContent = '正在读取主服务状态…';
				checks.push(check(runtimeCheck).then(function (result) {
					runtime.textContent = result.data || '无法读取网关运行状态，' + result.error + '。可继续查看本地检查结果。';
				}));
			}
			await Promise.all(checks);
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
	if (dependencyButton && dependencyStatus && dependencyTable) {
		dependencyButton.addEventListener('click', checkDependencies);
		dependencyButton.disabled = false;
	}
	refresh();
})();
