// Run the shipped diagnostics and API scripts against two independent, in-memory endpoints.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const button = { addEventListener(event, callback) { this[event] = callback; } };
const download = { ...button, getAttribute(name) { assert.equal(name, 'data-package'); return '0.3.6-r1'; } };
let blob, clicks = 0;
const link = {
	click() {
		assert.equal(this.href, 'blob:test');
		assert.equal(this.download, 'ps5-manage-diagnostics.json');
		++clicks;
	},
	remove() {}
};
const status = { classList: { toggle() {} } };
const table = {
	set textContent(_) { this.cells = []; },
	insertRow() {
		return { insertCell: () => {
			const cell = {};
			this.cells.push(cell);
			return cell;
		} };
	},
	shows(text) { return this.cells.some(c => String(c.textContent).includes(text)); }
};
const ids = { 'diag-refresh': button, 'diag-export': download, 'diag-status': status, 'diag-table': table, 'diag-details': {} };
const probe = ids['diag-dependencies'] = { ...button };
const dependencyTable = ids['diag-dependency-table'] = Object.create(table);
const dependencyStatus = ids['diag-dependency-status'] = {};
let dependencies, dependencyCalls = 0;
const environment = {
	firmware: 'Test firmware', release: '24.10.5', architecture: 'x86_64', socket: 'present',
	components: { fw3: 'present', fw4: 'missing', openclash: 'present' },
	capabilities: { runtime: 'Lua', lua_version: 'Lua 5.1', copcall: true, nixio: true, json: true },
	services: { server: 'running', host: 'running', repo: 'running' },
	backend: { ok: true, status: 200 }
};
const response = (status, value) => ({ status, ok: status === 200, json: async () => value });
let local = response(200, environment);
let bridge = response(502, { code: 'E105', error: 'E105' });
let runtime = response(503, { code: 'E101' });
const scripts = 'ps5-manage-full/luci/htdocs/luci-static/resources/ps5-manage/';
const next = () => new Promise(resolve => setImmediate(resolve));
const context = vm.createContext({
	document: {
		getElementById: id => ids[id], body: { appendChild(a) { assert.equal(a, link); } },
		createElement(tag) { assert.equal(tag, 'a'); return link; }
	},
	Blob,
	URL: {
		createObjectURL(data) { blob = data; return 'blob:test'; },
		revokeObjectURL(url) { assert.equal(url, 'blob:test'); }
	},
	setTimeout, clearTimeout, AbortController,
	PS5_DIAGNOSTICS_URL: '/diagnostics', PS5_API_URL: '/api',
	async fetch(url, options) {
		assert.equal(options.credentials, 'same-origin');
		if (url === '/diagnostics') return local;
		if (url === '/diagnostics?scope=dependencies') { ++dependencyCalls; return dependencies; }
		if (url === '/api?path=%2Fapi%2Fstate') return runtime;
		assert.equal(url, '/api?path=%2Fapi%2Fversion');
		return bridge;
	}
});
context.window = context;
context.PS5Locale = { lang: 'zh' };
vm.runInContext(fs.readFileSync('ps5-manage-full/i18n/runtime.js', 'utf8'), context);

