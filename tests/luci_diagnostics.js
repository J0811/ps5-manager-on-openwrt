// Run the shipped diagnostics and API scripts against two independent, in-memory endpoints.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const button = { addEventListener(event, callback) { this[event] = callback; } };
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
const ids = { 'diag-refresh': button, 'diag-status': status, 'diag-table': table, 'diag-details': {} };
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
	document: { getElementById: id => ids[id] },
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

	local = response(403, {});
	bridge = response(200, { version: 'v1.test' });
	await button.click();
	assert.match(status.textContent, /E107/);
	assert(table.shows('v1.test'));

	local = response(200, { ...environment, components: { fw3: 'missing', fw4: 'present', openclash: 'missing' } });
	await button.click();
	assert(!table.shows('仅检测到 fw3') && !table.shows('若 OpenClash 已接管'));
	assert.doesNotMatch(status.textContent, /E10\d/);
	assert(table.shows(environment.firmware) && table.shows('v1.test'));
	console.log('LuCI diagnostics passed');
}

test().catch(error => { console.error(error); process.exitCode = 1; });
