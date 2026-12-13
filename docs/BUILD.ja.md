> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# ビルドガイド

## ターゲット

| ターゲット | SDK イメージ | パッケージアーキテクチャ | 用途 |
|---|---|---|---|
| x86_64 | `openwrt/sdk:x86-64-24.10.5` | `x86_64` | テスト VM、x86 ルーター |
| aarch64 / armsr-armv8 | `openwrt/sdk:armsr-armv8-24.10.5` | `aarch64_cortex-a53` | N1 とほとんどの ARMv8 ボックス |
| LuCI パッケージのみ | 不要 | `all` | Lua LuCI を使う任意の OpenWrt |

SDK を選ぶ前にデバイスのアーキテクチャを確認：

```sh
opkg print-architecture
uname -m
cat /etc/openwrt_release
```

## x86_64

```sh
./sdk-container.sh create
./sdk-container.sh init
./sdk-container.sh build
```

永続コンテナ名は `openwrt-sdk-2410`、ボリューム名は
`openwrt-sdk-builder`。`SDK_CONTAINER_NAME` / `SDK_VOLUME` /
`OPENWRT_SDK_IMAGE` で上書きできます。

## aarch64（N1）

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
```

既定値：

- `OPENWRT_SDK_IMAGE=openwrt/sdk:armsr-armv8-24.10.5`
- `SDK_CONTAINER_NAME=openwrt-sdk-arm64`
- `SDK_VOLUME=openwrt-sdk-builder-arm64`

サブターゲットが異なる場合：

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:rockchip-armv8-24.10.5 ./build-arm64.sh build
```

SDK イメージ自体は `linux/amd64` で動作し、ターゲット向けにクロスコンパイル
します。`--platform` を arm64 に変更しないでください。

## LuCI パッケージのみ

```sh
./luci-app-ps5-manage/build-ipk.sh
```

SDK 不要で `out/luci-app-ps5-manage_0.1.0-r1_all.ipk` を生成します。

## 独自 opkg リポジトリ

```sh
mkdir -p repo && cp out/*.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

`repo/` を HTTP(S) で公開し、クライアント側で：

```sh
echo 'src/gz ps5-manage https://your.domain/ps5-manage' >> /etc/opkg/customfeeds.conf
opkg update
opkg install luci-app-ps5-manage
```

## ビルド成果物

- `ps5-manage-full_<ver>_<arch>.ipk` — バックエンド（ターゲット依存）
- `luci-app-ps5-manage_<ver>_<arch>.ipk` — LuCI ページ（通常 `all`）

インストール順：バックエンド → LuCI パッケージ、その後に：

```sh
/etc/init.d/ps5-manage enable
/etc/init.d/ps5-manage start
```

## トラブルシューティング

- **`No rule to make target 'package/luci-app-ps5-manage/compile'`**：
  `./luci-app-ps5-manage/build-ipk.sh` で LuCI パッケージを単独ビルドする
  （SDK の feed レイアウト不要）、またはパッケージを
  `feeds/luci/applications` に置いて `./scripts/feeds install -a` を実行。
- **`python3-cryptography` ビルド時の Rust / LLVM エラー**：
  ターゲット feed の `python3-cryptography` をインストールし、自前ビルドを避ける。
- **アップデート確認の SSL エラー**：ルーターが GitHub に直結できない。
  `ps5-manage` サービスに `HTTPS_PROXY` を設定して再起動。
- **`fw3` / `iptables` と `fw4` / `nftables`**：`ps5-manage-full` は
  firewall include を同梱。`fw3` では `iptables`、`fw4` では `nft` を使用。
  対応ツールがインストールされているか確認してください。
