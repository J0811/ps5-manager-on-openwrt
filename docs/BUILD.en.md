> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# Build guide

## Targets

| Target | SDK image | Package arch | Use |
|---|---|---|---|
| x86_64 | `openwrt/sdk:x86-64-24.10.5` | `x86_64` | test VM, x86 router |
| aarch64 / armsr-armv8 | `openwrt/sdk:armsr-armv8-24.10.5` | `aarch64_cortex-a53` | N1 and most ARMv8 boxes |
| LuCI app only | none | `all` | any OpenWrt with Lua LuCI |

Confirm the device arch before choosing the SDK:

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

The persistent container is `openwrt-sdk-2410`, the volume
`openwrt-sdk-builder`; both can be overridden with
`SDK_CONTAINER_NAME` / `SDK_VOLUME` / `OPENWRT_SDK_IMAGE`.

## aarch64 (N1)

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
```

Defaults:

- `OPENWRT_SDK_IMAGE=openwrt/sdk:armsr-armv8-24.10.5`
- `SDK_CONTAINER_NAME=openwrt-sdk-arm64`
- `SDK_VOLUME=openwrt-sdk-builder-arm64`

For a different subtarget:

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:rockchip-armv8-24.10.5 ./build-arm64.sh build
```

The SDK image itself runs as `linux/amd64`; it cross-compiles for the target.
Do not switch `--platform` to arm64.

## LuCI app only

```sh
./luci-app-ps5-manage/build-ipk.sh
```

Produces `out/luci-app-ps5-manage_0.1.0-r1_all.ipk` without the SDK.

## Custom opkg repository

```sh
mkdir -p repo && cp out/*.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

Serve `repo/` over HTTP(S), then on the client:

```sh
echo 'src/gz ps5-manage https://your.domain/ps5-manage' >> /etc/opkg/customfeeds.conf
opkg update
opkg install luci-app-ps5-manage
```

## What gets built

- `ps5-manage-full_<ver>_<arch>.ipk` — backend, architecture-specific.
- `luci-app-ps5-manage_<ver>_<arch>.ipk` — LuCI pages, usually `all`.

Install the backend first, then the LuCI app, then:

```sh
/etc/init.d/ps5-manage enable
/etc/init.d/ps5-manage start
```

## Troubleshooting

- **`No rule to make target 'package/luci-app-ps5-manage/compile'`**:
  build the LuCI ipk with `./luci-app-ps5-manage/build-ipk.sh` (does not need
  the SDK feed layout), or place the package under `feeds/luci/applications`
  and run `./scripts/feeds install -a`.
- **Rust / LLVM errors while building `python3-cryptography`**:
  install `python3-cryptography` from the target feed instead of building it.
- **Update check SSL error**: the router cannot reach GitHub; set
  `HTTPS_PROXY` for the `ps5-manage` service and restart it.
- **`fw3` / `iptables` vs `fw4` / `nftables`**: `ps5-manage-full` ships a
  firewall include; on `fw3` it uses `iptables`, on `fw4` it uses `nft`.
  Make sure the matching tool is installed.
