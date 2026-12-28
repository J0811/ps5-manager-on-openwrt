// Server responses must remain unmodified for diagnostics, exports and page refreshes.
const assert = require('node:assert/strict');
global.window = { PS5Locale: { lang: 'zh' } };
require('../ps5-manage-full/i18n/runtime.js');
const locale = window.PS5Locale;
const rows = [
	['dns', '2 个内置域名都解析到本机 192.0.2.1', '192.0.2.1'],
	['certificates', '用户手册站点（9443 端口）连不上：TimeoutError；管理页证书 28 天后到期', '9443', 'TimeoutError', '28'],
	['repo', 'http://192.0.2.1:8080/repo.json 正常，7 个条目', 'http://192.0.2.1:8080/repo.json', '7'],
	['gateway', 'ps5guard 规则表不存在；网关错误：策略 DNS 15353 启动失败，请检查 TCP 和 UDP 占用或更换端口（OSError）', 'ps5guard', '15353', 'TCP', 'UDP', 'OSError'],
	['upstream', '上游 192.0.2.2 没有应答：Timeout', '192.0.2.2', 'Timeout'],
	['conntrack', '可用，当前 456 条连接', '456'],
	['ps5', '192.0.2.3：本机见到 DNS 和连接记录，其他出口未验证', '192.0.2.3', 'DNS'],
	['ipv6', '本机已开启 IPv6 转发；本机存在 IPv6 默认路由。IPv4 策略不覆盖 IPv6，尚未确认 PS5 的实际路径。', 'IPv6', 'IPv4', 'PS5'],
	['ipv6', '无法完整读取本机 IPv6 状态。其他网关路径未验证。', 'IPv6'],
	['ipv6', '本机未见 IPv6 转发或默认路由。其他网关路径未验证。', 'IPv6'],
	['components', '解压引擎可用，unrar 引擎未安装，SMB未安装，代理未设置', 'unrar', 'SMB'],
	['resources', '数据目录剩余 1.5 GB，日志目录可写，3 个系统服务运行中', '1.5 GB', '3']
];
for (const lang of ['zh', 'en', 'ja']) {
	locale.lang = lang;
	for (const [id, detail, ...tokens] of rows) {
		const original = Object.freeze({ id, title: '原始标题', status: 'warn', detail, fix: '', code: 'keep' });
		const copy = locale.check(original);
		assert.notEqual(copy, original);
		assert.equal(copy.code, original.code);
		assert.equal(copy.status, original.status);
		assert.equal(copy.title === original.title, lang === 'zh');
		assert.equal(copy.detail === detail, lang === 'zh');
		for (const token of tokens) assert.ok(copy.detail.includes(token), copy.detail);
		if (lang === 'en') assert.doesNotMatch(copy.detail, /[\u4e00-\u9fff]/);
	}
	for (const [id, fix] of [['resources', '用 systemctl status 查看原因'], ['components', 'apt install foo'],
		['certificates', './install.sh'], ['conntrack', 'apt install conntrack']]) {
		assert.doesNotMatch(locale.check({ id, fix }).fix, /apt install|systemctl|install\.sh/);
	}
	const name = '未知；文件名，网关错误：$&.elf';
	assert.ok(locale.check({ id: 'repo', detail: '1 个条目，其中 1 个缺文件：' + name }).detail.includes(name));
	for (const raw of [name, undefined, null, 8, {}, '用户的原始文本：密码不正确']) assert.equal(locale.message(raw), raw);
	for (const err of ['密码不正确', '只读检查模式禁止修改或恢复访问策略', '没有其他可恢复配置'])
		assert.equal(locale.message(err) === err, lang === 'zh');
	const dns = '策略 DNS 5353 启动失败，请检查 TCP 和 UDP 占用或更换端口（OSError）。旧规则清理失败，请核对 ps5guard';
	for (const token of ['5353', 'OSError', 'TCP', 'UDP', 'ps5guard']) assert.ok(locale.message(dns).includes(token));
	if (lang === 'en') assert.doesNotMatch(locale.message(dns), /[\u4e00-\u9fff]/);
}
console.log('Runtime translations passed for zh, en and ja');