async function test() {
	for (const name of ['api.js', 'ui.js', 'diagnostics.js']) {
		const path = scripts + name;
		vm.runInContext(fs.readFileSync(path, 'utf8'), context, { filename: path });
	}
	await next(); // First refresh on page load
	assert.equal(button.disabled, false);
	assert.match(status.textContent, /E105/);
	assert(table.shows(environment.firmware));
	assert(table.shows(environment.release));
	assert(table.shows('仅检测到 fw3') && table.shows('若 OpenClash 已接管'));
	assert(table.shows('HTTP 200'));
	assert.equal(dependencyCalls, 0, 'ordinary diagnostics must not load the cryptography module');
	dependencies = response(200, { code: 'D205', architecture: 'aarch64_generic', free_kib: 98304,
		python: 'ok', package: 'installed', cryptography: 'ok', index: 'unlisted' });
	await probe.click();
	assert.equal(dependencyCalls, 1);
	assert(!probe.disabled && !dependencyTable.hidden);
	assert(dependencyTable.shows('已安装') && dependencyTable.shows('96.0 MiB'));
	assert(dependencyTable.shows('aarch64_generic') && dependencyTable.shows('未收录'));
	assert.match(dependencyStatus.textContent, /D205.*无需重装.*未联网/);
	assert.match(status.textContent, /E105/, 'dependency results must not hide a bridge failure');
	download.click();
	const withDeps = JSON.parse(await blob.text());
	assert.equal(withDeps.dependencies.index, 'unlisted');
	assert(!Object.hasOwn(withDeps.dependencies, 'free_kib'));
	dependencies = response(403, {});
	await probe.click();
	assert.match(dependencyStatus.textContent, /E107/);
	assert(dependencyTable.hidden && !probe.disabled);
	download.click();
	assert(!Object.hasOwn(JSON.parse(await blob.text()), 'dependencies'));

	bridge = { status: 200, json: async () => { throw new SyntaxError(); } };
	await button.click();
	assert.match(status.textContent, /E106/);
	bridge = { redirected: true };
	await button.click();
	assert.match(status.textContent, /E107/);
	bridge = response(401, {});
	await assert.rejects(context.PS5API.get('/api/version'), { code: 'E107' });
	await assert.rejects(context.PS5API.post('/api/selfcheck', {}), { code: 'E107' });

	local = response(200, { ...environment, backend: { ok: false, code: 'E101' } });
	await button.click();
	assert.match(status.textContent, /E101/);
	assert(table.shows(environment.firmware));
	assert.equal(download.disabled, false);
	download.click();
	assert.equal(JSON.parse(await blob.text()).backend, 'E101');

	local = response(403, {});
	bridge = response(200, { version: 'v1.test' });
	await button.click();
	assert.match(status.textContent, /E107/);
	assert(table.shows('v1.test'));
	assert.equal(download.disabled, true);
	const beforeFailure = clicks;
	download.click();
	assert.equal(clicks, beforeFailure, 'a failed local refresh must clear the previous report');

	local = response(200, { ...environment, components: { fw3: 'missing', fw4: 'present', openclash: 'missing' } });
	await button.click();
	assert(!table.shows('仅检测到 fw3') && !table.shows('若 OpenClash 已接管'));
	assert.doesNotMatch(status.textContent, /E10\d/);
	assert(table.shows(environment.firmware) && table.shows('v1.test'));

	const network = {
		mode: 'gateway', target: 'configured', policy: 'mismatch', openclash: 'running',
		fake_ip: 'enabled', dns_hijack: 'enabled', dns53: 'listening', fw3: 'absent', fw4: 'present',
		nftables: 'present', iptables: 'absent', ipv6: 'enabled', transparent_proxy: 'enabled',
		ipv6_forwarding: 'disabled', ipv6_default_route: 'enabled', ipv6_ra: 'unknown',
		gateway_dns: 'enabled', gateway_manual: 'enabled', gateway_filter: 'enabled',
		dns_hits: 'matched', manual_hits: 'idle', forward_hits: 'unknown',
		port_dns_tcp: 'own', port_dns_udp: 'conflict', port_dns_tcp_bind: 'lan', port_dns_udp_bind: 'wildcard',
		port_dns: 'conflict', port_admin: 'own', port_manual: 'own', port_repo: 'own'
	};
	local = response(200, { ...environment, network: { ...network, dns_packets: 1234, manual_packets: 0,
		forward_packets: 99 }, upstream: 'v1.19.1' });
	bridge = response(200, { version: 'v1.19.1' });
	await button.click();
	assert(table.shows('网关控制') && table.shows('有监听') && table.shows('与当前配置不符'));
	assert(table.shows('策略 DNS 端口可能冲突') && table.shows('Fake-IP 已启用'));
	assert(table.shows('IPv6 路径') && table.shows('避免重复分流'));
	assert(table.shows('IPv6 转发') && table.shows('IPv6 默认路由') && table.shows('RA') && table.shows('透明代理配置线索'));
	assert(table.shows('已命中 · 1234 个包') && table.shows('尚未命中 · 0 个包') && !table.shows('99 个包'));
	assert(table.shows('本服务监听 · LAN 地址') && table.shows('被其他进程占用 · 通配地址'));
	assert.match(status.textContent, /网络提示/);
	download.click();
	assert.equal(blob.type, 'application/json');
	const exported = JSON.parse(await blob.text());
	assert.deepEqual(exported.network, network);
	assert.equal(exported.package, '0.3.6-r1');
	assert.equal(exported.version, 'v1.19.1');
	assert(!Object.hasOwn(exported, 'firmware'));

	ids['diag-details'].open = false;
	local = response(200, { ...environment, network: { ...network, mode: 'observe', policy: 'absent' } });
	await button.click();
	assert(ids['diag-details'].open && table.shows('只读检查'));
	assert(table.shows('切换到网关控制前请检查端口占用'));
	assert.doesNotMatch(status.textContent, /网络提示/);
	local = response(200, { ...environment, network: { ...network, mode: 'management', target: 'missing', policy: 'absent', port_dns: 'free' } });
	await button.click();
	assert(table.shows('仅管理') && table.shows('当前模式无需监听'));
	assert.doesNotMatch(status.textContent, /网络提示/);

	// The standalone page also fetches live state. It may fail independently.
	ids['diag-runtime'] = {};
	local = response(200, { ...environment, network: { ...network, gateway_dns: 'disabled', dns_hits: 'disabled',
		port_dns_tcp: 'free', port_dns_tcp_bind: 'loopback', port_dns_udp: 'free', port_dns: 'free' } });
	vm.runInContext(fs.readFileSync(scripts + 'diagnostics.js', 'utf8'), context);
	await next();
	assert.match(ids['diag-runtime'].textContent, /E101/);
	assert(!download.disabled && table.shows('仅回环') && table.shows('只能使用静态白名单'));
	assert(!table.shows('需要同时监听'));
	const service = {network_mode: 'gateway', ps5_ip: '192.0.2.42', gateway_filter: true, gateway_manual: false};
	runtime = response(200, { service: { ...service, gateway_dns: false }, status: { gateway: 'active', dns: 'disabled' } });
	await button.click();
	assert.match(ids['diag-runtime'].textContent, /策略 DNS 未启用.*手册重定向 未启用.*仅静态/);
	runtime = response(200, { service, status: { gateway: 'error', dns: 'error', gateway_error: 'secret-token' } });
	await button.click();
	assert.match(ids['diag-runtime'].textContent, /网关未受保护.*启动失败.*secret-token/);
	download.click();
	assert.doesNotMatch(await blob.text(), /secret-token|192\.0\.2\.42/);

	// Adversarial payloads must never be copied verbatim into the export.
	const secret = 'secret-token';
	dependencies = response(200, {code: 'constructor', package: [secret], python: secret,
		cryptography: 'toString', index: secret, location: secret, free_kib: 123456});
	await probe.click();
	assert(!dependencyTable.shows(secret));
	local = response(200, {
		...environment,
		firmware: secret, release: '192.0.2.2', architecture: secret, token: secret,
		upstream: 'v1.19.1-' + secret, backend: { ok: false, code: [secret] },
		services: { server: secret }, capabilities: { lua_version: secret, runtime: secret },
		network: { ...network, token: secret, mode: secret, port_dns: 'constructor', target: ['configured'],
			port_dns_tcp_bind: '192.0.2.2', ipv6_ra: 'aa:bb:cc:dd:ee:ff', dns_packets: 123456, raw_rules: secret }
	});
	bridge = response(502, { error: secret, code: secret });
	const refreshing = button.click();
	assert.equal(download.disabled, true);
	await refreshing;
	download.click();
	const data = await blob.text();
	assert.doesNotMatch(data, /secret-token|192\.0\.2\.2|constructor|aa:bb:cc:dd:ee:ff|123456|_packets/);
	assert.equal(JSON.parse(data).network.target, 'unknown');
	assert.equal(JSON.parse(data).bridge, 'unknown');
	assert.equal(JSON.parse(data).dependencies.code, 'unknown');
	assert.equal(JSON.parse(data).dependencies.package, 'unknown');
	await preview();
	console.log('LuCI diagnostics and network preview passed');
}

