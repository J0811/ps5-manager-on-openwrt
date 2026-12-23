'use strict';

window.PS5Storage = function ({ showTab, sizeText, files, filesTransfers }) {
	const API = window.PS5API, UI = window.PS5UI;
	const $ = id => document.getElementById(id);
	const errorText = e => e.error || e.detail || e.message || String(e);
	const query = (path, args) => path + '?' + new URLSearchParams(args);
	const parent = path => path.slice(0, path.lastIndexOf('/')) || '/';
	const join = (dir, name) => dir.replace(/\/+$/, '') + '/' + name;
	const current = () => connections.find(c => c.id === $('nas-source').value);
	const selected = () => Array.from($('nas-list').querySelectorAll('input:checked'), el => el.value);
	let connections = [], editing = null, busy = false, folder = '', scanId = 0;
	let existingFiles = new Set();

	function cell(row, text) {
		const td = row.insertCell();
		td.textContent = text == null ? '' : text;
		return td;
	}

	function button(td, label, action, kind = '') {
		const b = document.createElement('button');
		b.type = 'button';
		b.className = 'cbi-button ' + kind;
		b.textContent = label;
		b.onclick = async () => {
			b.disabled = true;
			try { await action(b); }
			catch (e) { UI.toast(errorText(e), 'error'); }
			finally { b.disabled = false; }
		};
		td.append(b, ' ');
	}

	function updateTransfer() {
		$('nas-transfer').disabled = !files.host || !selected().length;
		$('nas-transfer').textContent = files.host ? '将选中项传到 ' + files.host : '请先连接 PS5';
	}

	function controls() {
		const conn = current(), editorOpen = !$('nas-editor').hidden;
		$('nas-browser').hidden = !conn || editorOpen;
		$('nas-source').disabled = busy || editorOpen || !conn;
		$('nas-refresh').disabled = busy || editorOpen;
		$('nas-edit').disabled = busy || editorOpen || !conn;
		$('nas-add').disabled = busy || editorOpen;
		$('nas-editor').disabled = $('nas-controls').disabled = busy;
		$('nas-up').disabled = !folder || folder === '/';
		$('nas-scan').disabled = !folder;
		$('nas-mkdir').disabled = $('nas-upload').disabled = !folder;
		updateTransfer();
	}

	// Keep the displayed directory and the target of write operations identical.
	async function run(action) {
		if (busy) return;
		busy = true;
		controls();
		try { await action(); }
		catch (e) { UI.toast(errorText(e), 'error'); }
		finally { busy = false; controls(); }
	}

	function showPermission() {
		const conn = current();
		if (!conn) {
			$('nas-info').textContent = '还没有 NAS 连接，请先添加。';
			return;
		}
		const access = !conn.write_checked ? '写入权限待检测' : conn.writable ? '可写' : '只读';
		$('nas-info').textContent = [conn.protocol.toUpperCase(), conn.host + ':' + conn.port,
			conn.share, conn.path, access, conn.write_error,
			conn.credentials_ok === false ? '无法解密，请重新填写登录信息' : ''].filter(Boolean).join(' · ');
	}

	async function refresh(preferred) {
		const data = await API.get('/api/nas');
		connections = data.connections || [];
		for (const id of ['nas-source', 'lib-source']) {
			const select = $(id), wanted = (id === 'nas-source' && preferred) || select.value;
			select.replaceChildren(...connections.map(c => new Option(c.name || c.host, c.id)));
			if (connections.length) select.value = connections.some(c => c.id === wanted) ? wanted : connections[0].id;
			if (id === 'lib-source' && wanted !== select.value && $('lib-mode').value === 'nas') {
				$('lib-path').value = '/';
				resetLibrary();
			}
		}
		$('nas-protocol').querySelector('[value="smb"]').disabled = data.protocols && data.protocols.smb === false;
		showPermission();
	}

	function syncProtocol() {
		const protocol = $('nas-protocol').value;
		$('nas-smb').hidden = protocol !== 'smb';
		$('nas-secure').hidden = protocol === 'smb';
		$('nas-verify').disabled = !$('nas-tls').checked;
		$('nas-port').placeholder = { webdav: '5005', ftp: '21', smb: '445' }[protocol];
	}

	function edit(conn) {
		editing = conn || {};
		for (const key of ['name', 'host', 'port', 'share', 'workgroup', 'username']) {
			$('nas-' + key).value = editing[key] || '';
		}
		$('nas-protocol').value = editing.protocol || 'webdav';
		$('nas-root').value = editing.path || '/';
		$('nas-tls').checked = !!editing.tls;
		$('nas-verify').checked = editing.verify_tls !== false;
		$('nas-password').disabled = false;
		$('nas-password').value = '';
		$('nas-password').placeholder = editing.has_password ? '留空保留原密码' : '';
		$('nas-clear').checked = false;
		$('nas-clear').parentElement.hidden = !editing.has_password;
		$('nas-test-result').textContent = '';
		$('nas-delete').hidden = !conn;
		$('nas-title').textContent = conn ? '编辑 NAS 连接' : '添加 NAS 连接';
		$('nas-editor').hidden = false;
		syncProtocol();
		controls();
		$('nas-name').focus();
	}

	function closeEditor() {
		editing = null;
		$('nas-password').value = '';
		$('nas-editor').hidden = true;
		controls();
	}

	function formData() {
		const protocol = $('nas-protocol').value, host = $('nas-host').value.trim();
		const port = Number($('nas-port').value || $('nas-port').placeholder);
		const tls = protocol !== 'smb' && $('nas-tls').checked;
		if (!host || !Number.isInteger(port) || port < 1 || port > 65535) throw Error('请填写服务器地址和有效的端口。');
		const clear = $('nas-clear').checked;
		const keep = !clear && editing.host === host && editing.protocol === protocol &&
			Number(editing.port) === port && !!editing.tls === tls;
		if (!keep && !clear && editing.has_password && !$('nas-password').value) {
			throw Error('连接地址或协议已变更，请重新填写或清除密码。');
		}
		return {
			id: editing.id, protocol, host, port,
			name: $('nas-name').value.trim(), path: $('nas-root').value || '/',
			share: $('nas-share').value, workgroup: $('nas-workgroup').value,
			username: $('nas-username').value, password: clear ? '' : $('nas-password').value, keep_password: keep,
			tls, verify_tls: $('nas-verify').checked
		};
	}

	$('nas-add').onclick = () => edit(null);
	$('nas-edit').onclick = () => edit(current());
	$('nas-cancel').onclick = closeEditor;
	$('nas-protocol').onchange = () => { $('nas-port').value = ''; syncProtocol(); };
	$('nas-tls').onchange = syncProtocol;
	$('nas-clear').onchange = () => {
		$('nas-password').value = '';
		$('nas-password').disabled = $('nas-clear').checked;
	};
	$('nas-test').onclick = () => run(async () => {
		const result = $('nas-test-result');
		result.textContent = '检测中…';
		try {
			const params = formData();
			if (!params.keep_password || params.password) delete params.id;
			const r = await API.post('/api/nas/test', params);
			result.textContent = r.write === 'ok' ? '连接成功，可读写' : '可读，写入失败 ' + (r.write_error || '');
		} catch (e) { result.textContent = errorText(e); }
	});
	$('nas-save').onclick = () => run(async () => {
		const r = await API.post('/api/nas/save', formData());
		invalidateLibrary(r.connection.id);
		closeEditor();
		UI.toast('已保存连接，稍后可刷新查看写入权限。');
		await load(r.connection.id, '/');
	});
	$('nas-delete').onclick = () => run(async () => {
		if (!confirm('删除连接「' + editing.name + '」？NAS 上的文件会保留。')) return;
		await API.post('/api/nas/delete', { id: editing.id });
		closeEditor();
		await load('', '/');
	});

	async function load(id, path, checkAccess = false) {
		folder = '';
		$('nas-list').textContent = '';
		$('nas-info').textContent = '正在读取连接…';
		try {
			await refresh(id);
			const conn = current();
			if (checkAccess && conn && conn.id === id && conn.credentials_ok !== false) {
				$('nas-info').textContent = '正在检测 NAS 读写权限…';
				const result = await API.post('/api/nas/test', { ...conn, keep_password: true });
				conn.write_checked = true;
				conn.writable = result.write === 'ok';
				conn.write_error = result.write_error || '';
				showPermission();
			}
		}
		catch (e) {
			$('nas-info').textContent = errorText(e);
			throw e;
		}
		if (current()) await list(current().id === id ? path : '/');
	}

	function promptName(promptText, name = '') {
		const value = prompt(promptText, name);
		if (value == null) return null;
		if (!value.trim() || /[\/\\]/.test(value) || value === '.' || value === '..') throw Error('请输入有效的名称。');
		return value;
	}

	async function modify(action, params) {
		$('nas-status').textContent = '正在处理…';
		try { await API.post('/api/nas/' + action, { id: current().id, ...params }); }
		catch (e) { $('nas-status').textContent = errorText(e); throw e; }
		invalidateLibrary(current().id);
		await list(folder);
	}

	function renderEntry(entry, id) {
		const row = $('nas-list').insertRow();
		const pick = document.createElement('input');
		pick.type = 'checkbox';
		pick.value = entry.path;
		pick.setAttribute('aria-label', '选择 ' + entry.name);
		pick.onchange = updateTransfer;
		cell(row).append(pick);
		if (entry.dir) button(cell(row), entry.name, () => run(() => list(entry.path)));
		else cell(row, entry.name);
		cell(row, entry.dir ? '目录' : '文件');
		const size = cell(row, entry.dir ? '' : sizeText(entry.size));
		const args = { id, path: entry.path };
		if (entry.dir) button(size, '计算大小', async () => {
			const data = await API.get(query('/api/nas/size', args));
			size.textContent = sizeText(data.size);
		});
		const actions = cell(row);
		if (!entry.dir) button(actions, '下载', () => API.download(query('/api/nas/download', args)));
		button(actions, '重命名', () => run(() => {
			const name = promptName('新名称', entry.name);
			if (name && name !== entry.name) return modify('rename', { from: entry.path, to: join(folder, name) });
		}));
		for (const [action, label] of [['copy', '复制'], ['move', '移动']]) {
			button(actions, label, () => run(() => {
				const dir = prompt('将「' + entry.name + '」' + label + '到当前 NAS 的目录', folder);
				if (!dir) return;
				if (!dir.startsWith('/')) throw Error('目标目录应以 / 开头。');
				return modify(action, { from: entry.path, to: join(dir, entry.name) });
			}));
		}
		button(actions, '删除', () => run(() => {
			const warning = entry.dir ? '及其全部内容' : '';
			if (confirm('永久删除「' + entry.path + '」' + warning + '？')) return modify('remove', { path: entry.path });
		}), 'cbi-button-remove');
	}

	async function list(path) {
		const id = current().id, table = $('nas-list');
		folder = '';
		table.textContent = '';
		$('nas-path').value = path;
		$('nas-status').textContent = '正在读取目录…';
		try {
			const data = await API.get(query('/api/nas/list', { id, path }));
			folder = data.path || '/';
			existingFiles = new Set(data.entries.filter(entry => !entry.dir).map(entry => entry.name));
			$('nas-path').value = folder;
			table.innerHTML = '<tr><th>选择</th><th>名称</th><th>类型</th><th>大小</th><th>操作</th></tr>';
			for (const entry of data.entries) renderEntry(entry, id);
			$('nas-status').textContent = folder + (data.entries.length ? ' · ' + data.entries.length + ' 项' : ' · 空目录');
		} catch (e) { $('nas-status').textContent = errorText(e); }
	}

	$('nas-refresh').onclick = () => run(() => load($('nas-source').value, folder || '/', true));
	$('nas-source').onchange = () => run(() => { showPermission(); return list('/'); });
	$('nas-up').onclick = () => run(() => list(parent(folder)));
	$('nas-go').onclick = () => run(() => list($('nas-path').value || '/'));
	$('nas-mkdir').onclick = () => run(() => {
		const name = promptName('新目录名');
		if (name) return modify('mkdir', { path: join(folder, name) });
	});
	$('nas-transfer').onclick = () => run(async () => {
		const host = files.host, paths = selected(), dest = $('nas-dest').value || '/data';
		if (!host || !paths.length) return;
		await API.post('/api/nas/transfer', { id: current().id, host, paths, dest, overwrite: 'skip' });
		UI.toast('已加入传输队列，可在「PS5 文件」查看进度。');
		$('nas-list').querySelectorAll('input:checked').forEach(input => { input.checked = false; });
		await filesTransfers();
	});

	function upload(items) {
		if (!folder || !items.length || busy) return;
		const overwrite = $('nas-conflict').value === 'overwrite';
		if (overwrite && !confirm('上传至「' + folder + '」并覆盖同名文件？')) return;
		run(async () => {
			const path = query('/api/nas/upload', { id: current().id, path: folder, overwrite });
			let skipped = 0;
			try {
				for (const [index, file] of items.entries()) {
					if (!overwrite && existingFiles.has(file.name)) { skipped++; continue; }
					$('nas-status').textContent = '上传中 ' + (index + 1) + '/' + items.length + ' · ' + file.name;
					try {
						await API.upload(path, file);
						existingFiles.add(file.name);
						invalidateLibrary(current().id);
					}
					catch (e) {
						if (!overwrite && e.error === 'exists') skipped++;
						else throw Error(file.name + ' · ' + errorText(e));
					}
				}
				UI.toast('已上传 ' + (items.length - skipped) + ' 项，跳过 ' + skipped + ' 项。');
			} finally { await list(folder); }
		});
	}

	$('nas-upload').onchange = e => { upload(Array.from(e.target.files)); e.target.value = ''; };
	$('nas-browser').ondragover = e => e.preventDefault();
	$('nas-browser').ondrop = e => { e.preventDefault(); upload(Array.from(e.dataTransfer.files)); };

	function renderGame(game, id) {
		const row = $('lib-games').insertRow();
		const base = id ? '/api/library/nas' : '/api/library';
		const args = id ? { id, path: game.path } : { path: game.path };
		const cover = cell(row, game.platform || '—');
		if (id ? game.kind === 'folder' : game.title) {
			const image = document.createElement('img');
			image.width = image.height = 48;
			image.alt = '';
			image.loading = 'lazy';
			image.onerror = () => { cover.textContent = game.platform || '—'; };
			image.src = API.media(query(base + '/icon', args));
			cover.replaceChildren(image);
		}
		const name = cell(row, game.name || game.folder);
		const path = document.createElement('small');
		path.textContent = game.path;
		name.append(document.createElement('br'), path);
		cell(row, game.title || '—');
		const types = { folder: '文件夹', image: '镜像', package: '安装包', archive: 'RAR' };
		cell(row, (types[game.kind] || game.kind || '—') + (game.parts > 1 ? ' · ' + game.parts + ' 卷' : ''));
		const actions = cell(row);
		button(actions, game.size == null ? '计算大小' : sizeText(game.size), async b => {
			const result = await API.get(query(base + '/size', args));
			b.textContent = sizeText(result.size);
		});
		if (id) button(actions, '打开所在目录', () => {
			if (busy || editing) return UI.toast('请先完成 NAS 中的操作。', 'warn');
			showTab('nas', { id, path: parent(game.path) });
		});
	}

	function resetLibrary() {
		scanId++;
		const nas = $('lib-mode').value === 'nas';
		$('lib-nas').hidden = !nas;
		$('lib-games').textContent = '';
		$('lib-refresh').disabled = nas && !$('lib-source').value;
		$('lib-status').textContent = $('lib-refresh').disabled ? '请先添加 NAS 连接。' : '点击「扫描游戏库」读取游戏。';
	}

	function invalidateLibrary(id) {
		if ($('lib-mode').value === 'nas' && $('lib-source').value === id) resetLibrary();
	}

	async function scan() {
		const seq = ++scanId, status = $('lib-status'), table = $('lib-games');
		const nas = $('lib-mode').value === 'nas';
		const id = nas ? $('lib-source').value : '';
		if (nas && !id) return resetLibrary();
		const path = $('lib-path').value || '/';
		const args = { refresh: 1 };
		table.textContent = '';
		status.textContent = '扫描中…';
		$('lib-refresh').disabled = true;
		try {
			const result = await API.get(nas ? query('/api/library/nas', { id, path, ...args }) : query('/api/library', args));
			if (seq !== scanId) return;
			const games = result.games || [];
			const summary = games.length ? games.length + ' 个游戏' : nas ? '该目录中未发现游戏。' : '未发现游戏，请检查主机的扫描路径。';
			const details = [summary, result.truncated ? '已达扫描上限，请缩小扫描范围' : '', ...(result.errors || [])];
			status.textContent = details.filter(Boolean).join(' · ');
			table.innerHTML = '<tr><th>封面</th><th>游戏与路径</th><th>标题 ID</th><th>类型</th><th>大小与操作</th></tr>';
			for (const game of games) renderGame(game, id);
		} catch (e) { if (seq === scanId) status.textContent = errorText(e); }
		finally { if (seq === scanId) $('lib-refresh').disabled = false; }
	}

	$('nas-scan').onclick = () => showTab('library', { id: current().id, path: folder });
	$('lib-source').onchange = () => { $('lib-path').value = '/'; resetLibrary(); };
	$('lib-mode').onchange = resetLibrary;
	$('lib-path').oninput = resetLibrary;
	$('lib-refresh').onclick = scan;

	async function open(tab, location) {
		if (tab === 'nas') {
			if (!editing && (location || !folder)) {
				const target = location || { id: $('nas-source').value, path: '/' };
				await run(() => load(target.id, target.path));
			}
			return;
		}
		// The overview can open #library before the NAS browser is initialized.
		if (!connections.length) await run(() => refresh());
		if (location) {
			$('lib-mode').value = 'nas';
			$('lib-source').value = location.id;
			$('lib-path').value = location.path;
			resetLibrary();
			await scan();
		} else if (!$('lib-status').textContent) {
			resetLibrary();
		}
	}

	return { open, updateTransfer };
};
