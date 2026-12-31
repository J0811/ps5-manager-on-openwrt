// Translate only known response fields and complete server messages. Never scan the DOM.
(function (locale) {
	'use strict';
	const messages = new Map([
		['请先登录', ['Sign in first.', '先にログインしてください。']],
		['密码不正确', ['Incorrect password.', 'パスワードが違います。']],
		['当前密码不正确', ['Incorrect current password.', '現在のパスワードが違います。']],
		['管理密码至少 10 个字符', ['Use at least 10 characters for the admin password.', '管理パスワードは 10 文字以上にしてください。']],
		['新密码至少 10 个字符', ['Use at least 10 characters for the new password.', '新しいパスワードは 10 文字以上にしてください。']],
		['新密码过长', ['The new password is too long.', '新しいパスワードが長すぎます。']],
		['尝试过于频繁，请稍后再试', ['Too many attempts. Try again later.', '試行回数が多すぎます。しばらくしてからお試しください。']],
		['操作校验失效，请刷新后重试', ['Request verification expired. Refresh and try again.', '操作の認証が失効しました。更新して再度お試しください。']],
		['仅允许家庭局域网管理', ['Management is restricted to the home LAN.', '管理は家庭内 LAN からのみ可能です。']],
		['管理入口地址不匹配', ['Admin URL mismatch.', '管理画面のアドレスが一致しません。']],
		['拒绝跨站请求', ['Cross-site request rejected.', 'クロスサイトリクエストが拒否されました。']],
		['请求格式或大小不正确', ['Invalid request format or size.', 'リクエストの形式またはサイズが正しくありません。']],
		['未知操作', ['Unknown action.', '不明な操作です。']],
		['上游未提供此接口', ['This upstream version does not provide this API.', '上流のバージョンにこの API がありません。']],
		['请通过 OpenWrt 软件包管理器升级', ['Upgrade using the OpenWrt package manager.', 'OpenWrt のパッケージマネージャーで更新してください。']],
		['读取状态失败，请检查服务日志', ['Could not read status. Check the service logs.', '状態を取得できません。サービスログを確認してください。']],
		['保存失败，请检查服务日志', ['Save failed. Check the service logs.', '保存できません。サービスログを確認してください。']],
		['自检正在进行，请稍候', ['A self-check is in progress. Please wait.', 'セルフチェック中です。お待ちください。']],
		['自检未启用', ['Self-check is disabled.', 'セルフチェックは無効です。']],
		['查询参数不正确', ['Invalid query parameters.', 'クエリーパラメーターが正しくありません。']],
		['控制台接口未启用', ['The console API is disabled.', '本体の API は無効です。']],
		['代理配置未启用', ['Proxy settings are disabled.', 'プロキシ設定は無効です。']],
		['代理测试失败', ['Proxy test failed.', 'プロキシのテストに失敗しました。']],
		['分项代理配置无效', ['Invalid per-task proxy settings.', '用途別プロキシの設定が無効です。']],
		['代理配置格式不正确', ['Invalid proxy settings format.', 'プロキシ設定の形式が正しくありません。']],
		['无法写入代理配置', ['Could not save proxy settings.', 'プロキシ設定を保存できません。']],
		['代理或目标返回了无效的 HTTP 响应', ['The proxy or destination returned an invalid HTTP response.', 'プロキシまたは接続先から無効な HTTP 応答が返されました。']],
		['不支持的代理用途', ['Unsupported proxy task.', 'このプロキシの用途には対応していません。']],
		['已保存的代理账号无法解密，请重新填写密码', ['Cannot decrypt the saved proxy credentials. Enter the password again.', '保存したプロキシの認証情報を復号できません。パスワードを再入力してください。']],
		['已保存的代理账号无法解密，请在设置页重新填写密码', ['Cannot decrypt the saved proxy credentials. Enter the password again in Settings.', '保存したプロキシの認証情報を復号できません。設定でパスワードを再入力してください。']],
		['未检测到可用的本机代理，请检查监听端口和服务状态', ['No local proxy available. Check the listening port and service status.', '利用可能なローカルプロキシがありません。待受ポートとサービスの状態を確認してください。']],
		['该项要求使用代理，请先配置可用的代理', ['This task requires a proxy. Configure a working proxy first.', 'この用途にはプロキシが必要です。利用可能なプロキシを先に設定してください。']],
		['连接测试失败，请检查代理或目标站点', ['Connection test failed. Check the proxy or destination.', '接続テストに失敗しました。プロキシまたは接続先を確認してください。']],
		['请填写代理服务器地址', ['Enter the proxy server address.', 'プロキシサーバーのアドレスを入力してください。']],
		['代理服务器地址只填主机名或 IP，不要带 http:// 或路径', ['Enter only a hostname or IP address, without http:// or a path.', 'http:// やパスを除き、ホスト名または IP アドレスのみを入力してください。']],
		['代理服务器地址格式不正确', ['Invalid proxy server address.', 'プロキシサーバーのアドレスが正しくありません。']],
		['代理端口必须是数字', ['The proxy port must be a number.', 'プロキシポートは数値で入力してください。']],
		['代理端口必须在 1–65535 之间', ['The proxy port must be between 1 and 65535.', 'プロキシポートは 1～65535 の範囲で入力してください。']],
		['代理用户名或密码包含控制字符', ['Remove control characters from the proxy username or password.', 'プロキシのユーザー名またはパスワードから制御文字を削除してください。']],
		['读取网络活动失败，请检查服务日志', ['Cannot read network activity. Check the service log.', 'ネットワークアクティビティを取得できません。サービスログを確認してください。']],
		['读取插件仓库失败，请检查服务日志', ['Cannot read the repository. Check the service log.', 'リポジトリを読み込めません。サービスログを確認してください。']],
		['活动历史未启用', ['Activity history is disabled.', 'アクティビティ履歴は無効です。']],
		['备份功能未启用', ['Backups are disabled.', 'バックアップ機能は無効です。']],
		['通知功能未启用', ['Notifications are disabled.', '通知機能は無効です。']],
		['更新服务未启用', ['Update service is disabled.', '更新サービスは無効です。']],
		['插件更新检查未启用', ['Plugin update checks are disabled.', 'プラグインの更新確認は無効です。']],
		['用户手册宿主更新未启用', ['User guide host updates are disabled.', 'ユーザーズガイドのホスト更新は無効です。']],
		['文件名只能包含字母、数字、点、下划线和连字符，且以 .elf 或 .bin 结尾', ['Use only letters, numbers, dots, underscores or hyphens and end with .elf or .bin.', 'ファイル名は英数字、ピリオド、アンダースコア、ハイフンのみで、末尾は .elf または .bin にしてください。']],
		['上传中断，请重试', ['Upload interrupted. Try again.', 'アップロードが中断されました。再試行してください。']],
		['文件为空', ['The file is empty.', 'ファイルが空です。']],
		['文件内容为空', ['The file is empty.', 'ファイルが空です。']],
		['同名文件已存在，可勾选「替换同名文件」或先删除原文件', ['That file already exists. Choose to replace it or delete it first.', '同名ファイルが存在します。上書きを選択するか先に削除してください。']],
		['仓库中没有这个文件', ['File not found in the repository.', 'このファイルはリポジトリにありません。']],
		['插件名称不能为空', ['Enter a plugin name.', 'プラグイン名を入力してください。']],
		['插件更新计划无效', ['Invalid plugin update schedule.', 'プラグイン更新のスケジュールが無効です。']],
		['请选择要自动同步的本地插件', ['Select local plugins to sync automatically.', '自動同期するローカルプラグインを選択してください。']],
		['请先启用插件更新计划', ['Enable the plugin update schedule first.', '先にプラグイン更新のスケジュールを有効にしてください。']],
		['插件更新任务正在运行', ['A plugin update task is running.', 'プラグインの更新タスクを実行中です。']],
		['无法保存插件更新计划', ['Could not save the plugin update schedule.', 'プラグイン更新のスケジュールを保存できません。']],
		['无法读取插件更新计划', ['Could not load the plugin update schedule.', 'プラグイン更新のスケジュールを読み込めません。']],
		['备份文件为空', ['The backup file is empty.', 'バックアップファイルが空です。']],
		['有传输、解压或复制任务在进行，完成后再恢复', ['Wait for transfers, extractions and copies to finish before restoring.', '転送、展開、コピーの完了後に復元してください。']],
		['只读检查模式禁止修改或恢复访问策略', ['Read-only checks mode prevents editing or restoring access policies.', '「読み取り専用チェック」ではアクセスポリシーの変更や復元はできません。']],
		['请输入可用的 PS5 地址，不能使用路由器或保留地址', ['Enter a usable PS5 address. Router and reserved addresses are invalid.', 'PS5 の有効なアドレスを入力してください。ルーターや予約済みのアドレスは使えません。']],
		['上游 DNS 必须是 IPv4 地址', ['Upstream DNS requires an IPv4 address.', '上流 DNS には IPv4 アドレスが必要です。']],
		['上游 DNS 不能是回环、未指定、组播、广播、链路本地或保留地址', ['Upstream DNS cannot use a loopback, unspecified, multicast, broadcast, link-local or reserved address.', '上流 DNS にはループバック、未指定、マルチキャスト、ブロードキャスト、リンクローカル、予約済みのアドレスは使えません。']],
		['白名单条目必须是文本', ['Allowlist entries must be text.', '許可リストの項目には文字列を指定してください。']],
		['配置只能包含 domains、networks、upstream_dns 三项', ['Only domains, networks and upstream_dns are allowed.', '設定できるのは domains、networks、upstream_dns の 3 項目のみです。']],
		['域名 白名单最多 200 项', ['Allow up to 200 domains.', '許可リストのドメインは 200 件までです。']],
		['IPv4 / CIDR 白名单最多 200 项', ['Allow up to 200 IPv4 addresses or networks.', 'IPv4 アドレスまたはネットワークは 200 件までです。']],
		['没有可回退的上一版配置', ['No previous configuration to restore.', '復元できる以前の設定はありません。']],
		['请选择要放行的条目', ['Select the entries to allow.', '許可する項目を選択してください。']],
		['一次最多放行 200 项', ['Allow up to 200 entries at a time.', '一度に許可できるのは 200 件までです。']],
		['配置已变化或有未提交的修改，请刷新后重试', ['Settings changed or edits are pending. Refresh and try again.', '設定変更または未確定の編集があります。更新して再度お試しください。']],
		['没有其他可恢复配置', ['No other settings to restore.', '復元できる別の設定はありません。']],
		['非网关模式需要手动确认恢复', ['Outside gateway mode, confirm recovery manually.', 'ゲートウェイモード以外では復元の手動確認が必要です。']],
		['没有其他已验证的网络配置可恢复', ['No other verified network settings to restore.', '復元できる別の検証済みネットワーク設定はありません。']],
		['配置已更改，请重新读取', ['Settings changed. Reload them.', '設定が変更されました。再読み込みしてください。']],
		['网络配置检查失败，请确认 LAN 地址、服务及配置状态', ['Network check failed. Check the LAN address, services and configuration.', 'ネットワーク設定の確認に失敗しました。LAN アドレス、サービス、設定の状態を確認してください。']],
		['网关初始化失败', ['Gateway initialization failed.', 'ゲートウェイの初期化に失敗しました。']],
		['网关控制未指定 PS5 地址，访问限制已停用。', ['No PS5 address specified. Gateway access restrictions are off.', 'PS5 アドレスが未指定のためアクセス制限は無効です。']],
		['网关控制至少需要启用一项功能。', ['Enable at least one gateway feature.', 'ゲートウェイ機能を 1 つ以上有効にしてください。']],
		['策略 DNS 不可用，不能安装重定向', ['Policy DNS is unavailable. Cannot install redirects.', 'ポリシー DNS が利用できないため、リダイレクトを設定できません。']],
		['已存在其他程序的 ps5guard 表，拒绝覆盖', ['Another program owns ps5guard. Its table was left unchanged.', '他のプログラムが使用中の ps5guard テーブルは上書きできません。']],
		['当前未启用策略 DNS', ['Policy DNS is disabled.', 'ポリシー DNS は無効です。']],
		['策略 DNS 未启动，请检查 TCP 和 UDP 端口占用', ['Policy DNS failed to start. Check TCP and UDP port usage.', 'ポリシー DNS が起動していません。TCP と UDP のポート使用状況を確認してください。']],
		['策略 DNS 的 TCP 或 UDP 本地应答异常', ['Local policy DNS failed its TCP or UDP response check.', 'ポリシー DNS の TCP または UDP のローカル応答に異常があります。']],
		['当前未启用网关控制', ['Gateway control is disabled.', 'ゲートウェイ制御は無効です。']],
		['策略 DNS 未启用，请在网络诊断中核对本机转发计数', ['Policy DNS is off. Check local forwarding counters in Network diagnostics.', 'ポリシー DNS は無効です。「ネットワーク診断」で本機の転送カウンターを確認してください。']]
	]);
	const patterns = [
		[/^策略 DNS (\d+) 启动失败，请检查 TCP 和 UDP 占用或更换端口（([\w.]+)）$/, 'Policy DNS failed to start on port @1 (@2). Check TCP and UDP usage or change the port.', 'ポート @1 でポリシー DNS を起動できません（@2）。TCP と UDP の使用状況を確認するかポートを変更してください。'],
		[/^PS5 地址与当前局域网 ([\d./]+) 不匹配，访问限制已停用。请检查「网络与端口」。$/, 'The PS5 address is outside LAN @1. Restrictions are off. Check Network and ports.', 'PS5 アドレスが LAN @1 と一致しないため、制限は無効です。「ネットワークとポート」を確認してください。'],
		[/^文件超过 (.+) 上限$/, 'File exceeds the limit of @1.', 'ファイルが上限 @1 を超えています。'],
		[/^备份文件超过 (\d+) MB 上限$/, 'Backup exceeds the @1 MB limit.', 'バックアップが上限 @1 MB を超えています。'],
		[/^域名不合法：(.+)（不能包含空格或不可见字符）$/, 'Invalid domain @1. Remove spaces or invisible characters.', '無効なドメイン @1。空白や不可視文字は使えません。'],
		[/^域名不合法：(.+)$/, 'Invalid domain · @1', '無効なドメイン · @1'],
		[/^国际化域名不合法：(.+)$/, 'Invalid internationalized domain · @1', '無効な国際化ドメイン名 · @1'],
		[/^域名过长：(.+)$/, 'Domain too long · @1', 'ドメイン名が長すぎます · @1'],
		[/^不是合法的 IPv4 地址或 CIDR：(.+)$/, 'Invalid IPv4 address or CIDR block · @1', '無効な IPv4 アドレスまたは CIDR · @1'],
		[/^([\d.]+) 是 IP 地址，请填到「允许的 IPv4 \/ CIDR」$/, 'Enter @1 in the IPv4 allowlist.', '@1 は IPv4 許可リストに入力してください。'],
		[/^应用失败：(.+)。已尝试恢复上一份策略，请查看概览状态。$/, 'Could not apply settings · @1. Recovery attempted. Check Overview.', '適用失敗 · @1。前のポリシーの復元を試みました。「概要」で確認してください。']
	];

	function pick(en, ja) { return locale.lang === 'ja' ? ja : en; }
	function match(text, table) {
		for (const [pattern, en, ja] of table) {
			const parts = pattern.exec(text);
			if (parts) return pick(en, ja).replace(/@(\d)/g, (_, i) => parts[i]);
		}
		return text;
	}
	function message(text) {
		if (typeof text !== 'string' || !['en', 'ja'].includes(locale.lang)) return text;
		const suffix = '。旧规则清理失败，请核对 ps5guard';
		const failure = '网关初始化失败：';
		const base = text.endsWith(suffix) ? text.slice(0, -suffix.length) : text;
		const reason = base.startsWith(failure) ? base.slice(failure.length) : base;
		const translated = messages.has(reason) ? pick(...messages.get(reason)) : match(reason, patterns);
		if (base === reason && reason === translated) return text;
		const prefix = base === reason ? '' : pick('Gateway initialization failed · ', 'ゲートウェイ初期化失敗 · ');
		return prefix + translated + (text === base ? '' :
			pick(' Old rules could not be removed. Check ps5guard.', '旧ルールの削除に失敗しました。ps5guard を確認してください。'));
	}

	const titles = new Map([
		['dns', ['DNS redirection', 'DNS リダイレクト']],
		['certificates', ['Certificates and user guide', '証明書とユーザーズガイド']],
		['repo', ['Plugin repository', 'プラグインリポジトリ']],
		['gateway', ['Gateway', 'ゲートウェイ']],
		['upstream', ['Upstream DNS', '上流 DNS']],
		['conntrack', ['conntrack', 'conntrack']],
		['ps5', ['PS5 traffic seen by this router', '本機で確認した PS5 の通信']],
		['ipv6', ['IPv6 bypass risk', 'IPv6 による迂回のリスク']],
		['components', ['Optional components', 'オプションのコンポーネント']],
		['resources', ['Resources and services', 'リソースとサービス']]
	]);

	const checks = new Map([
		['管理页证书文件读不到', ['Cannot read the admin certificate.', '管理画面の証明書を読み込めません。']],
		['管理页证书已过期', ['Admin certificate expired.', '管理画面の証明書は期限切れです。']],
		['用户手册证书已过期', ['User guide certificate expired.', 'ユーザーズガイドの証明書は期限切れです。']],
		['检查用户手册服务 ps5-manage-host 是否在运行', ['Check that ps5-manage-host is running.', 'ps5-manage-host の稼働状態を確認してください。']],
		['检查插件仓库服务 ps5-manage-repo 是否在运行', ['Check that ps5-manage-repo is running.', 'ps5-manage-repo の稼働状態を確認してください。']],
		['在插件仓库里重新上传或删除这些条目', ['Re-upload or delete these entries in the repository.', 'リポジトリで該当項目を再アップロードするか削除してください。']],
		['IPv4 转发没有开启', ['IPv4 forwarding is off.', 'IPv4 転送は無効です。']],
		['读不到 IPv4 转发状态', ['Cannot check IPv4 forwarding.', 'IPv4 転送の状態を確認できません。']],
		['ps5guard 规则表不存在', ['Missing ps5guard table.', 'ps5guard テーブルがありません。']],
		['转发已开启', ['Forwarding is on.', '転送は有効です。']],
		['规则表 ps5guard 已加载', ['ps5guard table loaded.', 'ps5guard テーブルは読み込み済みです。']],
		['查看「设置 → 运行日志」里的网关错误；网卡不对时在「网络与端口」指定 LAN 设备后应用。', ['Check gateway errors in the service log. If the interface is wrong, select the LAN device in Network and ports and apply.', 'サービスログのゲートウェイエラーを確認してください。インターフェースが違う場合は「ネットワークとポート」で LAN デバイスを指定して適用してください。']],
		['没有配置上游 DNS', ['No upstream DNS configured.', '上流 DNS が未設定です。']],
		['换一个上游 DNS 试试', ['Try another upstream DNS server.', '別の上流 DNS をお試しください。']],
		['在「访问策略」里换一个上游 DNS（家庭路由器或公共 DNS），并确认本机能访问它。', ['Choose another upstream DNS server in Access policy and check that this router can reach it.', '「アクセスポリシー」で別の上流 DNS を選択し、本機から接続できることを確認してください。']],
		['没有 conntrack 命令', ['The conntrack command is missing.', 'conntrack コマンドがありません。']],
		['安装：opkg install conntrack（「网络活动」和下面的 PS5 指向检查依赖它）', ['Run opkg install conntrack for Network activity and PS5 routing checks.', 'ネットワークアクティビティと PS5 の経路確認には opkg install conntrack を実行してください。']],
		['conntrack 读不到连接表（需要 root 与 nf_conntrack 模块）', ['Cannot read connections. conntrack requires root and the nf_conntrack module.', '接続テーブルを読み込めません。conntrack には root 権限と nf_conntrack モジュールが必要です。']],
		['确认服务以 root 运行', ['Check that the service runs as root.', 'サービスが root 権限で動作していることを確認してください。']],
		['（conntrack 不可用，无法判断网关）', ['Cannot verify the gateway because conntrack is unavailable.', 'conntrack が使えないため、ゲートウェイを確認できません。']],
		['PS5 可能没开机或处于待机；开机后再检查。一直如此时按概览「PS5 网络设置」核对。', ['Turn on the PS5 and check again. If this persists, verify its network settings in Overview.', 'PS5 の電源を入れて再確認してください。改善しない場合は「概要」で PS5 のネットワーク設定を確認してください。']],
		['本机已开启 IPv6 转发', ['IPv6 forwarding is on here.', '本機の IPv6 転送は有効です。']],
		['本机存在 IPv6 默认路由', ['This router has an IPv6 default route.', '本機に IPv6 のデフォルトルートがあります。']],
		['请核对主路由的 RA 通告和设备级 IPv6 设置。', ['Check router advertisements (RA) on the main router and IPv6 settings on the device.', 'メインルーターのルーター広告（RA）と端末の IPv6 設定を確認してください。']],
		['无法完整读取本机 IPv6 状态。其他网关路径未验证。', ['Some local IPv6 data is unavailable. Other gateway paths are unverified.', '本機の IPv6 状態を一部取得できません。他のゲートウェイの経路は未確認です。']],
		['本机未见 IPv6 转发或默认路由。其他网关路径未验证。', ['No local IPv6 forwarding or default route detected. Other gateway paths are unverified.', '本機で IPv6 転送やデフォルトルートは検出されませんでした。他のゲートウェイの経路は未確認です。']],
		['解压引擎可用', ['Archive support available', 'アーカイブ展開機能あり']],
		['解压引擎未安装', ['Archive support missing', 'アーカイブ展開機能なし']],
		['unrar 引擎可用', ['unrar available', 'unrar あり']],
		['unrar 引擎未安装', ['unrar missing', 'unrar なし']],
		['SMB可用', ['SMB available', 'SMB あり']],
		['SMB未安装', ['SMB missing', 'SMB なし']],
		['解压引擎：需要 libarchive', ['Archives require libarchive.', 'アーカイブの展開には libarchive が必要です。']],
		['unrar 引擎：需要 libunrar、rclone 和 fuse3', ['unrar requires libunrar, rclone and fuse3.', 'unrar には libunrar、rclone、fuse3 が必要です。']],
		['SMB：需要适用于本机的 Python smbc 模块', ['SMB requires a compatible Python smbc module.', 'SMB には本機に対応する Python smbc モジュールが必要です。']],
		['代理未设置', ['No proxy configured', 'プロキシ未設定']],
		['读不到数据目录剩余空间', ['Cannot check free space.', 'データ領域の空き容量を取得できません。']],
		['日志目录可写', ['Log directory writable', 'ログディレクトリ書き込み可']],
		['日志目录不可写', ['Log directory not writable', 'ログディレクトリ書き込み不可']],
		['读不到系统服务状态', ['Cannot read service status.', 'サービス状態を取得できません。']],
		['用 /etc/init.d/<服务名> status 与 logread 查看原因', ['Check /etc/init.d/<service> status and logread.', '/etc/init.d/<サービス名> status と logread で原因を確認してください。']],
		['数据目录剩余空间不足 200 MB：清理旧的升级备份（<data>/updates/backups）或扩容', ['Less than 200 MB free. Clear old update backups or add storage.', '空き容量が 200 MB 未満です。古い更新バックアップを整理するか容量を増やしてください。']]
	]);

	const fields = [
		[/^检查超时（超过 ([\d.]+) 秒没有结果）$/, 'Check timed out after @1 s.', '確認が @1 秒でタイムアウトしました。'],
		[/^检查出错：(.+)$/, 'Check failed · @1', '確認失敗 · @1'],
		[/^(\d+) 个内置域名都解析到本机 ([\d.]+)$/, 'All @1 built-in domains resolve to @2.', '内蔵ドメイン @1 件はすべて @2 に解決されました。'],
		[/^确认管理服务在运行，(\d+) 端口没有被 dnsmasq、mDNS 等占用。$/, 'Check that the admin service is running and that dnsmasq, mDNS or another service is not using port @1.', '管理サービスの稼働状態と、dnsmasq や mDNS などによるポート @1 の使用状況を確認してください。'],
		[/^([\w.-]+)（无应答：(\w+)）$/, '@1 · No reply (@2)', '@1 · 応答なし（@2）'],
		[/^([\w.-]+)（应答 空）$/, '@1 · Empty reply', '@1 · 空の応答'],
		[/^([\w.-]+)（应答 ([\d., ]+)）$/, '@1 · Reply @2', '@1 · 応答 @2'],
		[/^用户手册证书不含 ([\w.-]+)$/, 'User guide certificate does not cover @1.', 'ユーザーズガイドの証明書に @1 が含まれません。'],
		[/^用户手册证书 (\d+) 天后到期$/, 'User guide certificate expires in @1 days.', 'ユーザーズガイドの証明書はあと @1 日で期限切れです。'],
		[/^管理页证书 (\d+) 天后到期$/, 'Admin certificate expires in @1 days.', '管理画面の証明書はあと @1 日で期限切れです。'],
		[/^用户手册站点（(\d+) 端口）连不上：(\w+)$/, 'Cannot reach the user guide on port @1 (@2).', 'ユーザーズガイドのポート @1 に接続できません（@2）。'],
		[/^备份并移走 (.+\.crt) 与 ([\w.-]+\.key) 后运行 (\/etc\/init\.d\/ps5-manage(?:-host)? restart) 重新签发$/, 'Back up and move @1 and @2, then run @3 to reissue.', '@1 と @2 をバックアップして移動し、@3 で再発行してください。'],
		[/^(http:\/\/[\d.:]+\/repo\.json) 读不到：(\w+)$/, 'Cannot read @1 (@2).', '@1 を読み込めません（@2）。'],
		[/^(http:\/\/[\d.:]+\/repo\.json) 正常，(\d+) 个条目$/, '@1 is available · @2 entries', '@1 正常 · @2 件'],
		[/^(\d+) 个条目，其中 (\d+) 个缺文件：(.+)$/, '@1 entries, @2 missing files · @3', '@1 件中 @2 件のファイルがありません · @3'],
		[/^网卡 ([\w.:-]+) 不存在$/, 'Interface @1 not found.', 'インターフェース @1 がありません。'],
		[/^网卡 ([\w.:-]+) 不持有本机地址 ([\d.]+)$/, 'Interface @1 does not have address @2.', 'インターフェース @1 に @2 が設定されていません。'],
		[/^网卡 ([\w.:-]+)$/, 'Interface @1', 'インターフェース @1'],
		[/^上游 ([\d.]+) 没有应答：(\w+)$/, 'No reply from @1 (@2).', '上流 @1 から応答がありません（@2）。'],
		[/^上游 ([\d.]+) 有应答但没有地址$/, '@1 replied without an address.', '上流 @1 の応答にアドレスがありません。'],
		[/^上游 ([\d.]+) 应答正常$/, '@1 responded normally.', '上流 @1 は正常に応答しています。'],
		[/^可用，当前 (\d+) 条连接$/, 'Available · @1 connections', '利用可能 · 接続 @1 件'],
		[/^([\d.]+)：本机见到 DNS 和连接记录，其他出口未验证$/, '@1 · DNS and connections seen here. Other routes are unverified.', '@1 · 本機で DNS と接続を確認。他の経路は未確認です。'],
		[/^([\d.]+)：DNS 指向本机$/, '@1 · DNS points to this router.', '@1 · DNS は本機を参照しています。'],
		[/^([\d.]+)：DNS 指向本机，但没看到经过本机的出网连接$/, '@1 · DNS points here but no outbound connection was seen.', '@1 · DNS は本機を参照していますが、本機経由の外部接続は未確認です。'],
		[/^([\d.]+)：有经过本机的连接，但最近没有 DNS 查询$/, '@1 · Connections seen here but no recent DNS queries.', '@1 · 本機経由の接続がありますが、最近の DNS 問い合わせはありません。'],
		[/^([\d.]+)：最近没有看到它的 DNS 查询和连接$/, '@1 · No recent DNS queries or connections seen.', '@1 · 最近の DNS 問い合わせや接続は確認されていません。'],
		[/^PS5 的默认网关可能没指向本机：设置 → 网络 → 设定互联网连接 → 高级设置，默认网关填 ([\d.]+)。$/, 'In the PS5 advanced Internet connection settings, check that the default gateway is @1.', 'PS5 のインターネット接続の詳細設定でデフォルトゲートウェイが @1 か確認してください。'],
		[/^PS5 的主 DNS 可能没指向本机：高级设置里主 DNS 填 ([\d.]+)，次 DNS 留空。$/, 'In the PS5 advanced settings, set primary DNS to @1 and leave secondary DNS blank.', 'PS5 の詳細設定でプライマリー DNS を @1 に設定し、セカンダリー DNS は空欄にしてください。'],
		[/^代理配置不可用：(.+)$/, 'Proxy unavailable · @1', 'プロキシ設定を利用できません · @1'],
		[/^代理 (.+)$/, 'Proxy · @1', 'プロキシ · @1'],
		[/^数据目录剩余 ([\d.]+) GB$/, '@1 GB free in the data directory', 'データ領域の空き容量 @1 GB'],
		[/^检查 (\/.+) 的权限$/, 'Check permissions for @1.', '@1 の権限を確認してください。'],
		[/^服务未运行：(.+)$/, 'Services not running · @1', '停止中のサービス · @1'],
		[/^(\d+) 个系统服务运行中$/, '@1 system services running', 'システムサービス @1 件が稼働中']
	];

	function clause(text) {
		if (checks.has(text)) return pick(...checks.get(text));
		if (text.startsWith('网关错误：'))
			return pick('Gateway error · ', 'ゲートウェイエラー · ') + message(text.slice('网关错误：'.length));
		return match(message(text), fields);
	}

	function diagnostic(text, id, fix) {
		if (!text || typeof text !== 'string') return text;
		// Some older results describe the upstream installation. Offer router-specific advice.
		if (fix && /systemctl|apt install|install\.sh/.test(text)) {
			if (id === 'conntrack') text = '安装：opkg install conntrack（「网络活动」和下面的 PS5 指向检查依赖它）';
			if (id === 'resources') text = text.replace(/用 systemctl[^；]+/, '用 /etc/init.d/<服务名> status 与 logread 查看原因');
			if (id === 'components') return locale.lang === 'zh' ? '检查 OpenWrt 的解压引擎和 Python SMB 支持。' :
				pick('Check OpenWrt archive and Python SMB support.', 'OpenWrt のアーカイブ展開機能と Python SMB 対応を確認してください。');
			if (id === 'certificates') return locale.lang === 'zh' ? '检查证书和私钥，然后从 LuCI 启动项重启对应服务。' :
				pick('Check the certificate and key and restart the service in LuCI.', '証明書と鍵を確認し、LuCI で該当サービスを再起動してください。');
		}
		if (!['en', 'ja'].includes(locale.lang)) return text;
		const whole = clause(text);
		if (text !== whole) return whole;
		let prefix = '', suffix = '';
		const ipv6Note = '。IPv4 策略不覆盖 IPv6，尚未确认 PS5 的实际路径。';
		if (id === 'ipv6' && text.endsWith(ipv6Note)) {
			text = text.slice(0, -ipv6Note.length);
			suffix = pick(' IPv4 policies do not cover IPv6. The actual PS5 route is unverified.', 'IPv4 ポリシーは IPv6 には適用されません。PS5 の実際の経路は未確認です。');
		}
		if (id === 'dns' && text.startsWith('内置域名没有解析到本机：')) {
			text = text.slice('内置域名没有解析到本机：'.length);
			prefix = pick('Built-in domains not resolving locally · ', '本機に解決されなかった内蔵ドメイン · ');
		}
		const separator = !fix && ['gateway', 'components', 'resources'].includes(id) && !text.includes('；') ? '，' : '；';
		const pieces = text.split(separator);
		const translated = pieces.map(clause);
		if (pieces.every((part, i) => translated[i] === part)) return prefix + text + suffix;
		return prefix + translated.join(' · ') + suffix;
	}

	locale.message = message;
	locale.check = function (item) {
		const result = { ...item };
		if (!titles.has(result.id)) return result;
		if (['en', 'ja'].includes(locale.lang)) result.title = pick(...titles.get(result.id));
		result.detail = diagnostic(item.detail, item.id, false);
		result.fix = diagnostic(item.fix, item.id, true);
		return result;
	};
})(window.PS5Locale);
