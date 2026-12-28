// The server selects a fixed language variant for each request. This script
// only changes the user's preference, never application settings or data.
(function () {
	'use strict';
	const selectors = document.querySelectorAll('select[data-ps5-language]');
	const lang = selectors.length ? selectors[0].dataset.ps5Language : 'zh';
	window.PS5Locale = { lang };
	const saved = document.cookie.match(/(?:^|;\s*)ps5_language=(en|ja|zh)(?:;|$)/);
	let edited = false;
	document.addEventListener('input', function (event) {
		if (!event.target.matches('[data-ps5-language]')) edited = true;
	});
	for (const select of selectors) {
		select.value = saved ? saved[1] : '';
		select.addEventListener('change', function () {
			if (edited && !window.confirm(select.dataset.reload)) {
				select.value = saved ? saved[1] : '';
				return;
			}
			const value = select.value;
			if (!['', 'en', 'ja', 'zh'].includes(value)) return;
			document.cookie = 'ps5_language=' + value + '; Path=/; SameSite=Lax; Max-Age=' + (value ? 31536000 : 0);
			window.location.reload();
		});
	}

	// LuCI caches its menu separately. Only relabel this application's links.
	const menu = __PS5_MENU__;
	if (!menu) return;
	function updateMenu() {
		for (const link of document.querySelectorAll('a[href*="/admin/services/ps5-manage/"]')) {
			const slug = link.pathname.replace(/\/$/, '').split('/').pop();
			if (!Object.prototype.hasOwnProperty.call(menu, slug)) continue;
			for (const node of link.childNodes) {
				if (node.nodeType === 3 && node.nodeValue.trim()) node.nodeValue = menu[slug];
			}
		}
	}
	updateMenu();
	document.addEventListener('luci-loaded', updateMenu);
	window.addEventListener('load', updateMenu);
})();
