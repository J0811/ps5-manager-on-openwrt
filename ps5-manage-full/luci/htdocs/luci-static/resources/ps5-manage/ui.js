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

	// Service flags describe intent. Only the running backend can report activation.
	function gatewayStatus(data) {
		const svc = data.service || {}, st = data.status || {};
		const gateway = svc.network_mode === 'gateway';
		const dns = gateway && svc.gateway_dns !== false;
		const error = st.gateway_error || (gateway && data.firewall && data.firewall.error);
		const active = gateway && st.gateway === 'active' && !!svc.ps5_ip && !error;
		function rule(enabled, description) {
			return !gateway || enabled === false ? '未启用' : (active ? description : '未生效');
		}
		return {
			mode: ({ management: '仅管理', observe: '只读检查', gateway: '网关控制' })[svc.network_mode] || '未知',
			gateway: !gateway ? '未启用' : active ? '已启用' : '网关未受保护',
			error: (window.PS5Locale ? window.PS5Locale.message(error) : error) || (gateway && !active ? '请检查网络配置和网关规则。' : ''),
			dns: !dns ? '未启用' : st.dns === 'running' ? '运行中' : st.dns === 'error' ? '启动失败' : '未运行',
			manual: rule(svc.gateway_manual, '已启用'),
			filter: rule(svc.gateway_filter, dns ? '已启用' : '仅静态 IPv4 白名单')
		};
	}

	window.PS5UI = { esc: esc, toast: toast, busy: busy, gatewayStatus: gatewayStatus };
})();
