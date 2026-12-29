(function () {
	'use strict';

	var API = window.PS5API;
	function field(name) { return document.getElementById('proxy-' + name); }
	var mode = field('mode'), host = field('host'), port = field('port');
	var user = field('username'), password = field('password'), clear = field('clear');
	var saved = null, busy = false;
	var routes = window.PS5ProxyRoutes(field('routes'), {
		buttonClass: 'cbi-button',
		lock: function (value) { busy = value; sync(); },
		changed: function () { message(''); },
		test: function (purpose) {
			return API.post('/api/proxy/test', Object.assign(values(), { purpose: purpose }));
		}
	});

	function summary(data) {
		if (data.error) return '代理配置不可用，' + window.PS5Locale.message(data.error);
		if (!data.configured) return data.mode === 'env' ? '直连（未设置环境变量）' : '直连（页面设置）';
		var source = data.source === 'environment' ? '环境变量 ' + data.variable : '页面设置';
		var type = data.effective_mode === 'socks5' ? 'SOCKS5' : 'HTTP';
		// The backend masks credentials in url. Never build this string from form fields.
		return type + ' 代理 ' + data.url + '（' + source + '）';
	}

	function custom() { return mode.value === 'http' || mode.value === 'socks5'; }
	function defaultPort() { return mode.value === 'socks5' ? 1080 : 8080; }
	function canReuse() {
		return custom() && saved && saved.has_password && saved.credentials_ok !== false &&
			saved.mode === mode.value && saved.host === host.value.trim() &&
			Number(saved.port) === Number(port.value || defaultPort()) && saved.username === user.value;
	}

	function sync() {
		var locked = busy || !saved, reuse = canReuse();
		routes.lock(locked);
		[mode, field('test'), field('save')].forEach(function (el) { el.disabled = locked; });
		field('fields').hidden = !custom();
		[host, port, user].forEach(function (el) { el.disabled = locked || !custom(); });
		port.placeholder = '默认 ' + defaultPort();
		field('clear-wrap').hidden = !reuse;
		if (!reuse) clear.checked = false;
		clear.disabled = locked || !reuse;
		password.disabled = locked || !custom() || clear.checked;
		password.placeholder = clear.checked ? '将清除密码' : reuse ? '留空保留已保存的密码' : '可选';
		if (!saved) return;
		var hint = mode.value === 'env' ? '按服务的环境变量选择代理，例如 HTTPS_PROXY。' :
			mode.value === 'direct' ? '忽略服务中的代理环境变量。' :
			'只填域名或 IP。测试使用当前表单，不会保存。';
		if (!custom() && saved.host) hint += '保存后会删除原代理地址和账号。';
		if (custom() && saved.has_password && !reuse) hint += '服务器或账号已更改，如需认证请重新输入密码。';
		field('hint').textContent = hint;
	}

	function populate(data) {
		if (!data || ['env', 'direct', 'http', 'socks5'].indexOf(data.mode) < 0) {
			throw new Error('当前后端未提供代理配置，请检查服务版本。');
		}
		saved = data;
		routes.populate(data);
		mode.value = data.mode;
		host.value = data.host || '';
		port.value = data.port || '';
		user.value = data.username || '';
		password.value = '';
		clear.checked = false;
		field('current').textContent = data.error ? summary(data) : '当前使用' + summary(data);
		field('current').classList.toggle('ps5-error', !!data.error);
		document.getElementById('set-update-proxy').textContent = routes.summary(data) ||
			(data.error ? summary(data) : '检查更新时使用' + summary(data));
	}

	function values() {
		if (!custom()) return Object.assign({ mode: mode.value }, routes.values());
		return Object.assign({
			mode: mode.value, host: host.value.trim(), port: port.value || defaultPort(),
			username: user.value, password: clear.checked ? '' : password.value,
			keep_password: !!canReuse() && !clear.checked && !password.value
		}, routes.values());
	}

	function message(text, error) {
		field('result').textContent = text;
		field('result').classList.toggle('ps5-error', !!error);
	}

	async function request(action) {
		if (busy) return;
		if (action !== 'load' && custom() && (!host.reportValidity() || !port.reportValidity())) return;
		busy = true;
		field('retry').hidden = true;
		sync();
		try {
			if (action === 'load') {
				message('');
				populate(await API.get('/api/proxy'));
			} else if (action === 'test') {
				message('正在尝试访问 GitHub…');
				var data = await API.post('/api/proxy/test', values());
				if (!data.ok) throw new Error(data.error || '无法访问 GitHub');
				message('可访问 GitHub，耗时 ' + Number(data.elapsed_ms || 0) + ' 毫秒。本次测试未更改配置。');
			} else {
				message('正在保存…');
				populate(await API.post('/api/proxy', values()));
				message(saved.error ? '已保存，请修正上方的配置错误。' : '代理设置已生效。', saved.error);
			}
		} catch (err) {
			if (action === 'load') {
				field('current').textContent = '无法读取网络代理配置，请确认后端支持 v1.19.0 或更高版本。';
				field('retry').hidden = false;
			}
			message(err.error || err.detail || err.message || '请求失败，请重试。', true);
		} finally {
			busy = false;
			sync();
		}
	}

	[mode, host, port, user, password, clear].forEach(function (el) {
		el.addEventListener(el === mode || el === clear ? 'change' : 'input', function () {
			if (el !== password) password.value = '';
			routes.globalChanged();
			message('');
			sync();
		});
	});
	['retry', 'test', 'save'].forEach(function (action) {
		field(action).addEventListener('click', function () { request(action === 'retry' ? 'load' : action); });
	});
	request('load');
})();
