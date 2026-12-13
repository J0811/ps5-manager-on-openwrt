(function () {
	var base = window.PS5_API_URL || '/cgi-bin/luci/admin/services/ps5-manage/api';
	var csrf = window.PS5_CSRF || (window.L && window.L.env && window.L.env.token) || '';

	function req(path, opts) {
		opts = opts || {};
		var url = base + '?path=' + encodeURIComponent(path);
		if (csrf) url += '&token=' + encodeURIComponent(csrf);
		var headers = { 'Accept': 'application/json' };
		if (opts.method === 'POST') {
			headers['Content-Type'] = opts.contentType || 'application/json';
		}
		return fetch(url, {
			method: opts.method || 'GET',
			headers: headers,
			body: opts.body || null,
			credentials: 'same-origin'
		}).then(function (r) {
			return r.text().then(function (t) {
				var data;
				try { data = JSON.parse(t); } catch (e) { data = { error: t }; }
				if (!r.ok) { throw data; }
				return data;
			});
		});
	}

	window.PS5API = {
		get: function (p) { return req(p, { method: 'GET' }); },
		post: function (p, b) {
			return req(p, { method: 'POST', body: JSON.stringify(b || {}) });
		},
		upload: function (p, blob) {
			return req(p, { method: 'POST', body: blob, contentType: 'application/octet-stream' });
		},
		download: function (p) {
			window.open(base + '?path=' + encodeURIComponent(p) + '&download=1' +
				(csrf ? '&token=' + encodeURIComponent(csrf) : ''), '_blank');
		}
	};
})();
