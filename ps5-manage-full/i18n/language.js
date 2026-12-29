// LuCI serves a language-specific bundle. The standalone app uses the
// server-rendered document language. Neither interface stores a preference.
(function () {
	'use strict';
	const lang = __PS5_LANG__ || document.documentElement.lang.split('-')[0];
	window.PS5Locale = { lang };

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
