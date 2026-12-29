// Pass the IPK or its staging directory to exercise both UIs in all three locales.
// Without a package this checks LuCI directly from the source tree.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const vm = require('node:vm');
const stage = process.argv[2];
const files = stage?.endsWith('.ipk') && JSON.parse(execFileSync('python3', ['-B', '-c', `
import io, json, sys, tarfile
with tarfile.open(sys.argv[1], 'r:gz') as ipk:
    payload = ipk.extractfile('./data.tar.gz').read()
with tarfile.open(fileobj=io.BytesIO(payload), mode='r:gz') as data:
    print(json.dumps({m.name: data.extractfile(m).read().decode() for m in data if m.isfile()
                      and m.name.startswith(('./usr/lib/lua/luci/view/', './usr/lib/ps5-manage/web/',
                                             './www/luci-static/resources/ps5-manage/'))}, ensure_ascii=False))
`, stage], { encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 }));
function read(path) {
	if (!files) return fs.readFileSync(path, 'utf8');
	return files[path.slice(stage.length)
		.replace(/^\/web\//, './usr/lib/ps5-manage/web/')
		.replace(/^\/luci\/htdocs\//, './www/')
		.replace(/^\/luci\/luasrc\//, './usr/lib/lua/luci/')];
}
const next = () => new Promise(resolve => setImmediate(resolve));

class Element {
	constructor(tag) {
		this.tag = tag;
		this.children = [];
		this.value = '';
		this.events = {};
		this.dataset = {};
		this.classList = { toggle: (name, flag) => { this[name] = flag; } };
	}
	addEventListener(type, fn) { (this.events[type] ||= []).push(fn); }
	fire(type) { for (const fn of this.events[type]) fn({ preventDefault() {} }); }
	setAttribute(name, value) { this[name] = value; }
	reportValidity() { return true; }
	appendChild(el) { this.children.push(el); }
	set textContent(value) { this.children = []; this.text = value; }
	get textContent() { return (this.text || '') + this.children.map(e => e.textContent).join(''); }
	set innerHTML(_) { throw new Error('Proxy status must be rendered as plain text'); }
}

async function exercise(web, lang, legacy = false) {
	const prefix = lang === 'zh' ? '' : lang + '/';
	const suffix = lang === 'zh' ? '' : '.' + lang;
	const base = (stage || 'ps5-manage-full') + '/luci/';
	const assets = base + 'htdocs/luci-static/resources/ps5-manage/' + prefix;
	const html = read(web ? stage + '/web/index' + suffix + '.html' :
		base + 'luasrc/view/ps5-manage/' + (stage ? lang + '/' : '') + 'settings.htm');
	const ids = {};
	for (const [, name] of html.matchAll(/\bid="([^"]+)"/g)) ids[name] = new Element();
	const $ = name => ids[name];
	const root = $('proxy-routes');
	assert.ok(root);
	const routes = { service: 'inherit', webkit: 'configured', index: 'direct', download: 'passwall', notify: 'openclash' };
	const config = {
		mode: 'http', host: 'proxy.lan', port: '8080', username: 'user', has_password: true,
		configured: true, url: 'http://proxy.lan:8080'
	};
	if (!legacy) Object.assign(config, {
		routes, providers: [{ label: 'OpenClash', id: 'openclash', mode: 'http', port: 7890 }],
		effective_routes: {
			service: { mode: 'http' }, webkit: { mode: 'http' }, index: { mode: 'direct' },
			download: { mode: 'error' }, notify: { mode: 'http', provider: 'openclash' }
		}
	});
	const posts = [];
	async function api(path, body) {
		if (!body) {
			assert.equal(path, '/api/proxy');
			return config;
		}
		posts.push({ path, body: JSON.parse(JSON.stringify(body)) });
		if (path === '/api/proxy') return { ...config, ...body };
		assert.equal(path, '/api/proxy/test');
		assert.ok(!('url' in body));
		if (body.purpose === 'notify') throw new Error(env.PS5Locale.message('连接测试失败，请检查代理或目标站点'));
		return { ok: true, route: { mode: 'http', provider: 'openclash' }, elapsed_ms: 17 };
	}
	const env = vm.createContext({
		$, document: { getElementById: $, createElement: tag => new Element(tag),
			documentElement: { lang }, querySelectorAll() { return []; }, addEventListener() {} },
		PS5Locale: { lang }, addEventListener() {},
		PS5API: { get: api, post: api }, api, authenticated: true, str: v => String(v ?? ''),
		showFieldMessage() {}, buttonBusy() {}, toast() {}, updates: { data: null }
	});
	env.window = env;
	if (stage) vm.runInContext(read(web ? stage + '/web/ps5-language.js' : assets + 'language.js'), env);
	else vm.runInContext(read('ps5-manage-full/i18n/runtime.js'), env);
	if (web) {
		vm.runInContext(read(stage + '/web/settings' + suffix + '.js'), env);
		env.renderUpdates = () => {};
		env.bindProxyEvents();
		await env.loadProxyConfig();
	} else {
		assert.ok(html.indexOf('/proxy_routes.js?') < html.indexOf('/proxy.js?'));
		vm.runInContext(read(assets + 'proxy_routes.js'), env);
		vm.runInContext(read(assets + 'proxy.js'), env);
		await next();
	}
	assert.equal(root.hidden, legacy);
	assert.equal(posts.length, 0);
	const save = () => web ? $('proxy-form').fire('submit') : $('proxy-save').fire('click');
	if (legacy) {
		save();
		await next();
		assert.ok(!('routes' in posts[0].body));
		return;
	}

	const groups = root.children.filter(el => el.className === 'ps5-route');
	assert.equal(groups.length, 5);
	const rows = {};
	for (const group of groups) {
		const [label, select, test, status] = group.children;
		assert.equal(label.htmlFor, select.id);
		const key = select.id.slice('proxy-route-'.length);
		assert.equal(select.value, routes[key]);
		assert.deepEqual(select.children.map(el => el.value),
			['inherit', 'direct', 'configured', 'auto', 'openclash', 'passwall', 'passwall2', 'mihomo', 'singbox']);
		rows[key] = { select, test, status };
	}
	assert.ok(root.textContent.includes({ en: 'Proxy by task', zh: '分项代理', ja: '用途別プロキシ' }[lang]));
	assert.ok(root.textContent.includes('7890'));
	assert.ok(rows.download.status['ps5-error']);
	assert.ok($(web ? 'update-proxy' : 'set-update-proxy').textContent.includes('WebKit'));
	root.children.find(el => el.tag === 'button').fire('click');
	assert.equal(posts.length, 0, 'Preset is a draft');
	rows.download.test.fire('click');
	assert.equal($('proxy-save').disabled, true);
	assert.equal(rows.index.select.disabled, true);
	assert.equal(posts[0].body.purpose, 'download');
	assert.deepEqual(posts[0].body.routes, {
		service: 'direct', webkit: 'direct', index: 'direct', download: 'auto', notify: 'openclash'
	});
	assert.equal(posts[0].body.keep_password, true);
	await next();
	assert.ok(rows.download.status.textContent.includes('OpenClash · HTTP · 17 ms'));
	assert.equal(rows.download.status['ps5-error'], false);
	rows.notify.test.fire('click');
	await next();
	assert.ok(rows.notify.status.textContent.includes({
		zh: '连接测试失败', en: 'Connection test failed', ja: '接続テストに失敗'
	}[lang]));
	assert.equal(rows.notify.status['ps5-error'], true);
	assert.equal($('proxy-save').disabled, false);
	assert.equal(rows.index.select.disabled, false);
	rows.index.select.value = 'passwall2';
	rows.index.select.fire('change');
	assert.equal(routes.index, 'direct', 'Draft never mutates the saved values');
	$('proxy-test').fire('click');
	await next();
	assert.ok(!('purpose' in posts[2].body), 'Global connection test is independent');
	assert.equal(posts[2].body.routes.index, 'passwall2');
	save();
	await next();
	assert.equal(posts.length, 4);
	assert.equal(posts[3].path, '/api/proxy');
	assert.deepEqual(posts[3].body.routes, posts[2].body.routes);
	assert.equal(rows.index.select.value, 'passwall2');
}

(async () => {
	for (const web of stage ? [false, true] : [false]) {
		for (const lang of stage ? ['zh', 'en', 'ja'] : ['zh']) await exercise(web, lang);
		await exercise(web, 'zh', true);
	}
	console.log(stage ? 'Proxy editor passed in both UIs and all three locales' : 'LuCI proxy editor passed');
})().catch(err => { console.error(err); process.exitCode = 1; });
