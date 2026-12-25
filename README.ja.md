<div align="center">

<img src="docs/icon/icon.png" alt="ps5-manager-on-openwrt" width="160" />

# PS5 Manage for OpenWrt / LuCI

[简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md)

OpenWrt 向けの [PS5 Manage](https://github.com/wujiezero/ps5-manage) クライアント

[![License](https://img.shields.io/github/license/J0811/ps5-manager-on-openwrt?style=flat-square&color=brightgreen)](LICENSE)
[![Release](https://img.shields.io/github/v/release/J0811/ps5-manager-on-openwrt?style=flat-square&include_prereleases)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![Downloads](https://img.shields.io/github/downloads/J0811/ps5-manager-on-openwrt/total?style=flat-square)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-24.10.x-00B5E2?style=flat-square&logo=openwrt&logoColor=white)](https://openwrt.org/)

</div>

## はじめに

LuCI から PS5、NAS、セーブデータ、アクセス制御を管理できます。**ps5-manage-full 0.3.2-r1** は LuCI 画面、ローカル API ブリッジ、[wujiezero/ps5-manage v1.19.1](https://github.com/wujiezero/ps5-manage/tree/v1.19.1) を 1 つにまとめた OpenWrt パッケージです。上流とは独立して開発しています。第三者のコンポーネントについては [NOTICE.md](NOTICE.md) を参照してください。

## ビルドとインストール

対象は opkg、fw4、Lua 互換機能付き LuCI を使用する OpenWrt 24.10.x です。対象のフィードに Python 3.11 以降、`python3-cryptography`、SQLite、OpenSSL、`nftables` があることを確認し、Python、ログ、リポジトリ用の空き容量を確保してください。

**テスト用 IPK のダウンロード**。[Releases](https://github.com/J0811/ps5-manager-on-openwrt/releases) で最新の **Pre-release** を開き、**Assets** から IPK を 1 つダウンロードしてください。ファイル名の `arm64-` と `x86_64-` はビルド環境を示します。どちらも `Architecture: all` で、バックエンドと LuCI が含まれます。同じリリースの `SHA256SUMS` でファイルを検証できます。

プレリリースの自動公開は `beta` へのプッシュ時に限ります。[GitHub Actions](https://github.com/J0811/ps5-manager-on-openwrt/actions/workflows/build-ipk.yml?query=branch%3Abeta) で両方の IPK のビルドと検証に成功し、OpenWrt 24.10.5 と 24.10.8 を x86_64 と ARM64 で実行する計 4 通りの QEMU テストにすべて合格すると公開されます。他のバージョンのテスト範囲は[ビルドガイド](docs/BUILD.ja.md#luci-互換性テスト)を参照してください。

**ローカルビルド**。macOS または Linux で Python 3.9 以降を用意し、プロジェクトのルートから実行します。準備済みのソースアーカイブならオフラインでビルドできます。Git から取得した場合は初回のダウンロードに Git、curl、pip も必要です。SDK やフィードの詳細は[ビルドガイド](docs/BUILD.ja.md)にあります。

```sh
./build-ipk.sh
```

ダウンロードした IPK またはローカルで生成した `out/ps5-manage-full_0.3.2-r1_all.ipk` をルーターにコピーし、`/tmp/ps5-manage-full.ipk` として保存します。以降のコマンドはルーター上で root として実行します。

### 旧版から更新する場合の準備

新規インストールの場合は[パッケージのインストール](#パッケージのインストール)に進んでください。更新する場合は、まず `/etc/config/ps5-manage`、`/etc/ps5-manage/`、`/srv/ps5-manage/` をバックアップします。`ps5-manage-full` とその設定は残してください。ファイルの競合を防ぐため、旧版の単体 LuCI パッケージがインストールされている場合に限り、先にそのパッケージを削除します。

```sh
if opkg list-installed | grep -q '^luci-app-ps5-manage '; then
    opkg remove luci-app-ps5-manage
fi
```

### パッケージのインストール

```sh
opkg update
opkg install /tmp/ps5-manage-full.ipk
```

LuCI の **サービス → PS5 Manage → 网络与端口** を開きます。ルーターのアドレス、サブネット、デバイスが空欄の場合、論理インターフェース `lan` の値を自動取得します。既定ポートは管理画面 8443、DNS 5353、リポジトリ 8080、ガイド 9443 です。

### ネットワークモードの選択

**PS5 主机** で LAN 内の管理用アドレスを手動で追加できます。本体を追加してもゲートウェイの設定は変わりません。**网络与端口 → 网络模式** で本機の役割を選択します。

| モード | 用途 | 対象 IPv4 アドレス（`ps5_ip`） |
|---|---|---|
| 仅管理 `management` | 新規インストール時の既定値。別のゲートウェイや OpenClash が通信を制御する場合に適しています | この項目は無視されます |
| 只读检查 `observe` | 能動的なスキャンを行わず、本機の設定の競合を調べます。アクセス制御の変更とロールバック、設定バックアップの復元はできません | 任意。指定すると、必要に応じて本機の `conntrack` を参照し、対象の PS5 から LAN 外への IPv4 接続数を集計します |
| 网关控制 `gateway` | 本機でポリシー用 DNS、ユーザーズガイドへの転送、IPv4 通信の制御を有効にします | 必須。先に PS5 の DHCP リースを固定し、**访问策略** で許可リストを設定してください |

管理と読み取り専用の両モードでは、ポリシー用 DNS の起動とゲートウェイルールの追加を行いません。管理モードではアクセス制御の設定を事前に保存したり、以前の設定に戻したりできます。ゲートウェイ制御に切り替えると設定が反映されます。

読み取り専用モードでは **概览** で本機から見える接続数を確認できます。接続数がゼロでも、PS5 がオフラインとは限りません。本機の記録だけでは、PS5 が使用するゲートウェイや、別のゲートウェイでのルールの適用状況は判定できません。

**更新後はモードを確認してください。** 旧設定に `network_mode` がない場合、`ps5_ip` が設定済みならゲートウェイ制御を継続し、空欄なら管理モードを使用します。ゲートウェイ制御の対象は指定した PS5 から本機を経由する IPv4 通信です。許可リストにない LAN 外の宛先への通信は遮断されます。IPv6 は別途管理してください。

## ログインと更新

LuCI は既存のセッションとローカルの Unix ソケットを使います。管理画面 `https://<LAN-IP>:8443/` に直接アクセスするときは別のパスワードが必要です。新規インストールでは初回起動時に自己署名証明書とランダムなパスワードを生成します。root で初期パスワードを確認できます。

```sh
cat /etc/ps5-manage/data/initial-password
```

**设置与自检 → 管理密码** で変更すると初期パスワードのファイルは削除されます。更新時は既存のパスワードを引き継ぎます。旧版の共通パスワードは速やかに変更してください。

0.1 から更新した場合は UCI に残ったサンプルアドレスを消し、上流 DNS を確認してから、旧 iptables ルールを取り除くため都合の良い時にルーターを再起動してください。

## 主な機能

- 概要画面で procd サービス、バックアップ、バージョンを確認できます。
- **高级功能** では PS5 がオフラインでも NAS を操作できます。ゲームライブラリのスキャン、セーブの手動・自動バックアップ、世代管理、復元に対応します。WebDAV と FTP に対応し、SMB には Python の `smbc` が必要です。バックアップには書き込み可能な NAS と接続できる PS5 が必要です。
- **设置与自检** から通知、設定バックアップ、外部接続用の HTTP または SOCKS5 プロキシを設定できます。PS5 や NAS には直接接続します。`ps5-manage-full` を更新すると、サーバー、ガイド、LuCI 画面がまとめて更新されます。
- アクセス制御、期間を指定した履歴の CSV 出力、診断ログのテキスト出力、リポジトリの更新確認、ファイル単位のロールバックができます。

接続できない場合は **设置与自检 → 本地环境诊断** を開いてください。バックエンドが停止していても、ファームウェア、LuCI の実行環境、サービスの状態を確認できます。ローカルのバックエンドと API ブリッジの診断結果を比較し、E101～E108 の案内に従ってください。`logread | grep -F 'ps5-manage LuCI'` でブリッジのエラーと発生箇所を確認できます。

同じ画面で、本機の OpenClash の動作状況、Fake-IP と DNS 転送の設定、ポートの競合、ファイアウォールの構成要素、PS5 ルール、カーネルの IPv6 対応を確認できます。**导出脱敏报告** を選ぶと、ブラウザー内で `ps5-manage-diagnostics.json` を生成します。バージョン、構成要素、診断結果のみを記録し、アドレス、アカウント、鍵、設定内容、ログは含めません。

バージョン間で負荷を比較するには、[性能の基準値の測定](docs/BUILD.ja.md#性能の基準値の測定)に従い、`scripts/benchmark-openwrt.py` で CPU、メモリ、ローカル API の応答時間を測定します。

ルーターの診断には `ps5-manage-doctor`、開発環境で上流タグを確認するには `./prepare.sh --check` を使用します。

## 上流への謝辞

バックエンド、元の Web UI、ペイロードプロトコルには [wujiezero/ps5-manage](https://github.com/wujiezero/ps5-manage) を使用しています。本リポジトリでは OpenWrt パッケージ、ネイティブ Lua LuCI ページ、API ブリッジ、ビルドスクリプト、ドキュメントを管理しています。

詳細は [NOTICE](NOTICE) を参照してください。

## ライセンス

本リポジトリの統合/パッケージコードは MIT。上流由来の部分は上流プロジェクトの
条件に従います。詳細は [LICENSE](LICENSE) を参照してください。

## 免責事項

本プロジェクトは、あなた自身の PS5 とあなた自身のネットワークを管理するための
ものです。ジェイルブレイク、ペイロード、ネットワークリダイレクトは、地域の法律、
保証、利用規約に違反する可能性があります。自己責任で使用してください。
作者は、いかなる損害、BAN、データ損失、法的結果についても責任を負いません。
