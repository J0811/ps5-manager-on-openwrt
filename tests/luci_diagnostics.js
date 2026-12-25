// Run the shipped diagnostics and API scripts against two independent, in-memory endpoints.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const button = { addEventListener(event, callback) { this[event] = callback; } };
const download = { ...button, getAttribute(name) { assert.equal(name, 'data-package'); return '0.3.2-r1'; } };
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
		assert.equal(url, '/api?path=%2Fapi%2Fversion');
		return bridge;
	}
});
context.window = context;

async function test() {
	for (const name of ['api.js', 'diagnostics.js']) {
		const path = 'ps5-manage-full/luci/htdocs/luci-static/resources/ps5-manage/' + name;
		vm.runInContext(fs.readFileSync(path, 'utf8'), context, { filename: path });
	}
	await new Promise(resolve => setImmediate(resolve)); // First refresh on page load
	assert.equal(button.disabled, false);
	assert.match(status.textContent, /E105/);
	assert(table.shows(environment.firmware));
	assert(table.shows(environment.release));
	assert(table.shows('仅检测到 fw3') && table.shows('若 OpenClash 已接管'));
	assert(table.shows('HTTP 200'));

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
	download.click();
	assert.equal(clicks, 1, 'a failed local refresh must clear the previous report');

	local = response(200, { ...environment, components: { fw3: 'missing', fw4: 'present', openclash: 'missing' } });
	await button.click();
	assert(!table.shows('仅检测到 fw3') && !table.shows('若 OpenClash 已接管'));
	assert.doesNotMatch(status.textContent, /E10\d/);
	assert(table.shows(environment.firmware) && table.shows('v1.test'));

	const network = {
		mode: 'gateway', target: 'configured', policy: 'mismatch', openclash: 'running',
		fake_ip: 'enabled', dns_hijack: 'enabled', dns53: 'listening', fw3: 'absent', fw4: 'present',
		nftables: 'present', iptables: 'absent', ipv6: 'enabled',
		port_dns: 'conflict', port_admin: 'own', port_manual: 'own', port_repo: 'own'
	};
	local = response(200, { ...environment, network, upstream: 'v1.19.1' });
	bridge = response(200, { version: 'v1.19.1' });
	await button.click();
	assert(table.shows('网关控制') && table.shows('有监听') && table.shows('与当前配置不符'));
	assert(table.shows('策略 DNS 端口可能冲突') && table.shows('Fake-IP 已启用'));
	assert(table.shows('IPv6 路径') && table.shows('避免重复分流'));
	assert.match(status.textContent, /网络提示/);
	download.click();
	assert.equal(blob.type, 'application/json');
	const exported = JSON.parse(await blob.text());
	assert.deepEqual(exported.network, network);
	assert.equal(exported.package, '0.3.2-r1');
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

	// Adversarial payloads must never be copied verbatim into the export.
	const secret = 'secret-token';
	local = response(200, {
		...environment,
		firmware: secret, release: '192.0.2.2', architecture: secret, token: secret,
		upstream: 'v1.19.1-' + secret, backend: { ok: false, code: [secret] },
		services: { server: secret }, capabilities: { lua_version: secret, runtime: secret },
		network: { ...network, token: secret, mode: secret, port_dns: 'constructor', target: ['configured'] }
	});
	bridge = response(502, { error: secret, code: secret });
	const refreshing = button.click();
	assert.equal(download.disabled, true);
	await refreshing;
	download.click();
	const data = await blob.text();
	assert.doesNotMatch(data, /secret-token|192\.0\.2\.2|constructor/);
	assert.equal(JSON.parse(data).network.target, 'unknown');
	assert.equal(JSON.parse(data).bridge, 'unknown');
	console.log('LuCI diagnostics passed');
}

test().catch(error => { console.error(error); process.exitCode = 1; });
