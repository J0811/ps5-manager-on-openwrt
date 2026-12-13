> [简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md)

# PS5 Manage for OpenWrt / LuCI（日本語）

[wujiezero/ps5-manage](https://github.com/wujiezero/ps5-manage) のための
OpenWrt ネイティブ LuCI ページとパッケージ層です。

OpenWrt ルーターを PS5 のネットワーク側ルーターとして使い、ポリシー DNS、
ゲートウェイ分離、ペイロードリポジトリ、PS5 のファイル/NAS/ゲームライブラリ/
チート/セーブ管理を、iframe ではなくネイティブな Lua LuCI ページで操作できます。

> 本プロジェクトは独立した統合/パッケージプロジェクトであり、上流の公式
> プロジェクトではありません。バックエンド、プロトコル、元の Web UI は上流に
> 由来します。詳細は [NOTICE](NOTICE) と上流リポジトリを参照してください。

---

## 機能

- **ネイティブ LuCI ページ**（Lua LuCI、iframe なし）：概要、ポリシー、
  アクティビティ、PS5 ホスト、リポジトリ、詳細ツール、設定。
- **API ブリッジ**：`/cgi-bin/luci/admin/services/ps5-manage/api`。
  LuCI ログインの背後で、JSON/バイナリ要求をローカルバックエンド
  `https://<router>:8443` に転送します。
- **PS5 ホスト**：スキャン、リポジトリ接続、ペイロードのインストール/停止、
  自動ロード、電源（起動/待機/ペアリング/シャットダウン）、アップグレード、
  プロファイル。
- **リポジトリ**：カタログ、上流ミラーの確認/適用/ロールバック、
  `.elf`/`.bin` のアップロード、編集、削除。
- **ポリシー**：ドメイン許可リスト、制御サブネット、上流 DNS、ロールバック。
- **アクティビティ**：DNS/サービスイベント、日別統計、Top ブロック、ログ。
- **詳細ツール**：PS5 ファイル、NAS 転送、ゲームライブラリ、チート、セーブ、
  PS5 アカウント。
- **設定**：セルフチェック、バックアップ/復元、サービス/ホスト更新、
  通知チャネル、管理者パスワード。

## アーキテクチャ

```
PS5 / LAN クライアント
      │  DNS :53（リダイレクト）/ HTTPS :443（DNAT）
      ▼
OpenWrt ルーター
  ├── ps5-manage-full   バックエンド：ポリシー DNS、ゲートウェイ、ホスト、リポジトリ
  └── luci-app-ps5-manage  ネイティブ LuCI ページ + /api ブリッジ
```

- `ps5-manage-full` はアーキテクチャ依存のバックエンドパッケージです。
- `luci-app-ps5-manage` は `Architecture: all`（Lua controller、view、JS、
  menu.d、ACL）です。
- LuCI ブリッジはルーター自身からバックエンドを呼ぶため、バックエンドの
  local-trust 経路を使い、LuCI 内で再ログインは不要です。

## 要件

- OpenWrt 24.10.x、**Lua LuCI**（`luci-base`、`luci-compat`）。
  例：`/usr/lib/lua/luci/controller` を使う BleachWrt / immortalwrt。
- `ps5-manage-full` の依存：`python3`、`python3-sqlite3`、`python3-openssl`、
  `nftables-nojson` または `iptables`、`conntrack`、`openssl-util`、`curl`、
  `python3-cryptography`。
- 同じ LAN 上にあり、ルーターから到達できる PS5。

## ビルド

詳細は [docs/BUILD.md](docs/BUILD.md) を参照してください。

### x86_64（テスト VM / x86 ルーター）

```sh
./sdk-container.sh create
./sdk-container.sh init
./sdk-container.sh build
ls -l out/*.ipk
```

出力：

- `out/ps5-manage-full_<ver>_x86_64.ipk`
- `out/luci-app-ps5-manage_<ver>_x86_64.ipk`（または下記の `_all` パッケージ）

### aarch64（N1 / armsr-armv8）

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
ls -l out/*.ipk
```

既定ターゲット：`openwrt/sdk:armsr-armv8-24.10.5`（`aarch64_cortex-a53`）。
サブターゲットが異なる場合：

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:<target>-<subtarget>-24.10.5 ./build-arm64.sh build
```

デバイスのパッケージアーキテクチャを確認：

```sh
opkg print-architecture
```

### LuCI パッケージのみ（`Architecture: all`）

```sh
./luci-app-ps5-manage/build-ipk.sh
ls -l out/luci-app-ps5-manage_*_all.ipk
```

## インストール

ルーター上で：

```sh
opkg install ps5-manage-full_*.ipk
opkg install luci-app-ps5-manage_*_all.ipk

/etc/init.d/ps5-manage enable
/etc/init.d/ps5-manage start
```

LuCI を開く：

- **サービス → PS5 Manage**
- バックエンド管理 UI：`https://<router>:8443/`（一時パスワード
  `ps5manage2026`、**設定 → 管理者パスワード** で変更）

## 独自 opkg リポジトリ

他のユーザーがあなたのリポジトリからインストールできるようにします：

```sh
mkdir -p repo && cp out/*.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

クライアント側：

```sh
cat >> /etc/opkg/customfeeds.conf <<'CONF'
src/gz ps5-manage https://your.domain/ps5-manage
CONF
opkg update
opkg install luci-app-ps5-manage
```

再ビルドのたびに `Packages`/`Packages.gz` を更新してください。

## 設定

- UCI：`/etc/config/ps5-manage`
- バックエンド設定：`/etc/ps5-manage/config.toml`
- データ：`/etc/ps5-manage/data`
- TLS：`/etc/ps5-manage/tls`
- リポジトリ：`/srv/ps5-manage`
- 管理 UI：`https://<router>:8443/`
- LuCI：`サービス → PS5 Manage`

アップデート確認には外向き HTTPS が必要です。ルーターが GitHub に直結できない
場合は、`ps5-manage` サービスに `HTTPS_PROXY`（例：OpenClash の HTTP プロキシポート）
を設定して再起動してください。

## 上流への謝辞

- バックエンド / 元の Web UI / ペイロードプロトコル：
  [wujiezero/ps5-manage](https://github.com/wujiezero/ps5-manage)
- 本リポジトリ：OpenWrt パッケージ、ネイティブ Lua LuCI ページ、API ブリッジ、
  ビルドスクリプト、ドキュメント。

詳細は [NOTICE](NOTICE) を参照してください。

## ライセンス

本リポジトリの統合/パッケージコードは MIT。上流由来の部分は上流プロジェクトの
条件に従います。詳細は [LICENSE](LICENSE) を参照してください。

## 免責事項

本プロジェクトは、あなた自身の PS5 とあなた自身のネットワークを管理するための
ものです。ジェイルブレイク、ペイロード、ネットワークリダイレクトは、地域の法律、
保証、利用規約に違反する可能性があります。自己責任で使用してください。
作者は、いかなる損害、BAN、データ損失、法的結果についても責任を負いません。
