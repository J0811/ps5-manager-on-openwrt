> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# ビルドガイド

## SDK なしで 1 つの IPK を作成

macOS または Linux に Git、curl、Python 3.9 以降、pip を用意し、リポジトリのルートで実行します。

```sh
./build-ipk.sh
```

生成されるファイルは `out/ps5-manage-full_0.3.6-r1_all.ipk` の 1 つです。サーバー、LuCI 画面、API ブリッジ、サービススクリプトがすべて含まれます。実行時の依存パッケージは対象機器の OpenWrt 24.10 フィードから取得します。

[インストール手順](../README.ja.md#ビルドとインストール)も参照してください。更新時は[最初にバックアップを取り](../README.ja.md#旧版から更新する場合の準備)、`ps5-manage-full` とその設定を残します。旧版の単体 LuCI パッケージがインストールされている場合に限り、新しい IPK をインストールする前に `opkg remove luci-app-ps5-manage` を実行します。

## インストーラーの生成

IPK をビルドした後、プロジェクトのルートで次のコマンドを実行します。バージョン、依存関係、必要容量の目安、SHA-256 を埋め込むため、IPK を作り直すたびにインストーラーも再生成してください。`scripts/install.sh.in` はテンプレートです。生成されたスクリプトを使用してください。

```sh
python3 -B scripts/build-installer.py --output out/install.sh out/ps5-manage-full_0.3.6-r1_all.ipk
sh -n out/install.sh
```

ローカル版にはリリースタグがないため、`--ipk` でファイルを指定します。`out/install.sh` と IPK をルーターにコピーし、両方を置いたディレクトリで root として実行します。

```sh
sh install.sh --check --ipk ps5-manage-full_0.3.6-r1_all.ipk &&
    sh install.sh --ipk ps5-manage-full_0.3.6-r1_all.ipk
```

`--check` はローカル環境をオフラインで確認し、`--ipk` を指定した場合はファイルのハッシュも照合します。既定ではインストール前に確認を求めます。`--yes` は確認だけを省略し、`--check` とは併用できません。`--lang zh`、`--lang en`、`--lang ja` は今回のメッセージの言語だけを変更します。

GitHub Actions では `--tag v0.3.6-beta.<実行番号>` と `arm64-`、`x86_64-` で始まる 2 つの IPK から共通のリリース版インストーラーを生成します。端末のアーキテクチャに合わせて IPK をダウンロードできます。検証方法は[パッケージのインストール](../README.ja.md#パッケージのインストール)を参照してください。

対象は opkg を使用する OpenWrt 24.10.x の `x86_64` と `aarch64_*` です。依存パッケージが不足している場合、まず設定済みのフィードを更新します。公式フィードの更新と署名検証が成功し、インデックスに `python3-cryptography` がない場合に限り、検証済みの次の 2 つの公式 `aarch64_generic` ビルドで代替ミラーを利用できます。

- OpenWrt 24.10.5 `r29087-d9c5716d1d`
- OpenWrt 24.10.8 `r29233-443ec4032a`

代替パッケージは `python3-cryptography 41.0.7-r1` に固定しています。端末にある OpenWrt 鍵でミラーのインデックス署名を検証し、パッケージ名、バージョン、アーキテクチャ、ファイル名、サイズ、SHA-256 を照合します。opkg の模擬実行後にインストールし、フィード設定は変更しません。再確認期限の **2027-04-01 00:00 UTC** 以降、この版では代替ミラーを使用できません。検証に失敗した場合は依存関係のチェックを有効にしたまま、時刻、フィード、ファームウェアを確認してください。中断時には追加済みのパッケージを一覧表示し、そのまま残します。

## 翻訳のメンテナンス

ビルド時に `ps5-manage-full/patches/localize.py` が `ps5-manage-full/i18n/*.tsv` を読み込み、LuCI 画面と独立した Web 管理画面の翻訳を IPK に組み込みます。1 行に 1 件ずつ、**簡体字中国語の原文、英語、日本語**の順に 3 列をタブで区切ります。原文を変更したときは、変数の前後にある空白や句読点を保ちながら該当する行を更新してください。`./build-ipk.sh` で再ビルドして IPK をインストールし、LuCI で簡体字中国語、英語、日本語、「自動」を順に試してください。設定を保存して適用するたびに、プラグインの LuCI 画面と独立した Web 管理画面を再読み込みし、表示言語を確認します。「自動」ではブラウザーの送信順に照合し、LuCI に登録されている最初の言語を使います。一致する言語がない場合や、プラグインがその言語に対応していない場合は英語で表示されます。

## LuCI 互換性テスト

リポジトリのルートで Lua 5.1、Node.js 18 以降、Python 3 を使って次のコマンドを実行します。従来の LuCI のコルーチン、ucode の HTTP インターフェース、本機のネットワーク診断、ブラウザーのリクエスト失敗時の動作、性能測定処理を検証します。

```sh
lua5.1 tests/luci_bridge.lua legacy
lua5.1 tests/luci_bridge.lua ucode
lua5.1 tests/luci_network.lua
lua5.1 tests/luci_cbi.lua
lua5.1 tests/luci_language.lua
python3 -B tests/benchmark_openwrt.py
python3 -B tests/doctor.py
node tests/luci_diagnostics.js
node tests/runtime_locale.js
node tests/proxy_ui.js
python3 -B tests/proxy_detect.py
```

ビルド後にリポジトリのルートで次のコマンドを実行し、ファイアウォールルール、設定復元、表示言語の判定、上流の修正、用途別プロキシ、プラグインの定期更新とローカル同期をオフラインで確認します。

```sh
python3 -B tests/network_modes.py
python3 -B tests/network_recovery.py
python3 -B tests/web_language.py
python3 -B tests/upstream_ab.py
python3 -B tests/proxy_routes.py
python3 -B tests/plugin_sync.py
python3 -B tests/plugin_auto.py
python3 -B tests/installer.py
python3 -B .github/scripts/check-ipk.py out/ps5-manage-full_0.3.6-r1_all.ipk
python3 -B tests/locales.py out/ps5-manage-full_0.3.6-r1_all.ipk
node tests/proxy_ui.js out/ps5-manage-full_0.3.6-r1_all.ipk
node tests/plugin_auto_ui.js out/ps5-manage-full_0.3.6-r1_all.ipk
```

管理画面で用途別プロキシを手動テストすると、入力中の設定でサービスと WebKit のバージョン確認先および既定のプラグイン一覧に接続します。ダウンロードと通知はそれぞれ GitHub と Telegram の接続確認のみで、ファイルの取得や通知送信は行いません。自動検出では UCI 設定のポート、待受プロセスとプロトコルを確認します。実際のプロキシ接続はルーター上で別途確認してください。

GitHub Actions は構文チェックと模擬テストを実行し、アーキテクチャごとに 1 つの IPK をビルドしてネットワークモードとパッケージを検証します。続いて QEMU で各バージョンの OpenWrt 公式イメージを x86_64 と ARM64 の両方で起動します。

| OpenWrt | テスト範囲 | 公開条件 |
|---|---|---|
| 24.10.5、24.10.8 | IPK の全項目 | 4 通りすべての合格が必須 |
| 23.05.6 | インストーラーを使わず opkg で直接導入・更新 | 参考のみ |
| 25.12.7 | 起動と APK パッケージマネージャーのみ。IPK の互換性は検証対象外 | 参考のみ |

IPK のテストでは opkg での依存関係の解決とインストール、起動、LuCI ログイン、API、セルフチェック、CSRF 検証、停止中の診断、再起動、アンインストールを確認します。ポリシー用 DNS は新規インストール時に `15353` を使い、更新時はユーザーが変更した UCI 設定の `5353` を引き継ぐことを確認します。3 つのモード、フィルターのみ、転送のみの各構成と、TCP または UDP の片方でポートが競合した場合の復元も検証します。

隔離した仮想マシンでは、LuCI から[プラグインの定期更新](../README.ja.md#プラグインの定期更新)を検証します。初期状態で無効になっていること、不正な設定を拒否すること、空のリポジトリで実行できること、サービス再起動後も設定と結果が残ることを確認し、手動に戻します。空のリポジトリではプラグインのダウンロードや通知の送信は行いません。

隔離された QEMU の LAN で、第 2 の仮想マシンが送信元アドレスを 2 通りに切り替え、UDP と TCP でルーターのポート 53 に問い合わせます。通常のクライアントには dnsmasq が、対象の PS5 を模したクライアントにはポリシー用 DNS が応答することを確認し、両方の DNAT カウンターも検証します。実機のデフォルトゲートウェイと IPv6 経路は別途確認してください。

プレリリースは `beta` へのプッシュ時に、すべての必須テストに合格した場合のみ自動で公開されます。参考項目の失敗は公開に影響しません。

更新テストでは [v0.3.5-beta.15](https://github.com/J0811/ps5-manager-on-openwrt/releases/tag/v0.3.5-beta.15) から `0.3.5-r1` の元の IPK を取得し、SHA-256 を検証します。必須の 4 環境で、読み取り専用の事前確認、インストーラー経由と直接のインストール、再実行、更新前の改変 IPK の拒否、サービス停止中の依存関係の診断、フィード設定の保持を確認します。一時的な認証情報を使用して暗号化保存を検証します。更新後にはプロキシ、プラグインのバージョン履歴、スケジュール、次回確認時刻、重複通知の抑制状態を確認します。公開前に各環境で使った IPK とインストーラーの SHA-256 を再照合し、`python3-cryptography` の取得元を記録します。

## ローカルでの QEMU テスト

ビルド環境に curl と `qemu-system-aarch64` または `qemu-system-x86_64` を用意します。テスト用ディスクを拡張する場合は `resize2fs` も使用できます。前述のローカル版インストーラーを生成してから実行してください。次の例では IPK をコピーし、ファイル名の先頭にアーキテクチャを付けます。イメージ、更新元の IPK、依存パッケージの取得にはネットワーク接続が必要です。`--cache` には作成済みのディレクトリを指定します。

```sh
arch=arm64
ipk=ps5-manage-full_0.3.6-r1_all.ipk
mkdir -p out/qemu-cache
cp "out/$ipk" "out/qemu-cache/$arch-$ipk"
python3 -Bu .github/scripts/openwrt-qemu.py --version 24.10.8 --arch "$arch" \
    --cache out/qemu-cache --installer out/install.sh "out/qemu-cache/$arch-$ipk"
```

`arch=arm64` と `arch=x86_64` のそれぞれで `24.10.5` と `24.10.8` を実行すると必須の 4 環境を確認できます。`23.05.6` では `--installer` の指定が必要ですが、ゲスト内では opkg を直接使用します。`25.12.7` ではパッケージのパスを引数に残し、起動と APK だけを確認します。

## パッケージフィードの点検

開発環境に curl と Python 3 の `cryptography` モジュールを用意します。最初のコマンドはオフラインでテストデータを使用します。次のコマンドは OpenWrt 24.10 共通の `base`、`packages`、`luci` のインデックス署名と依存関係をオンラインで確認し、代替ミラーを含む暗号化パッケージの IPK のサイズとハッシュを検証します。

```sh
python3 -B tests/feed_check.py
python3 -B .github/scripts/check-feeds.py
```

`.github/workflows/check-feeds.yml` は `beta` へのプッシュごとに独立して実行されます。点検では `x86_64` と `aarch64_generic` を必須とし、`aarch64_cortex-a53` と `aarch64_cortex-a72` は参考情報として扱います。読み取り専用の点検で、公開の可否には影響しません。毎日 02:37 UTC の定期点検と手動実行は、ワークフローが既定ブランチ `main` に取り込まれた後に有効になります。

## ネットワーク設定の復元

サービスの起動時と再読み込み時に procd が一度だけ検証を行い、バックエンドの状態と管理、リポジトリ、ガイドの各ポートを待ち受けるプロセスを確認します。検証に成功すると `/etc/config/ps5-manage` を `/etc/ps5-manage/.network/last-good` に保存します。設定が変わると、前回の検証済み設定を同じディレクトリの `previous` に残します。

ゲートウェイエラーが 20 秒続くか、約 75 秒経ってもサービスが起動しない場合、最後に検証に成功した設定への復元を試みます。検証中にファイルが変更された場合や UCI に未確定の変更がある場合は上書きしません。管理または読み取り専用モードから自動でゲートウェイ制御に戻ることもありません。3 つの機能と手動復元の手順は[ネットワークモード](../README.ja.md#ネットワークモードの選択)を参照してください。復元範囲は本プラグインの UCI 設定のみです。障害時の通信制限は別途設定してください。

## 性能の基準値の測定

リポジトリの [scripts/benchmark-openwrt.py](../scripts/benchmark-openwrt.py) をルーター上の `/tmp/benchmark-openwrt.py` にコピーします。3 つのサービスが起動していることを確認し、転送を一時停止してルーター上で root として次のコマンドを実行します。バージョン間で比較する場合は、同じルーターとファームウェアを使い、同程度の負荷で数回測定してください。

```sh
python3 -B /tmp/benchmark-openwrt.py --seconds 10 --requests 30
```

結果は JSON 形式で出力されます。Python 標準ライブラリとルーターのシステムツールだけを使用し、サービスの起動や再起動は行いません。

- `services` と `total` に各サービスのプロセスと 3 つの合計値を記録します。論理コア 1 個を 100% として 10 秒間の平均 CPU 使用率を測定し、続いてメモリ使用量を KiB 単位で取得します。RSS の合計では共有ページが重複することがあります。PSS は共有ページをプロセス間で按分します。いずれかの PSS が取得できない場合、合計の `pss_kib` は `null` になります。
- `unix_version_http` はローカルの Unix ソケットを介した `GET /api/version` の応答時間です。予備のリクエストを 1 回送信した後、毎回接続を開き直して 30 回連続で測定し、最近順位法による 50 パーセンタイル値と 95 パーセンタイル値（`p50_ms`、`p95_ms`） を出力します。LuCI、LAN、PS5 の転送性能は測定対象外です。
- `--wait-ready 60` を追加すると、測定前に最大 60 秒待機します。`poll_to_ready_ms` はポーリングの開始から最初の準備完了応答までの時間です。起動済みのサービスはすぐに応答することもあり、この値だけでコールドスタートの所要時間は判定できません。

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
cp out/ps5-manage-full_0.3.6-r1_all.ipk repo/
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

- `ps5-manage-doctor --dependencies` はサービス停止中でもオフラインで JSON を出力します。`D201` / `D202` は Python の未導入または起動失敗、`D203` / `D204` は暗号化パッケージの未導入または読み込み失敗です。`D205` はキャッシュしたインデックスにパッケージがないことだけを示し、`unknown` はローカルの情報だけでは状態を判定できないことを示します。
- SDK のフィードが利用できない場合は、直接ビルドを使用できます。`python3-cryptography` は機器に合うフィードからインストールしてください。
- 更新確認に失敗したときは、時刻、CA 証明書、DNS と **設定とセルフチェック** のプロキシ設定を確認してください。
- `ps5-manage-doctor` でサービスやポートの状態を確認できます。ゲートウェイ制御モードでは独立した nftables テーブル `inet ps5guard` を使用し、JSON 出力なしの nft にも対応します。