async function preview() {
	const fields = {}, controls = { table }, events = {}, calls = [];
	for (const key of ['enabled', 'gateway_dns', 'gateway_filter', 'gateway_manual'])
		fields[key] = {type: 'checkbox', checked: true};
	for (const [key, value] of Object.entries({network_mode: 'management', ps5_ip: '192.0.2.42',
		dns_port: '5353', admin_port: '8443', manual_port: '9443', repo_port: '8080'})) {
		fields[key] = {value, dispatchEvent(e) { events[e.type](); }};
	}
	let result, confirmed = false, reload;
	const page = vm.createContext({
		document: {
			getElementById(id) { const key = id.replace('preview-', ''); return controls[key] ||= {}; },
			querySelector(selector) { return fields[selector.match(/main\.(\w+)/)[1]]; },
			addEventListener(name, fn) { events[name] = fn; }
		},
		location: {pathname: '/network', replace(path) { reload = path; }},
		confirm(msg) { assert.match(msg, /整份网络与端口.*重新启用网关/); return confirmed; },
		AbortController, clearTimeout, Event,
		setTimeout(fn, delay) { if (delay === 5000) fn(); else return setTimeout(fn, delay); },
		PS5_CSRF: 'mock', PS5_NETWORK_ACTION_URL: '/network_action', PS5_DIAGNOSTICS_URL: '/diagnostics',
		async fetch(url, options) {
			assert.equal(options.credentials, 'same-origin');
			if (url === '/diagnostics') return response(200, {network: {fake_ip: 'enabled', dns_hijack: 'enabled'}});
			assert.equal(options.method, 'POST');
			assert.equal(options.headers['Content-Type'], 'application/json; csrf=mock');
			assert.equal(options.body, '{}');
			calls.push(url);
			return response(200, result);
		}
	});
	page.window = page;
	page.PS5Locale = context.PS5Locale;
	for (const name of ['api.js', 'network_preview.js']) vm.runInContext(fs.readFileSync(scripts + name, 'utf8'), page);
	await next();
	assert(table.shows('仅管理') && table.shows('不接管 DNS'));
	assert.match(controls.clash.textContent, /DNS 接管.*Fake-IP/);
	fields.network_mode.value = 'gateway';
	events.change();
	assert(table.shows('TCP / UDP 53 → 本机 5353'));
	fields.gateway_dns.checked = false;
	events.change();
	assert(table.shows('仅按静态') && controls.hint.textContent.includes('域名白名单无法生效'));
	fields.gateway_filter.checked = fields.gateway_manual.checked = false;
	events.change();
	assert.match(controls.hint.textContent, /请选择仅管理/);

	result = {ok: true, recommended: 15353, tcp: 'free', udp: 'conflict'};
	await controls.check.onclick();
	assert.equal(calls.at(-1), '/network_action?action=ports&port=5353');
	assert.match(controls.ports.textContent, /TCP 空闲.*UDP 占用冲突/);
	assert.equal(fields.dns_port.value, '5353', 'explicit port retained until accepted');
	assert(!controls.adopt.disabled);
	controls.adopt.onclick();
	assert.equal(fields.dns_port.value, '15353');
	assert(controls.adopt.disabled && calls.length === 1, 'adopting must not save or submit');
	fields.dns_port.value = '65536';
	await controls.check.onclick();
	assert.equal(calls.length, 1);
	fields.dns_port.value = '5353';
	const checking = controls.check.onclick();
	fields.dns_port.value = '5354';
	await checking;
	assert(controls.adopt.disabled, 'never apply stale recommendations');
	result = {ok: true, recommended: 8443, tcp: 'own', udp: 'own'};
	await controls.check.onclick();
	assert(controls.adopt.disabled, 'recommendations must not overlap other form ports');
	await controls.rollback.onclick();
	assert(!calls.some(url => url.includes('rollback')));
	confirmed = true;
	result = {ok: false, error: '无有效快照'};
	await controls.rollback.onclick();
	assert.equal(controls.result.textContent, result.error);
	assert(!controls.rollback.disabled && !reload);
	result = {ok: true};
	await controls.rollback.onclick();
	assert.equal(calls.at(-1), '/network_action?action=rollback');
	assert.equal(reload, '/network');
}

test().catch(error => { console.error(error); process.exitCode = 1; });
