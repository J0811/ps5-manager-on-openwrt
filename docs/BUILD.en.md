> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# Build guide

## Build one IPK without an SDK

Use Git, curl, Python 3.9 or newer and pip on macOS or Linux. Run in the repository root.

```sh
./build-ipk.sh
```

The script produces one file, `out/ps5-manage-full_0.3.1-r2_all.ipk`. The package includes the server, LuCI pages, API bridge and service scripts. Runtime dependencies come from the router's OpenWrt 24.10 feeds.

See the [installation guide](../README.en.md#build-and-install). When upgrading, [back up your data first](../README.en.md#before-upgrading). Leave `ps5-manage-full` and its configuration in place. If the old standalone LuCI package is installed, run `opkg remove luci-app-ps5-manage` before installing the new IPK.

## LuCI compatibility tests

Run these checks from the repository root with Lua 5.1 and Node.js 18 or later. They load the project controller, simulate classic LuCI coroutines and the ucode HTTP adapter, and exercise success and failure on both browser diagnostic requests.

```sh
lua5.1 tests/luci_bridge.lua legacy
lua5.1 tests/luci_bridge.lua ucode
node tests/luci_diagnostics.js
```

GitHub Actions runs syntax checks and the simulations above before building and validating both IPKs. It then boots official OpenWrt images in QEMU. Each version runs on both x86_64 and ARM64.

| OpenWrt | Test coverage | Release requirement |
|---|---|---|
| 24.10.5 and 24.10.8 | Full IPK tests | All four combinations must pass |
| 23.05.6 | Full IPK tests | Informational |
| 25.12.7 | Boot and APK package manager checks only. IPK compatibility is untested. | Informational |

The full tests install the IPK and its dependencies with opkg, check service startup, log in to LuCI, query the API, submit a self-check and verify that LuCI rejects invalid CSRF tokens. They check independent diagnostics while the main service is stopped and verify recovery after restarting it. Finally, they verify that an upgrade preserves the configuration and test package removal.

Automatic pre-releases run only on pushes to `beta` after all required checks pass. Failures in informational tests do not block publication.

The upgrade fixture uses the pinned v0.3.1-beta.3 package. Its hard dependency on `nftables-nojson` conflicts with stock fw4. After verifying SHA-256, the test changes only this dependency to `nftables` in a temporary copy of the old package. Its payload and scripts are unchanged. Fresh installation and upgrade both use the original candidate IPK. Publication checks its digest against all four required results.

## Tracking upstream releases

```sh
./prepare.sh --check
./prepare.sh
./build-ipk.sh
```

The first command checks Git tags without modifying files. The second downloads and adapts the pinned release. The third reuses the prepared runtime identified by `ps5-manage-full/src/UPSTREAM`. Run preparation again after changing the version or patches.

The default pin is `v1.19.1` at commit `1f45d02328d1f199b713f4ee4bba308b6563729c`. Review changes to the upstream API, LuCI calls and [OpenWrt adapters](../ps5-manage-full/patches/apply_openwrt.py) before updating `PIN` and `PIN_COMMIT` in `prepare.sh` and the package version in [ps5-manage-full/Makefile](../ps5-manage-full/Makefile). To try another tag or branch, set `PS5_MANAGE_REF` when running `./prepare.sh`. This replaces the prepared runtime and skips the default commit check for other refs. Run `./prepare.sh` without overrides to restore the pin.

## Optional SDK builds

Check the router's target and subtarget before selecting an SDK. Run these commands on the router.

```sh
opkg print-architecture
uname -m
cat /etc/openwrt_release
```

### Using an existing SDK

The project has one package directory, `ps5-manage-full/`. Its Makefile also installs the LuCI files from `luci/`. If you previously built the standalone LuCI package, move its old `package/luci-app-ps5-manage/` directory outside the SDK before building. Replace any previous SDK copy of `package/ps5-manage-full/` with a clean copy of the prepared directory.

From the project root, set `SDK_DIR` to the path of an SDK with the OpenWrt packages and LuCI feeds installed. Copy only the prepared package directory.

```sh
SDK_DIR=/path/to/openwrt-sdk
[ -s ps5-manage-full/src/UPSTREAM ] || ./prepare.sh
cp -R ps5-manage-full "$SDK_DIR/package/"
make -C "$SDK_DIR" defconfig
make -C "$SDK_DIR" package/ps5-manage-full/compile V=s
```

### Docker SDK for x86_64

The Docker scripts mount the package directory automatically. To use a different SDK image, set `OPENWRT_SDK_IMAGE` before creating the container. If you have a container from an older release, rerun `create` and `init` with the same wrapper and SDK volume to refresh its mounts.

```sh
./sdk-container.sh create
./sdk-container.sh init
./sdk-container.sh build
```

The default container is `openwrt-sdk-2410` and the volume is `openwrt-sdk-builder`. Override them with `SDK_CONTAINER_NAME` and `SDK_VOLUME`.

### Docker SDK for aarch64 (N1)

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
```

The script uses these defaults.

- `OPENWRT_SDK_IMAGE=openwrt/sdk:armsr-armv8-24.10.5`
- `SDK_CONTAINER_NAME=openwrt-sdk-arm64`
- `SDK_VOLUME=openwrt-sdk-builder-arm64`

For example, to select a Rockchip target, specify the image when creating the container.

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:rockchip-armv8-24.10.5 ./build-arm64.sh create
```

The SDK runs on `linux/amd64` and cross-compiles for the target. Keep Docker's `--platform` set to `linux/amd64`.

## Custom opkg repository

Start with a clean `repo/` directory so the index includes only the version you intend to publish.

```sh
mkdir -p repo
cp out/ps5-manage-full_0.3.1-r2_all.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

Sign the feed index and distribute the verification key as required by the target's opkg settings. Serve `repo/` over HTTP(S), replace the example URL below with the feed URL and run the commands on the router. For upgrades, follow the [migration steps](../README.en.md#before-upgrading) first.

```sh
echo 'src/gz ps5-manage https://your.domain/ps5-manage' >> /etc/opkg/customfeeds.conf
opkg update
opkg install ps5-manage-full
```

## Troubleshooting

- If SDK feeds are unavailable, use the direct build script. Install `python3-cryptography` from the matching target feed.
- For update errors, check the clock, certificates, DNS and proxy connectivity under **设置与自检**.
- Run `ps5-manage-doctor` to inspect service status and listeners. The policy uses the independent nftables table `inet ps5guard` with support for builds without JSON output.
