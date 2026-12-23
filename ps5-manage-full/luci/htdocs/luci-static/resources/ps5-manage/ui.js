(function () {
	function esc(s) {
		return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
			return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
		});
	}

	function toast(msg, kind) {
		var el = document.getElementById('ps5-toast');
		if (!el) {
			el = document.createElement('div');
			el.id = 'ps5-toast';
			el.style.cssText = 'position:fixed;top:16px;right:16px;z-index:9999;padding:10px 14px;border-radius:6px;color:#fff;font-size:14px;max-width:420px;box-shadow:0 4px 14px rgba(0,0,0,.3);';
			document.body.appendChild(el);
		}
		el.style.background = kind === 'error' ? '#c0392b' : (kind === 'warn' ? '#d68910' : '#1e8449');
		el.textContent = msg;
		el.style.display = 'block';
		clearTimeout(el._t);
		el._t = setTimeout(function () { el.style.display = 'none'; }, 5000);
	}

	function busy(btn, on) {
		if (!btn) return;
		btn.disabled = !!on;
		btn.style.opacity = on ? '0.5' : '';
	}

	window.PS5UI = { esc: esc, toast: toast, busy: busy };
})();
