/* Both repository pages use this editor. User and index data are always plain text. */
window.PS5PluginAuto = function (root, options) {
	'use strict';
	var path = '/api/repo/auto';
	var modes = { manual: '仅手动检查', notify: '定时检查并通知', sync: '定时检查并同步到本地仓库' };
	var results = { ok: '已完成', failed: '失败', partial: '部分失败', busy: '仓库忙，已跳过', empty: '仓库暂无插件' };
	var states = { available: '可更新', synced: '已同步', skipped: '已跳过', failed: '失败' };
	var saved = null, boxes = [], changed = false, pending = false, generation = 0, timer;

	function add(parent, tag, text, style) {
		var el = document.createElement(tag);
		if (text) el.textContent = text;
		if (style) el.className = style;
		parent.appendChild(el);
		return el;
	}
	function select(label, id) {
		var wrap = add(fields, 'label', label);
		var el = add(wrap, 'select');
		el.id = 'plugin-auto-' + id;
		el.addEventListener('change', edit);
		return el;
	}
	function button(text, id, action, style) {
		var el = add(actions, 'button', text, style || options.secondary);
		el.type = 'button';
		el.id = 'plugin-auto-' + id;
		el.addEventListener('click', function () { return request(action); });
		return el;
	}
	function stamp(value) {
		return value ? new Date(value * 1000).toLocaleString() : '—';
	}

	var heading = add(root, 'h3', '插件更新计划');
	var times = add(root, 'p', '', 'field-help');
	var fields = add(root, 'div', '', 'auto-fields');
	var mode = select('更新方式', 'mode');
	Object.keys(modes).forEach(function (key) { add(mode, 'option', modes[key]).value = key; });
	var hours = select('检查间隔', 'hours');
	[6, 12, 24, 48, 168].forEach(function (h) { add(hours, 'option', h + ' 小时').value = String(h); });
	var sync = add(root, 'div');
	add(sync, 'p', '只同步勾选的插件，保留历史版本。不会在 PS5 上安装或运行插件。', 'field-help');
	add(sync, 'p', '仅同步可核实的正式新版。匹配不唯一、版本不明确或曾回滚的版本将跳过，请手动核对。', 'field-help');
	var stale = add(sync, 'p', '', 'field-help auto-error');
	var choices = add(sync, 'div', '', 'auto-choices');
	var empty = add(sync, 'p', '请选择要自动同步的本地插件', 'field-help');
	var note = add(root, 'p', '', 'field-help');
	var actions = add(root, 'div', '', 'auto-actions');
	var save = button('保存计划', 'save', 'save', options.primary);
	var run = button('立即执行计划', 'run', 'run');
	var reload = button('刷新状态', 'refresh', 'load');
	var message = add(actions, 'span');
	message.setAttribute('role', 'status');
	var summary = add(root, 'p', '', 'field-help');
	var items = add(root, 'ul');
	heading.id = 'plugin-auto-heading';
	root.setAttribute('aria-labelledby', heading.id);

	function show(text, error) {
		message.textContent = text;
		message.classList.toggle('auto-error', !!error);
	}

	function selection() {
		return boxes.filter(function (box) { return box.checked; }).map(function (box) { return box.value; });
	}

	function edit() {
		changed = true;
		show('尚未保存');
		controls();
	}

	function controls() {
		var manual = mode.value === 'manual', syncing = mode.value === 'sync';
		var locked = pending || !saved || saved.running;
		mode.disabled = pending || !saved;
		hours.disabled = locked || manual;
		sync.hidden = !syncing;
		boxes.forEach(function (box) { box.disabled = locked || !syncing; });
		empty.hidden = !boxes.length || !!selection().length;
		save.disabled = mode.disabled || !changed || (saved.running && !manual) || (syncing && !selection().length);
		run.disabled = locked || manual || changed;
		reload.disabled = pending;
		note.hidden = manual || !saved;
		note.textContent = saved && saved.subscribers ?
			'已订阅插件更新摘要的渠道数 ' + saved.subscribers :
			'尚无订阅渠道。请在设置的通知渠道中勾选「插件更新摘要」。';
	}

	function populate(data, previous) {
		var selected = new Set(changed ? selection() : data.plugins);
		if (data.stale && previous) {
			previous.plugins.forEach(function (id) {
				if (!data.plugins.includes(id)) selected.delete(id);
			});
		}
		stale.textContent = data.stale ? '插件文件已变更，原授权已失效。请重新勾选并保存计划。' : '';
		if (!changed) {
			mode.value = data.mode;
			hours.value = String(data.interval_hours);
		}
		choices.textContent = '';
		boxes = data.choices.map(function (item) {
			var label = add(choices, 'label');
			var box = add(label, 'input');
			box.type = 'checkbox';
			box.value = item.id;
			box.checked = selected.has(item.id);
			box.addEventListener('change', edit);
			add(label, 'span', [item.name, item.filename, item.version].filter(Boolean).join(' · '));
			return box;
		});
		if (!boxes.length) add(choices, 'p', '暂无可选插件，请先上传插件。');
		times.textContent = [modes[data.mode], '上次执行 ' + stamp(data.last_run),
			'下次执行 ' + stamp(data.next_run)].join(' · ');
		var last = data.last_result;
		summary.textContent = '';
		items.textContent = '';
		if (!last) return;
		summary.textContent = [results[last.status] || '—', '可更新 ' + last.available,
			'已同步 ' + last.synced, '已跳过 ' + last.skipped, '失败 ' + last.failed,
			'通知已入队 ' + last.queued].join(' · ');
		(last.items || []).forEach(function (item) {
			add(items, 'li', [item.name || item.id, item.version, states[item.state]].filter(Boolean).join(' · '));
		});
	}

	async function request(action) {
		if (pending || (action === 'save' && save.disabled) || (action === 'run' && run.disabled)) return;
		var epoch = generation;
		clearTimeout(timer);
		pending = true;
		controls();
		try {
			var data;
			if (action === 'save') {
				data = await options.post(path, { mode: mode.value, interval_hours: Number(hours.value),
					plugins: mode.value === 'sync' ? selection() : [] });
			} else if (action === 'run') data = await options.post(path + '/run', {});
			else data = await options.get(path);
			if (generation !== epoch) return;
			if (!data || !modes[data.mode] || !Array.isArray(data.choices)) throw new Error('无法读取插件更新计划。');
			var previous = saved;
			var finished = !data.running && (action === 'run' || (previous && previous.running));
			saved = data;
			if (action === 'save') changed = false;
			populate(data, previous);
			show(data.running ? '执行中，可改为仅手动检查并保存以停用计划。' :
				changed ? '尚未保存' : action === 'save' ? '已保存' : '');
			if (finished) options.refresh();
			if (data.running) timer = setTimeout(function () { request('load'); }, 2500);
		} catch (error) {
			if (generation !== epoch) return;
			if (error.status === 401 && options.logout) options.logout(error.message);
			else show(error.error || error.message || '无法读取插件更新计划。', true);
		} finally {
			if (generation === epoch) {
				pending = false;
				controls();
			}
		}
	}

	function reset() {
		generation++;
		clearTimeout(timer);
		saved = null;
		boxes = [];
		pending = changed = false;
		choices.textContent = items.textContent = times.textContent = summary.textContent = stale.textContent = '';
		mode.value = 'manual';
		hours.value = '24';
		show('');
		controls();
	}
	reset();
	return { refresh: function () { return request('load'); }, reset: reset };
};
