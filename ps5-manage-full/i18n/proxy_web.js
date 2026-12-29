const proxyRoutes = window.PS5ProxyRoutes($('proxy-routes'), {
  buttonClass: 'button button-secondary',
  lock(value) {
    proxyState.testing = value;
    syncProxyFields();
  },
  changed() {
    showFieldMessage('proxy-error', '');
    $('proxy-status').textContent = '';
  },
  async test(purpose) {
    try {
      return await api('/api/proxy/test', { ...proxyValues(), purpose }, 25000);
    } catch (error) {
      if (error.status === 401) showLogin(error.message);
      throw error;
    }
  }
});

for (const id of ['proxy-mode', 'proxy-host', 'proxy-port', 'proxy-username', 'proxy-password']) {
  $(id).addEventListener(id === 'proxy-mode' ? 'change' : 'input', proxyRoutes.globalChanged);
}
