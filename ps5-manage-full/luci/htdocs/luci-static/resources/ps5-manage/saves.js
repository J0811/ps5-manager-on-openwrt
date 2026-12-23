(function (api, ui) {
	'use strict';

	const el = name => document.getElementById('saves-' + name);
	const message = e => (e && (e.error || e.detail || e.message)) || String(e);
	const date = seconds => seconds ? new Date(seconds * 1000).toLocaleString() : '—';
	const game = save => [save.name !== save.title_id && save.name, save.title_id,
		(save.kind || '').toUpperCase()].filter(Boolean).join(' · ');
	const labels = { queued: '排队中', running: '进行中', done: '已完成', failed: '失败',
		canceled: '已取消', skipped: '已跳过', error: '失败', gone: '任务记录已过期' };
	const active = job => job.state === 'queued' || job.state === 'running';
	const visible = () => !document.hidden && !document.getElementById('adv-saves').hidden;
	let config, sizeText, timer, host = '', ftp = false, dirty = false;
	let polling = false, pollAgain = false, hadActive = false, saving = false, backingUp = false;

	function row(table, values) {
		const tr = el(table).insertRow();
		for (const v of values) tr.insertCell().textContent = v;
		return tr.insertCell();
	}

	function button(cell, title, fn, danger) {
		const btn = document.createElement('button');
		btn.className = 'cbi-button' + (danger ? ' cbi-button-remove' : '');
		btn.type = 'button';
		btn.textContent = title;
		btn.onclick = async function () {
			ui.busy(btn, true);
			try { await fn(); }
			catch (e) { ui.toast(message(e), 'error'); }
			finally { ui.busy(btn, false); }
		};
		cell.append(btn, ' ');
		return btn;
	}

	function updateFields() {
		const enabled = el('enabled').checked;
		const mode = el('schedule').value;
		el('close').disabled = el('schedule').disabled = !enabled;
		el('time').parentElement.hidden = el('time').disabled = !enabled || mode !== 'daily';
		el('hours').parentElement.hidden = el('hours').disabled = !enabled || mode !== 'interval';
	}

	function renderConfig(cfg) {
		config = cfg;
		dirty = false;
		const auto = cfg.auto;
		el('nas').value = cfg.nas_id;
		el('path').value = cfg.dest_path;
		el('layout').value = cfg.layout;
		el('keep').value = cfg.keep;
		el('enabled').checked = !!auto.enabled;
		el('close').checked = auto.on_game_close !== false;
		el('schedule').value = auto.schedule || 'off';
		el('time').value = auto.time || '04:00';
		el('hours').value = auto.interval_hours || 6;
		el('config-status').textContent = cfg.nas_id
			? '当前备份位置 ' + el('nas').selectedOptions[0].textContent + ' · ' + cfg.dest_path
			: '请选择 NAS 连接并保存。可以在 NAS 页添加连接。';
		el('fields').disabled = false;
		el('history').textContent = el('history-status').textContent = '';
		el('history-refresh').disabled = !cfg.nas_id;
		updateFields();
		updateSelection();
	}

	// Load the schedule and NAS independently of the potentially offline console.
	async function loadConfig() {
		if (saving) return;
		saving = el('fields').disabled = true;
		el('config-status').textContent = '正在读取备份设置…';
		try {
			const [cfg, nas] = await Promise.all([dirty ? config : api.get('/api/saves/config'), api.get('/api/nas')]);
			if (!cfg.auto) throw new Error('自动备份需要 1.19.0 或更高版本的后端');
			const select = el('nas');
			const id = dirty ? select.value : cfg.nas_id;
			select.replaceChildren(new Option('未选择', ''));
			for (const item of nas.connections) {
				const hint = !item.write_checked ? '（待检测）' : item.writable ? '' : '（只读）';
				select.add(new Option((item.name || item.id) + hint, item.id));
			}
			if (id && !nas.connections.some(c => c.id === id))
				select.add(new Option('连接已失效 ' + id, id));
			if (dirty) {
				select.value = id;
				el('fields').disabled = false;
				el('config-status').textContent = '设置有改动，保存后生效。';
			} else renderConfig(cfg);
		} catch (e) {
			el('config-status').textContent = '读取备份设置失败 · ' + message(e);
		} finally { saving = false; }
	}

	el('config').oninput = function () {
		dirty = true;
		updateFields();
		updateSelection();
		el('config-status').textContent = '设置有改动，保存后生效。';
	};
	el('config').onsubmit = async function (event) {
		event.preventDefault();
		const auto = {
			enabled: el('enabled').checked, on_game_close: el('close').checked,
			schedule: el('schedule').value, time: el('time').value || '04:00',
			interval_hours: el('hours').disabled ? config.auto.interval_hours : Number(el('hours').value)
		};
		if (auto.enabled && !el('nas').value) return ui.toast('请先选择 NAS 连接', 'warn');
		if (auto.enabled && !auto.on_game_close && auto.schedule === 'off')
			return ui.toast('请勾选游戏退出备份或选择定时方式', 'warn');
		saving = el('fields').disabled = true;
		try {
			const result = await api.post('/api/saves/config', {
				nas_id: el('nas').value, dest_path: el('path').value.trim(),
				layout: el('layout').value, keep: Number(el('keep').value), auto: auto
			});
			renderConfig(result.config);
			renderAuto(result.auto_status);
			ui.toast('存档备份设置已保存');
			refreshJobs();
		} catch (e) { ui.toast(message(e), 'error'); }
		finally { saving = el('fields').disabled = false; }
	};

	function renderAuto(status) {
		if (!status) return;
		const parts = [status.enabled ? '自动备份已启用' : '自动备份未启用'];
		if (status.enabled) {
			parts.push(status.host || '等待选择主机');
			if (status.host) parts.push(!status.probe_ok ? '暂时无法连接' :
				status.host_state === 'standby' ? '待机中' :
				status.host_state !== 'on' ? '离线' : status.game_running || '空闲');
			if (status.next_run) parts.push(status.next_run_due ? '定时任务等待主机空闲' :
				'下次定时备份 ' + date(status.next_run));
			parts.push('待备份游戏 ' + status.pending + ' 个');
		}
		el('auto-status').textContent = parts.join(' · ');
		const last = status.last;
		el('last').textContent = last ? [
			'上次自动备份', date(last.at), last.reason === 'game_close' ? '游戏退出' : '定时',
			last.title_id, labels[last.job_state || last.state], last.error || last.job_error
		].filter(Boolean).join(' · ') : '';
	}

	async function refreshJobs() {
		clearTimeout(timer);
		if (!visible()) return;
		if (polling) { pollAgain = true; return; }
		polling = true;
		let delay = 15000;
		try {
			const result = await api.get('/api/saves/jobs');
			if (pollAgain) return;
			renderAuto(result.auto_status);
			const jobs = result.jobs;
			el('jobs-status').textContent = jobs.length ? '' : '暂无任务';
			el('jobs').textContent = '';
			for (const job of jobs.filter((j, i) => i < 6 || active(j))) {
				const detail = [job.done + '/' + job.total, job.current, job.error,
					job.safety_path && '保护副本 ' + job.safety_path, job.restored_path];
				const actions = row('jobs', [job.name, job.host, labels[job.state] || job.state,
					detail.filter(Boolean).join(' · ')]);
				if (active(job)) button(actions, '取消', async function () {
					if (!confirm('取消任务「' + job.name + '」？')) return;
					await api.post('/api/saves/cancel', { id: job.id });
					refreshJobs();
				});
			}
			const busy = jobs.some(active);
			delay = busy ? 2500 : result.auto_status && result.auto_status.enabled ? 15000 : 0;
			if (hadActive && !busy && visible()) {
				if (host && !selected().length) loadConsole();
				if (el('history-status').textContent) loadHistory();
			}
			hadActive = busy;
		} catch (e) { el('jobs-status').textContent = '无法刷新任务 · ' + message(e); }
		finally {
			polling = false;
			if (visible() && (pollAgain || delay)) timer = setTimeout(refreshJobs, pollAgain ? 0 : delay);
			pollAgain = false;
		}
	}

	const selected = () => Array.from(el('list').querySelectorAll('input:checked'), cb => cb.value);
	function updateSelection() {
		const count = selected().length;
		const total = el('list').rows.length;
		el('all').disabled = !ftp || !total;
		el('all').checked = !!total && count === total;
		el('all').indeterminate = count > 0 && count < total;
		el('backup').textContent = count ? '备份选中项（' + count + '）' : '备份选中项';
		el('backup').disabled = backingUp || dirty || !ftp || !config || !config.nas_id || !count;
		for (const btn of el('history').querySelectorAll('button')) btn.disabled = !ftp || dirty;
	}

	function resetConsole() {
		host = '';
		ftp = false;
		el('list').textContent = '';
		el('status').textContent = '请读取当前主机的存档。';
		updateSelection();
	}

	async function loadConsole() {
		if (el('refresh').disabled) return;
		resetConsole();
		el('refresh').disabled = el('host').disabled = true;
		el('status').textContent = '正在读取主机存档…';
		try {
			const requested = el('host').value.trim();
			const data = await api.get('/api/saves' + (requested ? '?host=' + encodeURIComponent(requested) : ''));
			el('hosts').replaceChildren(...data.hosts.map(ip => new Option(ip, ip)));
			if (!data.host) {
				el('status').textContent = '未发现主机。可以输入 PS5 地址，或直接查看 NAS 备份历史。';
				return;
			}
			const ip = data.host;
			host = el('host').value = ip;
			ftp = data.ftp_available;
			el('status').textContent = data.saves.length + ' 个存档' + (data.truncated ? '（列表已截断）' : '') +
				' · ' + sizeText(data.total_bytes) + (ftp ? ' · FTP ' + data.ftp_port : ' · 未开启 FTP，无法备份、下载或恢复');
			for (const save of data.saves) {
				const actions = row('list', ['', game(save), save.user_id, sizeText(save.size),
					date(save.last_backup && save.last_backup.at)]);
				const check = document.createElement('input');
				check.type = 'checkbox';
				check.value = save.path;
				check.disabled = !ftp;
				check.setAttribute('aria-label', game(save) + ' ' + save.user_id);
				actions.parentNode.cells[0].append(check);
				button(actions, '下载', () => api.download('/api/saves/download?' +
					new URLSearchParams({ host: ip, path: save.path }))).disabled = !ftp;
				button(actions, '删除', async function () {
					if (!confirm('永久删除 ' + ip + ' 上用户 ' + save.user_id + ' 的 ' + game(save) + ' 存档？')) return;
					await api.post('/api/saves/delete', { host: ip, path: save.path });
					if (host === ip) loadConsole();
				}, true);
			}
		} catch (e) { el('status').textContent = '读取主机存档失败 · ' + message(e); }
		finally {
			el('refresh').disabled = el('host').disabled = false;
			updateSelection();
		}
	}

	async function queue(action, body) {
		await api.post('/api/saves/' + action, body);
		if (action === 'backup' && host === body.host) {
			for (const cb of el('list').querySelectorAll('input:checked'))
				if (body.paths.includes(cb.value)) cb.checked = false;
		}
		hadActive = true;
		ui.toast('存档任务已加入队列');
		refreshJobs();
	}

	el('backup').onclick = async function () {
		const paths = selected();
		if (paths.length > 500) return ui.toast('每次最多备份 500 个存档', 'warn');
		backingUp = true;
		updateSelection();
		try {
			await queue('backup', { host: host, paths: paths, nas_id: config.nas_id,
				dest_path: config.dest_path, layout: config.layout, keep: config.keep });
		} catch (e) { ui.toast(message(e), 'error'); }
		finally { backingUp = false; updateSelection(); }
	};

	async function loadHistory() {
		if (el('history-refresh').disabled) return;
		const source = config;
		el('history-refresh').disabled = true;
		el('history').textContent = '';
		el('history-status').textContent = '正在读取 NAS 备份…';
		try {
			const data = await api.get('/api/saves/nas-backups?' +
				new URLSearchParams({ nas_id: source.nas_id, path: source.dest_path }));
			if (source !== config) return;
			el('history-status').textContent = data.nas_name + ' · ' + data.path + ' · ' + data.backups.length + ' 个备份';
			for (const item of data.backups) {
				const stamp = item.stamp.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)$/, '$1-$2-$3 $4:$5:$6');
				const actions = row('history', [game(item), item.user_id, stamp +
					(item.before_restore ? '（保护副本）' : ''), sizeText(item.size)]);
				button(actions, '恢复', async function () {
					if (!host || !ftp || source !== config) return;
					const user = prompt('恢复 ' + game(item) + ' 到 ' + host + ' 的哪个用户？请输入 8 位十六进制用户 ID。', item.user_id);
					if (user === null) return;
					if (!/^[0-9a-f]{8}$/i.test(user)) return ui.toast('用户 ID 格式有误', 'error');
					if (!confirm('将 ' + item.path + ' 恢复到 ' + host + ' 的用户 ' + user +
						'，会覆盖同名文件。服务会尝试创建保护副本，失败时仍可能继续恢复。确定继续？')) return;
					await queue('restore', { host: host, nas_id: source.nas_id, path: item.path,
						target_user: user, safety_backup: true });
				}).disabled = !ftp || dirty;
			}
		} catch (e) {
			if (source === config) el('history-status').textContent = '读取备份失败 · ' + message(e);
		} finally { if (source === config) el('history-refresh').disabled = false; }
	}

	el('host').oninput = resetConsole;
	el('refresh').onclick = loadConsole;
	el('history-refresh').onclick = loadHistory;
	el('list').onchange = updateSelection;
	el('all').onchange = function () {
		for (const cb of el('list').querySelectorAll('input')) cb.checked = this.checked;
		updateSelection();
	};
	document.addEventListener('visibilitychange', refreshJobs);
	window.PS5Saves = {
		init: function (formatSize) {
			sizeText = formatSize;
			if (document.getElementById('adv-saves').hidden) return Promise.resolve();
			return Promise.all([loadConfig(), refreshJobs(), loadConsole()]);
		}
	};
})(window.PS5API, window.PS5UI);
