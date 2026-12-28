(function () {
	'use strict';
	const $ = id => document.getElementById('preview-' + id);
	const names = ['admin_port', 'manual_port', 'repo_port'];
	let recommendation = 0, checkedPorts = '', pending = false, restoring = false;
	let network;

	// Some LuCI versions render the form widgets after loading this template.
	function field(key) {
		const name = 'cbid.ps5-manage.main.' + key;
		const control = document.querySelector('[name="' + name + '"]') || document.getElementById(name);
		if (control && control.value === undefined && control.querySelector)
			return control.querySelector('input,select');
		return control;
	}
	function value(key) {
		const input = field(key);
		return input ? input.value : '';
	}
	function enabled(key) {
		const input = field(key);
		return input && (input.type === 'checkbox' ? input.checked : input.value === '1');
	}
	function ports() { return ['dns_port'].concat(names).map(value).join('/'); }
	function usable(port) {
		return Number.isInteger(port) && port > 0 && port <= 65535 &&
			!names.some(name => Number(value(name)) === port);
	}
	function buttons() {
		$('check').disabled = $('rollback').disabled = pending || restoring;
		$('adopt').disabled = pending || restoring || !recommendation || checkedPorts !== ports();
		$('adopt').textContent = '采用推荐端口' + (recommendation ? ' ' + recommendation : '');
	}
	function row(title, text) {
		const tr = $('table').insertRow();
		tr.insertCell().textContent = title;
		tr.insertCell().textContent = text;
	}
	function preview() {
		if (!field('dns_port') || !value('network_mode')) return;
		if (checkedPorts && checkedPorts !== ports()) {
			recommendation = 0;
			checkedPorts = '';
			$('ports').textContent = '表单端口已更改，请重新检测。';
		}
		buttons();
		const mode = value('network_mode'), gateway = enabled('enabled') && mode === 'gateway';
		const dns = gateway && enabled('gateway_dns'), manual = gateway && enabled('gateway_manual');
		const filter = gateway && enabled('gateway_filter');
		$('table').textContent = '';
		row('生效范围', !enabled('enabled') ? '服务停用' : gateway ? (value('ps5_ip') || '请填写目标 IPv4 地址') :
			mode === 'observe' ? '只读检查，不接管流量' : '仅管理，不接管流量');
		row('策略 DNS', dns ? 'TCP / UDP 53 → 本机 ' + (value('dns_port') || '端口未填写') : '不接管 DNS');
		row('用户手册', manual ? '重定向到本机 ' + (value('manual_port') || '端口未填写') : '不重定向');
		row('IPv4 访问限制', !filter ? '不启用本插件的访问限制' :
			dns ? '按域名解析结果和静态 IPv4 白名单放行' : '仅按静态 IPv4 地址和网段放行');
		row('IPv6', '本插件不限制 IPv6，其他路径未验证');
		$('hint').textContent = gateway && !dns && !manual && !filter ? '三项功能均已关闭，请选择仅管理模式。' :
			filter && !dns ? '域名白名单无法生效，请先确认静态 IPv4 白名单，以免误拦截。' : '';
		if (!network) return;
		const tips = [];
		if (network.openclash === 'running' || network.openclash === 'other_clash')
			tips.push('检测到 Clash 运行中，请确认 PS5 是否已经分流。');
		if (network.transparent_proxy === 'enabled') tips.push('OpenClash 配置显示已开启透明代理，请核对流量路径。');
		if (network.dns_hijack === 'enabled') tips.push('OpenClash 已配置 DNS 接管，请避免对同一目标重复重定向。');
		if (network.fake_ip === 'enabled') tips.push('Fake-IP 可能影响域名白名单，请勿把合成地址当作真实目标。');
		$('clash').textContent = tips.join('') || '请在「网络诊断」核对本机 DNS 和 OpenClash 配置，其他网关的设置需要另行检查。';
	}

	async function action(name, port) {
		const controller = new AbortController();
		const timer = setTimeout(() => controller.abort(), name === 'ports' ? 10000 : 30000);
		try {
			const result = await window.PS5API.networkAction(name, port, controller.signal);
			if (!result || result.ok !== true) throw new Error(result && window.PS5Locale.message(result.error) || '未收到操作成功确认。');
			return result;
		} finally { clearTimeout(timer); }
	}
	$('check').onclick = async function () {
		if (pending || restoring) return;
		const raw = value('dns_port'), port = Number(raw), before = ports();
		recommendation = 0;
		checkedPorts = '';
		if (!/^\d+$/.test(raw) || !Number.isInteger(port) || port < 1 || port > 65535) {
			$('ports').textContent = '请填写 1 到 65535 之间的整数端口。';
			buttons();
			return;
		}
		pending = true;
		buttons();
		$('ports').textContent = '正在检查 TCP 和 UDP…';
		try {
			const result = await action('ports', port);
			if (before !== ports()) {
				$('ports').textContent = '表单端口已更改，请重新检测。';
				return;
			}
			checkedPorts = before;
			const states = { own: '本服务监听', free: '空闲', conflict: '占用冲突', unknown: '未知' };
			let text = port + ' · TCP ' + (states[result.tcp] || '未知') + ' / UDP ' + (states[result.udp] || '未知') + '。';
			if (!usable(port)) text += '此端口与表单中的其他服务重复。';
			if (result.recommended !== port && usable(result.recommended)) {
				recommendation = result.recommended;
				text += '可采用 ' + recommendation + '，仅填入表单。';
			} else if (result.recommended !== port) {
				text += '暂无可用的推荐端口。';
			}
			$('ports').textContent = text;
		} catch (e) {
			$('ports').textContent = e.error || e.message || '端口检测失败，请重试。';
		} finally {
			pending = false;
			buttons();
		}
	};
	$('adopt').onclick = function () {
		if (pending || restoring || !usable(recommendation) || checkedPorts !== ports()) return;
		const input = field('dns_port'), port = recommendation;
		input.value = String(port);
		input.dispatchEvent(new Event('input', { bubbles: true }));
		input.dispatchEvent(new Event('change', { bubbles: true }));
		preview();
		$('ports').textContent = '已填入 ' + port + '，请确认预览后保存并应用。';
	};
	$('rollback').onclick = async function () {
		if (pending || restoring || !confirm('恢复本插件上次有效的整份网络与端口设置？将覆盖网络模式和端口，可能重新启用网关控制。未保存的修改会丢失。')) return;
		restoring = true;
		buttons();
		$('result').textContent = '正在恢复网络配置，请勿同时提交表单…';
		try {
			await action('rollback');
			$('result').textContent = '已恢复配置，请等待服务重新加载。页面将在 5 秒后刷新，请在「网络诊断」确认生效情况。';
			setTimeout(() => window.location.replace(window.location.pathname), 5000);
		} catch (e) {
			$('result').textContent = e.error || (e.name === 'AbortError' ? '恢复请求超时，请刷新核对生效情况。' : e.message || '恢复失败，请刷新核对配置。');
			restoring = false;
			buttons();
		}
	};
	document.addEventListener('submit', event => { if (restoring) event.preventDefault(); }, true);
	for (const event of ['input', 'change', 'cbi-dropdown-change', 'cbi-checkbox-change', 'DOMContentLoaded'])
		document.addEventListener(event, preview, true);
	document.addEventListener('luci-loaded', () => setTimeout(preview, 0));
	preview();
	fetch(window.PS5_DIAGNOSTICS_URL, { credentials: 'same-origin', cache: 'no-store' })
		.then(response => response.ok && !response.redirected ? response.json() : null)
		.then(data => {
			if (!data || !data.network) throw new Error();
			network = data.network;
			preview();
		}).catch(() => { $('clash').textContent = '暂时无法确认 OpenClash 配置，请在「网络诊断」重新检测。'; });
})();
