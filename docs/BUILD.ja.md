> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# ビルドガイド

## SDK なしで 1 つの IPK を作成

macOS または Linux に Git、curl、Python 3.9 以降、pip を用意し、リポジトリのルートで実行します。

```sh
./build-ipk.sh
```

生成されるファイルは `out/ps5-manage-full_0.3.2-r1_all.ipk` の 1 つです。サーバー、LuCI 画面、API ブリッジ、サービススクリプトがすべて含まれます。実行時の依存パッケージは対象機器の OpenWrt 24.10 フィードから取得します。

[インストール手順](../README.ja.md#ビルドとインストール)も参照してください。更新時は[最初にバックアップを取り](../README.ja.md#旧版から更新する場合の準備)、`ps5-manage-full` とその設定を残します。旧版の単体 LuCI パッケージがインストールされている場合に限り、新しい IPK をインストールする前に `opkg remove luci-app-ps5-manage` を実行します。

## LuCI 互換性テスト

リポジトリのルートで Lua 5.1 と Node.js 18 以降を使って実行します。実際のコントローラーを読み込み、従来の LuCI のコルーチンと ucode の HTTP インターフェースを模擬します。ブラウザー側では 2 系統の診断リクエストの成功と失敗を確認します。

```sh
lua5.1 tests/luci_bridge.lua legacy
lua5.1 tests/luci_bridge.lua ucode
node tests/luci_diagnostics.js
```

GitHub Actions は構文チェックと上記の模擬テストを実行し、両方の IPK をビルドして検証します。続いて QEMU で OpenWrt の公式イメージを起動します。各バージョンを x86_64 と ARM64 の両方でテストします。

| OpenWrt | テスト範囲 | 公開条件 |
|---|---|---|
| 24.10.5、24.10.8 | IPK の全項目 | 4 通りすべての合格が必須 |
| 23.05.6 | IPK の全項目 | 参考のみ |
| 25.12.7 | 起動と APK パッケージマネージャーのみ。IPK の互換性は検証対象外 | 参考のみ |

IPK のテストでは、opkg で本体と依存パッケージをインストールし、サービスの起動を確認します。LuCI にログインして、API の読み取り、セルフチェックの送信、不正な CSRF トークンの拒否を確認します。さらに、メインサービス停止中の独立診断、サービスの復旧、更新時の設定の引き継ぎ、アンインストールを検証します。

プレリリースは `beta` へのプッシュ時に、すべての必須テストに合格した場合のみ自動で公開されます。参考項目の失敗は公開に影響しません。

更新テストでは v0.3.1-beta.3 の旧パッケージを使います。旧版の `nftables-nojson` 依存は標準の fw4 と競合するため、SHA-256 を確認した後、旧版の一時コピーでこの依存だけを `nftables` に変更します。旧版のファイルとスクリプトはそのままです。新規インストールと更新には今回ビルドした IPK をそのまま使い、公開前に必須 4 件のハッシュと照合します。

## 上流の更新確認

```sh
./prepare.sh --check
./prepare.sh
./build-ipk.sh
```

最初のコマンドはタグを確認するだけです。次のコマンドで固定したバージョンを取得し、OpenWrt 用に調整します。ビルド時は `ps5-manage-full/src/UPSTREAM` があれば準備済みのソースを再利用します。バージョンやパッチを変更したら再度 `./prepare.sh` を実行してください。

上流のバージョンは `v1.19.1`、コミットは `1f45d02328d1f199b713f4ee4bba308b6563729c` に固定しています。上流 API、LuCI からの呼び出し、[OpenWrt 用のパッチ](../ps5-manage-full/patches/apply_openwrt.py)を確認してから、`prepare.sh` の `PIN`、`PIN_COMMIT` と [ps5-manage-full/Makefile](../ps5-manage-full/Makefile) のパッケージバージョンを更新してください。`PS5_MANAGE_REF` に別のタグまたはブランチを指定して `./prepare.sh` を実行すると、準備済みのソースが置き換わります。既定以外ではコミットの固定チェックを行いません。変数を指定せず再実行すると既定のソースに戻ります。

## SDK を使用する場合

SDK を選択する前に、ルーターで以下のコマンドを実行し、実機のターゲットとサブターゲットを確認してください。

```sh
opkg print-architecture
uname -m
cat /etc/openwrt_release
```

### 既存の SDK を使う場合

パッケージのディレクトリは `ps5-manage-full/` の 1 つです。この中の Makefile で `luci/` 以下の LuCI ファイルもインストールします。旧 SDK に単体 LuCI パッケージのディレクトリ `package/luci-app-ps5-manage/` が残っている場合は、競合を避けるためビルド前に SDK の外へ移動してください。古い `package/ps5-manage-full/` も残っている場合は、別の場所に移してから新しいものをコピーします。

OpenWrt の packages フィードと LuCI フィードを導入した SDK のパスを `SDK_DIR` に設定します。プロジェクトのルートでソースを準備し、`ps5-manage-full/` だけを SDK の `package/` にコピーしてください。

```sh
SDK_DIR=/path/to/openwrt-sdk
[ -s ps5-manage-full/src/UPSTREAM ] || ./prepare.sh
cp -R ps5-manage-full "$SDK_DIR/package/"
make -C "$SDK_DIR" defconfig
make -C "$SDK_DIR" package/ps5-manage-full/compile V=s
```

### Docker SDK で x86_64 向けにビルド

Docker 用のスクリプトはパッケージディレクトリを自動でマウントします。イメージを変更する場合はコンテナ作成前に `OPENWRT_SDK_IMAGE` を設定してください。旧版のコンテナがある場合は、同じスクリプトと SDK ボリュームで `create`、`init` を再実行してマウント設定を更新してください。

```sh
./sdk-container.sh create
./sdk-container.sh init
./sdk-container.sh build
```

既定のコンテナ名は `openwrt-sdk-2410`、ボリューム名は `openwrt-sdk-builder` です。それぞれ `SDK_CONTAINER_NAME`、`SDK_VOLUME` で変更できます。

### Docker SDK で aarch64（N1）向けにビルド

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
```

スクリプトは以下の既定値を使用します。

- `OPENWRT_SDK_IMAGE=openwrt/sdk:armsr-armv8-24.10.5`
- `SDK_CONTAINER_NAME=openwrt-sdk-arm64`
- `SDK_VOLUME=openwrt-sdk-builder-arm64`

例えば、Rockchip 用のイメージを使う場合はコンテナ作成時に指定します。

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:rockchip-armv8-24.10.5 ./build-arm64.sh create
```

SDK イメージ自体は `linux/amd64` で動作し、ターゲット向けにクロスコンパイル
します。`--platform` を arm64 に変更しないでください。

## 独自 opkg リポジトリ

公開するバージョンだけをインデックスに含めるため、空の `repo/` ディレクトリを用意します。

```sh
mkdir -p repo
cp out/ps5-manage-full_0.3.2-r1_all.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

opkg の設定に従い、インデックスに署名して検証用の公開鍵を配布します。`repo/` を HTTP(S) で公開し、以下の URL を実際のフィードの URL に置き換えてルーターで実行してください。更新の場合は、先に[旧版からの移行手順](../README.ja.md#旧版から更新する場合の準備)を実施します。

```sh
echo 'src/gz ps5-manage https://your.domain/ps5-manage' >> /etc/opkg/customfeeds.conf
opkg update
opkg install ps5-manage-full
```

## トラブルシューティング

- SDK のフィードが利用できない場合は、直接ビルドを使用できます。`python3-cryptography` は機器に合うフィードからインストールしてください。
- 更新確認に失敗したときは、時刻、CA 証明書、DNS と **设置与自检** のプロキシ設定を確認してください。
- `ps5-manage-doctor` でサービスやポートの状態を確認できます。アクセス制御は独立した nftables テーブル `inet ps5guard` を使用し、JSON 出力なしの nft にも対応します。
