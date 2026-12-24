(function () {
	'use strict';
	var base = window.PS5_API_URL || '/cgi-bin/luci/admin/services/ps5-manage/api';
	var csrf = window.PS5_CSRF || (window.L && L.env && L.env.token);

	function url(path) {
		return base + '?path=' + encodeURIComponent(path);
	}

	async function request(path, body, type, signal) {
		var target = url(path);
		var options = { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } };
		if (signal) options.signal = signal;
		if (type) {
			if (!csrf) throw { code: 'E107', error: 'E107 · 登录校验已失效，请刷新页面' };
			options.method = 'POST';
			options.headers['Content-Type'] = type + '; csrf=' + csrf;
			options.body = body;
			// One level is decoded by LuCI. The backend expects X-Filename percent encoded.
			if (body && body.name)
				target += '&filename=' + encodeURIComponent(encodeURIComponent(body.name));
		}
		var res = await fetch(target, options);
		if (res.redirected || res.status === 401)
			throw { code: 'E107', error: 'E107 · 请重新登录 LuCI' };
		var data;
		try { data = await res.json(); }
		catch (e) {
			if (res.status === 403) throw { code: 'E107', error: 'E107 · 请确认 LuCI 登录状态和权限' };
			throw { code: 'E106', error: 'E106 · 管理接口返回异常（HTTP ' + res.status + '），请查看本地环境诊断' };
		}
		if (!res.ok) throw data || { error: '请求失败（HTTP ' + res.status + '）' };
		return data;
	}

	window.PS5API = {
		get: function (p, signal) { return request(p, undefined, undefined, signal); },
		post: function (p, b) { return request(p, JSON.stringify(b || {}), 'application/json'); },
		upload: function (p, blob) { return request(p, blob, 'application/octet-stream'); },
		media: url,
		download: function (p) { window.open(url(p), '_blank', 'noopener'); }
	};
})();
