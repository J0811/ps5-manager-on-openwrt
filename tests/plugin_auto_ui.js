// With an IPK or stage, check the exact scripts delivered in both UIs.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const vm = require('node:vm');
const stage = process.argv[2];
const files = stage?.endsWith('.ipk') && JSON.parse(execFileSync('python3', ['-B', '-c', `
import io,json,sys,tarfile
with tarfile.open(sys.argv[1]) as pkg:
    with tarfile.open(fileobj=io.BytesIO(pkg.extractfile('./data.tar.gz').read())) as data:
        print(json.dumps({m.name: data.extractfile(m).read().decode() for m in data if m.isfile()
                          and m.name.rsplit('/', 1)[-1].startswith(('plugin_auto.', 'repository.',
                                                                  'settings.', 'index.', 'repo.'))
                          and m.name.endswith(('.js','.htm','.html'))}, ensure_ascii=False))
`, stage], { encoding: 'utf8', maxBuffer: 12 * 1024 * 1024 }));
function read(name) {
	if (!files) return fs.readFileSync((stage || 'ps5-manage-full') + '/' + name, 'utf8');
	const path = name.replace(/^web\//, './usr/lib/ps5-manage/web/')
		.replace(/^luci\/htdocs\//, './www/').replace(/^luci\/luasrc\//, './usr/lib/lua/luci/');
	assert.ok(files[path], path);
	return files[path];
}

class Element {
	constructor(tag) {
		this.tag = tag;
		this.children = [];
		this.events = {};
		this.classList = { toggle() {} };
	}
	get all() { return [this, ...this.children.flatMap(el => el.all)]; }
	addEventListener(name, fn) { this.events[name] = fn; }
	setAttribute(name, value) { this[name] = value; }
	appendChild(node) { this.children.push(node); }
	set textContent(value) { this.children = []; this.text = value; }
	get textContent() { return (this.text || '') + this.children.map(el => el.textContent).join(''); }
	set innerHTML(_) { throw Error('Plugin metadata must be plain text'); }
}

async function exercise(web, lang) {
	const prefix = lang === 'zh' ? '' : lang + '/';
	const suffix = lang === 'zh' ? '' : '.' + lang;
	const views = 'luci/luasrc/view/ps5-manage/' + (stage ? lang + '/' : '');
	const html = read(web ? 'web/index' + suffix + '.html' : views + 'repo.htm');
	assert.ok(html.includes('id="plugin-auto"'));
	if (!web) assert.ok(html.includes('/ps5-manage/' + prefix + 'plugin_auto.js?v='));
	const settings = read(web ? 'web/settings' + suffix + '.js' : views + 'settings.htm');
	assert.ok(settings.includes("'plugin.updates'"));
	assert.ok(settings.includes({ zh: '插件更新摘要', en: 'Plugin update summary', ja: 'プラグイン更新の概要' }[lang]));
	const root = new Element('section');
	const path = '/api/repo/auto';
	let refreshes = 0, timer = null, fail = false;
	let data = {
		mode: 'manual', interval_hours: 24, plugins: [], running: false, subscribers: 0,
		choices: [{ id: 'stable-id', name: '<b>example</b>', filename: 'example-1.bin', version: '1' },
			{ id: 'other', name: 'Another plugin', filename: 'test.elf', version: '1.2' }]
	};
	const posts = [];
	async function api(p, payload) {
		if (payload === undefined) {
			if (p === '/api/repo') return {};
			assert.equal(p, path);
			return data;
		}
		posts.push([p, JSON.parse(JSON.stringify(payload))]);
		if (fail) throw Error('save rejected');
		if (p === path + '/run') return { ...data, running: true };
		assert.equal(p, path);
		data = { ...data, ...payload, stale: 0 };
		return data;
	}
	const env = vm.createContext({
		document: { createElement: tag => new Element(tag) }, $: id => id === 'plugin-auto' ? root : new Element('p'),
		api, refreshRepo() { refreshes++; }, showLogin() {}, authenticated: true, epoch: 1,
		repoLoading: false, repoBusy: false, uploading: false, repoReadError: '', updateRepoControls() {},
		setTimeout(fn) { timer = fn; return 1; }, clearTimeout() { timer = null; }
	});
	env.window = env;
	const script = read(web ? 'web/repository' + suffix + '.js' :
		'luci/htdocs/luci-static/resources/ps5-manage/' + prefix + 'plugin_auto.js');
	vm.runInContext(script, env);
	if (web) env.applyRepo = () => { refreshes++; };
	const editor = web ? vm.runInContext('pluginSchedule', env) :
		env.PS5PluginAuto(root, { get: api, post: api, refresh: env.refreshRepo });
	const field = key => root.all.find(el => el.id === 'plugin-auto-' + key);
	const boxes = () => root.all.filter(el => el.tag === 'input');
	const mode = field('mode'), hours = field('hours'), save = field('save'), run = field('run');
	assert.ok(root.textContent.includes({
		zh: '插件更新计划', en: 'Plugin update schedule', ja: 'プラグイン更新のスケジュール'
	}[lang]));
	await editor.refresh();
	assert.equal(mode.value, 'manual');
	assert.ok(run.disabled && hours.disabled && save.disabled);
	mode.value = 'sync';
	mode.events.change();
	assert.ok(save.disabled && run.disabled, 'No implicit approvals');
	assert.ok(boxes().every(box => !box.checked));
	boxes()[0].checked = true;
	boxes()[0].events.change();
	hours.value = '12';
	hours.events.change();
	await editor.refresh();
	assert.ok(boxes()[0].checked && !boxes()[1].checked, 'Refresh preserves unsaved selections');
	assert.equal(hours.value, '12');
	fail = true;
	await save.events.click();
	assert.ok(root.textContent.includes('save rejected'));
	assert.ok(!save.disabled && run.disabled);
	fail = false;
	await save.events.click();
	assert.deepEqual(posts.at(-1), [path, { mode: 'sync', interval_hours: 12, plugins: ['stable-id'] }]);
	assert.ok(!run.disabled && save.disabled);
	await run.events.click();
	assert.deepEqual(posts.at(-1), [path + '/run', {}]);
	assert.ok(run.disabled && hours.disabled && !mode.disabled && timer);
	data = { ...data, last_result: { status: 'ok', available: 1, synced: 1, failed: 0, skipped: 0, queued: 1,
		items: [{ state: 'synced', name: 'Synced plugin', version: '2.0' }] } };
	timer();
	await new Promise(resolve => setImmediate(resolve));
	assert.equal(timer, null);
	assert.equal(refreshes, 1);
	assert.ok(root.textContent.includes('Synced plugin'));
	hours.value = '48';
	hours.events.change();
	data = { ...data, stale: 1, plugins: [] };
	await editor.refresh();
	assert.ok(!boxes()[0].checked && save.disabled, 'Do not grant new approval after a manual replacement');
	mode.value = 'notify';
	mode.events.change();
	await save.events.click();
	assert.deepEqual(posts.at(-1), [path, { mode: 'notify', interval_hours: 48, plugins: [] }]);
	await run.events.click();
	mode.value = 'manual';
	mode.events.change();
	assert.ok(!save.disabled);
	await save.events.click();
	assert.deepEqual(posts.at(-1), [path, { mode: 'manual', interval_hours: 48, plugins: [] }]);
	editor.reset();
	assert.equal(timer, null);
	assert.equal(boxes().length, 0);
	assert.ok(!root.textContent.includes('Synced plugin'));
}

(async () => {
	for (const web of stage ? [false, true] : [false]) {
		for (const lang of stage ? ['zh', 'en', 'ja'] : ['zh']) await exercise(web, lang);
	}
	console.log(stage ? 'Plugin schedule passed in both UIs and all three locales' : 'LuCI plugin schedule passed');
})().catch(err => { console.error(err); process.exitCode = 1; });
