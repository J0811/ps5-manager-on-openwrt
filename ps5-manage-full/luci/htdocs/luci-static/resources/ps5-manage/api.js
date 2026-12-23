(function () {
	'use strict';
	var base = window.PS5_API_URL || '/cgi-bin/luci/admin/services/ps5-manage/api';
	var csrf = window.PS5_CSRF || (window.L && L.env && L.env.token);

	function url(path) {
		return base + '?path=' + encodeURIComponent(path);
	}

	async function request(path, body, type) {
		var target = url(path);
		var options = { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } };
		if (type) {
			if (!csrf) throw { error: '登录校验已失效，请刷新页面' };
			options.method = 'POST';
			options.headers['Content-Type'] = type + '; csrf=' + csrf;
			options.body = body;
			// One level is decoded by LuCI. The backend expects X-Filename percent encoded.
			if (body && body.name)
				target += '&filename=' + encodeURIComponent(encodeURIComponent(body.name));
		}
		var res = await fetch(target, options);
		if (res.redirected || res.status === 401)
			throw { error: '请重新登录 LuCI' };
		var data;
		try { data = await res.json(); }
		catch (e) { throw { error: '管理接口返回异常（HTTP ' + res.status + '），请刷新页面或检查服务日志' }; }
		if (!res.ok) throw data || { error: '请求失败（HTTP ' + res.status + '）' };
		return data;
	}

	window.PS5API = {
		get: function (p) { return request(p); },
		post: function (p, b) { return request(p, JSON.stringify(b || {}), 'application/json'); },
		upload: function (p, blob) { return request(p, blob, 'application/octet-stream'); },
		media: url,
		download: function (p) { window.open(url(p), '_blank', 'noopener'); }
	};
})();
