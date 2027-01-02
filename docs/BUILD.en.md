> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# Build guide

## Build one IPK without an SDK

Use Git, curl, Python 3.9 or newer and pip on macOS or Linux. Run in the repository root.

```sh
./build-ipk.sh
```

The script produces one file, `out/ps5-manage-full_0.3.6-r1_all.ipk`. The package includes the server, LuCI pages, API bridge and service scripts. Runtime dependencies come from the router's OpenWrt 24.10 feeds.

See the [installation guide](../README.en.md#build-and-install). When upgrading, [back up your data first](../README.en.md#before-upgrading). Leave `ps5-manage-full` and its configuration in place. If the old standalone LuCI package is installed, run `opkg remove luci-app-ps5-manage` before installing the new IPK.

## Generate the installer

After building the IPK, run the following from the project root. Regenerate the installer after each build because it embeds the version, dependencies, space estimates and SHA-256 of the IPK. `scripts/install.sh.in` is a template. Run the generated script only.

```sh
python3 -B scripts/build-installer.py --output out/install.sh out/ps5-manage-full_0.3.6-r1_all.ipk
sh -n out/install.sh
```

The local installer has no release tag and needs a local file supplied with `--ipk`. Copy both `out/install.sh` and the IPK to the router. As root, run these commands from the directory containing both files.

```sh
sh install.sh --check --ipk ps5-manage-full_0.3.6-r1_all.ipk &&
    sh install.sh --ipk ps5-manage-full_0.3.6-r1_all.ipk
```

`--check` inspects local state offline and verifies the digest when given `--ipk`. Installation prompts for confirmation by default. `--yes` skips only that prompt and cannot be combined with `--check`. Use `--lang zh`, `--lang en` or `--lang ja` to change the prompts for one run.

GitHub Actions passes `--tag v0.3.6-beta.<run-number>` and both IPKs with the `arm64-` and `x86_64-` prefixes to generate one release installer. It can download the IPK for the router architecture. See [Install the package](../README.en.md#install-the-package) for release verification.

The installer supports OpenWrt 24.10.x with opkg on `x86_64` and `aarch64_*`. If dependencies are missing, it refreshes the configured feeds first. A fallback is available only on these two tested official `aarch64_generic` builds when the official feed refresh and signature check succeed but the index lacks `python3-cryptography`.

- OpenWrt 24.10.5 `r29087-d9c5716d1d`
- OpenWrt 24.10.8 `r29233-443ec4032a`

The fallback is pinned to `python3-cryptography 41.0.7-r1`. The installer verifies the mirror index signature with the router’s existing OpenWrt key and checks the package name, version, architecture, filename, size and SHA-256. It runs an opkg dry run before installation and leaves feed settings intact. This installer disables the fallback at the review deadline of **2027-04-01 00:00 UTC**. If verification fails, check the clock, feeds and firmware. Keep dependency checks enabled. An interrupted installation lists and retains any newly installed packages.

## Maintaining translations

At build time, `ps5-manage-full/patches/localize.py` reads `ps5-manage-full/i18n/*.tsv` and bundles translations for LuCI and the standalone web interface into the IPK. Each line contains the **Simplified Chinese source text**, its **English** translation and its **Japanese** translation, separated by tabs. Update the matching entry when the source text changes, preserving spaces and punctuation around variables. Rebuild with `./build-ipk.sh` and install the IPK. Test Simplified Chinese, English, Japanese and Auto in LuCI. After saving and applying each setting, reload the plugin’s LuCI pages and the standalone web interface to check both. Auto uses the first language in the browser’s list that is registered in LuCI. Expect English if there is no match or the plugin does not support the matched language.

## LuCI compatibility tests

Run the following commands from the repository root with Lua 5.1, Node.js 18 or later and Python 3. They cover classic LuCI coroutines, the ucode HTTP adapter, local network checks, browser request failures and performance sampling logic.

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

After building, run these offline checks from the repository root for firewall rules, configuration recovery, language selection, upstream fixes, proxy routing, scheduled plugin checks and local sync.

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

When run manually in the management interface, per-task proxy tests use the form values to contact both version endpoints and the default plugin index. Download and notification tests check GitHub and Telegram connectivity respectively without fetching plugins or sending messages. Discovery checks UCI ports, listener ownership and the local protocol. Verify actual proxy connectivity on the router separately.

GitHub Actions checks syntax and runs simulations, then builds one combined IPK per architecture, tests the network modes and validates the packages. It boots official OpenWrt images in QEMU for each version on x86_64 and ARM64.

| OpenWrt | Test coverage | Release requirement |
|---|---|---|
| 24.10.5 and 24.10.8 | Full IPK tests | All four combinations must pass |
| 23.05.6 | Direct opkg installs and upgrades without the installer | Informational |
| 25.12.7 | Boot and APK package manager checks only. IPK compatibility is untested. | Informational |

Full tests cover opkg installation and dependencies, startup, LuCI login, API calls, self-checks, CSRF validation, diagnostics with the backend stopped, restart and removal. A fresh install must default to policy DNS port `15353`. An upgrade must preserve `5353` in a locally modified UCI configuration. Tests cover all three modes, filtering alone, redirects alone and recovery from separate TCP and UDP port conflicts.

In the disposable VM, LuCI tests check that [scheduled plugin updates](../README.en.md#scheduled-plugin-updates) start disabled, reject invalid settings, run on an empty repository and retain the schedule and result after a service restart. The tests then switch back to manual mode. The empty run downloads no plugins and sends no notifications.

On an isolated QEMU LAN, a second VM queries the router on port 53 over both UDP and TCP. It uses two source addresses in turn. An ordinary client must get the dnsmasq answer and the selected console must get the policy DNS answer. The test checks both DNAT counters. This verifies DNS routing in the test LAN. Check the actual console's default gateway and IPv6 path separately.

Automatic pre-releases run only on pushes to `beta` after all required checks pass. Failures in informational tests do not block publication.

Upgrade tests download and verify the original `0.3.5-r1` IPK from [v0.3.5-beta.15](https://github.com/J0811/ps5-manager-on-openwrt/releases/tag/v0.3.5-beta.15). The four required jobs check read-only preflight, installer and direct installs, repeat installation, rejection of a modified IPK before upgrade, offline dependency diagnostics with the service stopped and unchanged feed settings. Tests use temporary credentials to verify encrypted storage. After upgrade, they check proxy settings, plugin version history, schedules, next check time and notification deduplication state. Before publishing, the workflow rechecks both installer and IPK digests for each job and reports the actual source of `python3-cryptography`.

## Run QEMU tests locally

Install curl and `qemu-system-aarch64` or `qemu-system-x86_64` on the build host. Optionally install `resize2fs` to expand the test disk. Generate the local installer as above. The example copies the IPK to a filename with the required architecture prefix. Tests need network access for images, the baseline IPK and dependencies. `--cache` points to an existing directory.

```sh
arch=arm64
ipk=ps5-manage-full_0.3.6-r1_all.ipk
mkdir -p out/qemu-cache
cp "out/$ipk" "out/qemu-cache/$arch-$ipk"
python3 -Bu .github/scripts/openwrt-qemu.py --version 24.10.8 --arch "$arch" \
    --cache out/qemu-cache --installer out/install.sh "out/qemu-cache/$arch-$ipk"
```

Run both `24.10.5` and `24.10.8` with `arch=arm64` and `arch=x86_64` to cover the four required jobs. For `23.05.6`, pass `--installer` even though the guest uses opkg directly. For `25.12.7`, keep the package path argument. The guest checks only boot and APK.

## Check package feeds

Install curl and the Python 3 `cryptography` module on the development host. The first command uses offline fixtures. The second checks signatures and dependencies in the shared OpenWrt 24.10 `base`, `packages` and `luci` indexes online and verifies the size and digest of the cryptography IPKs, including the mirror fallback.

```sh
python3 -B tests/feed_check.py
python3 -B .github/scripts/check-feeds.py
```

`.github/workflows/check-feeds.yml` runs independently on every push to `beta`. Feed checks require `x86_64` and `aarch64_generic` to pass and report `aarch64_cortex-a53` and `aarch64_cortex-a72` for observation. This read-only workflow has no effect on the release gate. Daily checks at 02:37 UTC and manual dispatch become available once the workflow reaches the default branch `main`.

## Network configuration recovery

When the service starts or reloads, procd runs a one-time check of backend health and the processes listening on the admin, repository and guide ports. After successful verification, the plugin saves `/etc/config/ps5-manage` to `/etc/ps5-manage/.network/last-good`. When the settings change, it keeps the prior verified copy as `previous` in the same directory.

If a gateway error persists for 20 seconds or services are still unavailable after about 75 seconds, the check attempts to restore the last verified settings. It skips recovery if the file has changed during verification or UCI edits are pending. Management and observation cannot switch back to gateway control automatically. See [network modes](../README.en.md#choose-a-network-mode) for the three switches and manual recovery. Restoration covers only the plugin's UCI settings. Configure traffic protection during outages separately.

## Performance baseline

Copy [scripts/benchmark-openwrt.py](../scripts/benchmark-openwrt.py) from the repository to `/tmp/benchmark-openwrt.py` on the router. Check that all three services are running, pause transfers and run the command below as root on the router. To compare versions, repeat the measurement on the same router and firmware under similar load.

```sh
python3 -B /tmp/benchmark-openwrt.py --seconds 10 --requests 30
```

The script prints JSON and uses only the Python standard library and system tools on the router. It never starts or restarts services.

- `services` and `total` report individual and combined figures for the three service processes. The script measures average CPU usage over 10 seconds (one logical core is 100%), then samples memory in KiB. Summed RSS can count shared pages multiple times. PSS apportions shared pages across processes. If any process lacks PSS data, total `pss_kib` is `null`.
- `unix_version_http` measures local `GET /api/version` latency over a Unix socket. After one warm-up, the script opens a fresh connection for each of 30 sequential requests and reports the 50th and 95th percentiles (`p50_ms` and `p95_ms`) using the nearest-rank method. The measurement excludes LuCI, LAN and PS5 transfers.
- Optional `--wait-ready 60` waits up to 60 seconds before sampling. `poll_to_ready_ms` measures the interval from the start of polling to the first ready response. An already running service may respond immediately, so this value alone cannot establish cold start time.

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
cp out/ps5-manage-full_0.3.6-r1_all.ipk repo/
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

- `ps5-manage-doctor --dependencies` returns offline JSON even when the service is stopped. `D201` / `D202` indicate missing or unusable Python. `D203` / `D204` indicate a missing cryptography package or a failed import. `D205` only means the cached index lacks the package. `unknown` means there is insufficient local information to determine status.
- If SDK feeds are unavailable, use the direct build script. Install `python3-cryptography` from the matching target feed.
- For update errors, check the clock, certificates, DNS and proxy connectivity under **Settings and self-check**.
- Run `ps5-manage-doctor` to inspect service status and listeners. Gateway mode uses the independent nftables table `inet ps5guard` with support for builds without JSON output.
