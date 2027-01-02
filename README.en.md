<div align="center">

<img src="docs/icon/icon.png" alt="ps5-manager-on-openwrt" width="160" />

# PS5 Manage for OpenWrt / LuCI

[简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md)

A [PS5 Manage](https://github.com/wujiezero/ps5-manage) client for OpenWrt

[![License](https://img.shields.io/github/license/J0811/ps5-manager-on-openwrt?style=flat-square&color=brightgreen)](LICENSE)
[![Release](https://img.shields.io/github/v/release/J0811/ps5-manager-on-openwrt?style=flat-square&include_prereleases)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![Downloads](https://img.shields.io/github/downloads/J0811/ps5-manager-on-openwrt/total?style=flat-square)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-24.10.x-00B5E2?style=flat-square&logo=openwrt&logoColor=white)](https://openwrt.org/)

</div>

## Introduction

Manage your PS5, NAS, saves and network policy from LuCI. **ps5-manage-full 0.3.6-r1** bundles the LuCI interface, local API bridge and [wujiezero/ps5-manage v1.19.1](https://github.com/wujiezero/ps5-manage/tree/v1.19.1) in one OpenWrt package. This integration is independently maintained. See [NOTICE.md](NOTICE.md) for third-party components.

## Interface language

The PS5 Manage pages in LuCI and the standalone web interface both follow the router’s **LuCI language setting**. The plugin no longer has a language selector. To change languages, save and apply your choice in LuCI, then reload both pages. The plugin leaves LuCI’s global settings unchanged and ignores the old `ps5_language` cookie. You can leave that cookie in place.

When LuCI is set to **Auto**, it checks the languages sent by your browser in order and uses the first one registered in LuCI. The plugin supports Simplified Chinese, English and Japanese. All Chinese variants, including `zh-CN` and `zh-TW`, use Simplified Chinese. Both interfaces fall back to English if there’s no match or the plugin doesn’t support the selected language.

The IPK includes the translations for offline use. Logs and errors from devices or upstream services may appear in their original language.

## Build and install

The target is OpenWrt 24.10.x with opkg, fw4 and LuCI with Lua compatibility. Check that the target feeds provide Python 3.11 or later, `python3-cryptography`, SQLite, OpenSSL and `nftables`. Allow space for Python, logs and the repository.

Open one **Pre-release** on [Releases](https://github.com/J0811/ps5-manager-on-openwrt/releases). Download `SHA256SUMS` and choose files from the same **Assets** list. [Back up first](#before-upgrading) if you are upgrading.

- **Terminal** — Download `install.sh`. The installer fetches and verifies the matching IPK. This is the recommended method for first installs or a missing dependency.
- **LuCI** — Choose one IPK prefixed with `arm64-` or `x86_64-` and verify it against the checksums before uploading. Both are `Architecture: all` packages containing the backend and LuCI. Direct uploads require opkg to find dependencies on the device or its configured feeds.

Only pushes to `beta` trigger automatic pre-releases. [GitHub Actions](https://github.com/J0811/ps5-manager-on-openwrt/actions/workflows/build-ipk.yml?query=branch%3Abeta) requires both IPKs to build and pass validation, plus four successful QEMU tests covering OpenWrt 24.10.5 and 24.10.8 on x86_64 and ARM64. See the [build guide](docs/BUILD.en.md#luci-compatibility-tests) for coverage of other versions.

**Build locally.** Run the following from the project root on Linux or macOS with Python 3.9 or later. The prepared source archive builds offline. The first build from a Git checkout also needs Git, curl and pip to fetch upstream sources and dependencies. See the [build guide](docs/BUILD.en.md) for SDK and feed options.

```sh
./build-ipk.sh
```

The local build produces `out/ps5-manage-full_0.3.6-r1_all.ipk`. The [build guide](docs/BUILD.en.md#generate-the-installer) explains how to generate a matching local installer. Run the remaining commands as root on the router.

### Before upgrading

For a fresh installation, skip to [Install the package](#install-the-package). For an upgrade, first back up `/etc/config/ps5-manage`, `/etc/ps5-manage/` and `/srv/ps5-manage/`. Keep `ps5-manage-full` and its configuration installed. If the old standalone LuCI package is installed, remove it before installing the new IPK so that opkg can transfer ownership of the interface files.

```sh
if opkg list-installed | grep -q '^luci-app-ps5-manage '; then
    opkg remove luci-app-ps5-manage
fi
```

### Install the package

Choose one method. In **LuCI → System → Software**, update the package lists and upload the verified IPK to install it directly.

**To use the release installer**, copy `install.sh` and `SHA256SUMS` to the same directory on the router. From that directory, verify the script and run the local checks. The last command asks for confirmation before installing.

```sh
sum=$(sha256sum install.sh) && grep -Fx "$sum" SHA256SUMS &&
    sh install.sh --check &&
    sh install.sh
```

`--check` makes no network requests and installs nothing. If you downloaded the matching IPK as `/tmp/ps5-manage-full.ipk`, replace the last line with `sh install.sh --ipk /tmp/ps5-manage-full.ipk`. This works offline when dependencies are already installed.

The installer uses configured feeds first. Only verified official OpenWrt 24.10.5 or 24.10.8 `aarch64_generic` builds can use a mirror to obtain a missing `python3-cryptography` package. The installer checks the official index signature and the pinned SHA-256, leaving feed settings unchanged. This fallback expires on **2027-04-01 at 00:00 UTC**. If your device is ineligible or verification fails, wait for the matching feed to recover or obtain an updated installer. Keep dependency checks enabled.

**To install directly with opkg**, copy the verified IPK to `/tmp/ps5-manage-full.ipk` and run the following commands.

```sh
opkg update && opkg install /tmp/ps5-manage-full.ipk
```

In LuCI open **Services → PS5 Manage → Network and ports**. Leave the router IPv4 address, subnet and device empty to follow the logical `lan` interface. New installations use `8443` for administration, `15353` for policy DNS, `8080` for the repository and `9443` for the guide. **Upgrades honor explicit ports in retained UCI settings, including the old `5353` value.** If the old configuration was untouched, opkg may install the new default. Check the port after upgrading. Select **Check port** to check TCP and UDP separately for policy DNS. If a port is busy, you can accept the suggested port, then save and apply.

### Choose a network mode

Add a LAN management address manually under **PS5 consoles**. Adding a console leaves the gateway policy unchanged. Select a mode under **Network and ports → Network mode**.

| Mode | When to use it | Target IPv4 address (`ps5_ip`) |
|---|---|---|
| Management only `management` | Default for new installations. Use it when another gateway or OpenClash manages traffic | Ignored |
| Read-only checks `observe` | Check this router for conflicts without active scans. Policy changes, rollbacks and configuration restores are disabled | Optional. On demand, count this console's IPv4 connections outside the LAN in the router's local `conntrack` table |
| Gateway control `gateway` | This router applies the selected controls to the console's IPv4 traffic | Required. Reserve the console's DHCP address and configure **Access policy** before enabling the IPv4 allowlist |

Management and observation leave policy DNS off and install no gateway rules. In management mode you can save or roll back policies in advance. They take effect when you enable gateway control.

In observation mode open **Overview** to see the local connection count. A zero count does not prove the PS5 is offline. Local records alone cannot tell you which gateway the PS5 uses or whether another gateway enforces its rules.

**Check the mode after upgrading.** If a legacy configuration omits `network_mode`, a nonempty `ps5_ip` retains gateway control. An empty address selects management. If a single-interface N1 running OpenClash already handles the PS5's DNS and routing, use management or observation on a separate device running this plugin.

Gateway mode has three independent switches. All default to on and at least one must stay on. They apply only to the selected PS5's IPv4 traffic through this router. Manage IPv6 separately.

| Switch | Effect when enabled |
|---|---|
| Policy DNS `gateway_dns` | Redirect TCP and UDP port 53 queries to local policy DNS. Avoid overlapping interception by OpenClash |
| Guide redirect `gateway_manual` | Redirect TCP port 443 on the router's LAN address to the guide. The guide port remains directly accessible with this switch off |
| IPv4 allowlist `gateway_filter` | Block external destinations outside the allowlist. With policy DNS off, only static IPv4 addresses and subnets work. Domain entries have no effect |

### Check and recover network settings

Open **Network diagnostics** to see separate packet counts for DNS, guide and forwarding rules, plus local IPv6 forwarding, default route and LAN router advertisement (RA) settings. A DNS hit alone cannot confirm the PS5 routes external connections through this device. The main router may advertise an IPv6 route independently.

The plugin checks its network settings when the service starts or reloads. If a gateway error persists for 20 seconds or the service is still unavailable after about 75 seconds, it tries to restore the last verified settings. Automatic recovery keeps gateway control off in management and observation modes. Manual recovery under **Network and ports → Restore last working settings** may re-enable it. Recovery covers only the plugin's network and port settings. Traffic may pass unfiltered during a failure.

## Access and upgrades

LuCI uses the current session and a local Unix socket. The direct management page at `https://<LAN-IP>:8443/` uses a separate password and a self-signed certificate by default. On a fresh installation, read the generated password as root.

```sh
cat /etc/ps5-manage/data/initial-password
```

Change it under **Settings and self-check → Admin password**. This removes the initial password file. Upgrades preserve existing credentials. Change any old shared default password promptly.

After upgrading from 0.1, review existing UCI values, clear obsolete sample addresses, check upstream DNS and reboot when convenient to remove leftover iptables rules. Keep the services on a trusted LAN.

## Features

- Overview and network pages show procd status, backup activity and editable network settings.
- **Advanced features** provides NAS management with the console offline, PS5 and NAS libraries, manual and automatic save backups, version retention and restore. WebDAV and FTP are supported. SMB requires the optional Python `smbc` module. A writable NAS and reachable console are required for save backups.
- **Settings and self-check** manages notifications, configuration backups and outbound HTTP or SOCKS5 proxy settings. PS5 and NAS connections remain direct. Upgrade the server, guide and LuCI interface together through `ps5-manage-full`.
- Review policy and activity, export history by time range as CSV, download diagnostic logs as text, check repository updates and roll back individual files.

## Proxy by task

Open **Network proxy** under **Settings and self-check** in LuCI or **Settings** in the standalone web interface. Service and WebKit version checks, plugin index requests, downloads and notifications inherit the global setting by default. **Direct checks, auto proxy for downloads** sets the first three to direct and selects a local proxy for downloads. It leaves notifications unchanged. Test each connection, then save. Channels with proxy use disabled always connect directly.

Automatic selection checks OpenClash, PassWall, PassWall2, Nikki (Mihomo) and HomeProxy (sing-box) in that order. It only uses local HTTP or SOCKS5 listeners whose process and protocol the router can verify. If a required global, automatic or named proxy is unavailable, the affected request fails. You can also configure HTTP or SOCKS5 manually in the global settings. Transparent proxies can still intercept direct connections. These settings leave PS5, NAS and local repository connections unchanged.

## Scheduled plugin updates

Open **Plugin repository → Plugin update schedule** in LuCI or the standalone web interface. The default is **Manual checks only**. The existing service runs the schedule even when the page is closed. No extra daemon is required.

1. Choose **Check on a schedule and notify** or **Check and sync to the local repository**. For sync, select each plugin you want to update. **Sync updates only the router’s repository. It never installs or runs plugins on your PS5.**
2. Under **Settings and self-check → Notification channels**, select **Plugin update summary** (`plugin.updates`) for each enabled channel you want to use. Each run combines results and suppresses duplicates. Webhook, Bark, ntfy and Telegram are supported. For email, use a webhook relay. There is no built-in SMTP client.
3. Choose an interval of 6, 12, 24, 48 or 168 hours (default 24) and select **Save schedule**. The first check runs one interval later. Select **Run schedule now** to apply the saved check or sync settings immediately.

Scheduled checks and automatic sync use the built-in mirror and respect the separate proxy settings for the index and downloads. Automatic sync requires a unique exact match, a higher stable numeric version and a verified SHA-256 checksum. Review ambiguous matches, pre-releases and unknown versions manually. After replacing a file manually or rolling back, select the plugin again and save to resume syncing. Custom GitHub sources for uploads are not yet supported.

The router stores the schedule and run status in `/etc/ps5-manage/data/plugin-auto.json`. Configuration backups exported from the management interface exclude this file.

## Diagnostics and maintenance

Select **Settings and self-check → Local diagnostics → Check dependencies** or run `ps5-manage-doctor --dependencies` to check the package architecture, free space, Python, cryptography and cached feed index offline. D205 means the cached index lacks the package. Leave a working installation in place.

If the connection fails, open **Settings and self-check → Local diagnostics**. Firmware, LuCI and service details remain available when the backend is down. Compare the local backend and API bridge checks and follow the E101–E108 hints. Run `logread | grep -F 'ps5-manage LuCI'` to see bridge errors and the stage where they occurred.

**Network diagnostics** also shows local OpenClash status, signs of transparent proxy settings, Fake-IP, DNS interception and port conflicts. Select **Export redacted report** to generate `ps5-manage-diagnostics.json` in the browser. The report includes versions, components and check results. It excludes packet counts, addresses, accounts, keys, raw configuration and logs.

To compare resource use across versions, follow the [performance baseline guide](docs/BUILD.en.md#performance-baseline) to sample CPU, memory and local API latency with `scripts/benchmark-openwrt.py`.

Run `ps5-manage-doctor` on the router for diagnostics. Developers can compare the pinned revision with upstream tags using `./prepare.sh --check`.

## Upstream credit

[wujiezero/ps5-manage](https://github.com/wujiezero/ps5-manage) provides the backend, original web UI and payload protocol. This repository provides the OpenWrt packaging, native Lua LuCI pages, API bridge, build scripts and documentation.

See [NOTICE](NOTICE) for details.

## License

The integration and packaging code in this repository uses the MIT license. Upstream components retain their own license terms. See [LICENSE](LICENSE).

## Disclaimer

This project is for managing your own PS5 on your own network. Jailbreaking,
payloads and network redirection may violate laws, warranties or terms of
service in your region. Use at your own risk. The authors are not responsible
for any damage, ban, data loss or legal consequence.
