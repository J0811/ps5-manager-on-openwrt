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

Manage your PS5, NAS, saves and network policy from LuCI. **ps5-manage-full 0.3.2-r1** bundles the LuCI interface, local API bridge and [wujiezero/ps5-manage v1.19.1](https://github.com/wujiezero/ps5-manage/tree/v1.19.1) in one OpenWrt package. This integration is independently maintained. See [NOTICE.md](NOTICE.md) for third-party components.

## Build and install

The target is OpenWrt 24.10.x with opkg, fw4 and LuCI with Lua compatibility. Check that the target feeds provide Python 3.11 or later, `python3-cryptography`, SQLite, OpenSSL and `nftables`. Allow space for Python, logs and the repository.

**Download a test build.** Open [Releases](https://github.com/J0811/ps5-manager-on-openwrt/releases), find the newest **Pre-release** and download one IPK under **Assets**. The `arm64-` and `x86_64-` prefixes identify the build runners. Both packages use `Architecture: all` and include the backend and LuCI. Verify the download against `SHA256SUMS` from the same release.

Only pushes to `beta` trigger automatic pre-releases. [GitHub Actions](https://github.com/J0811/ps5-manager-on-openwrt/actions/workflows/build-ipk.yml?query=branch%3Abeta) requires both IPKs to build and pass validation, plus four successful QEMU tests covering OpenWrt 24.10.5 and 24.10.8 on x86_64 and ARM64. See the [build guide](docs/BUILD.en.md#luci-compatibility-tests) for coverage of other versions.

**Build locally.** Run the following from the project root on Linux or macOS with Python 3.9 or later. The prepared source archive builds offline. The first build from a Git checkout also needs Git, curl and pip to fetch upstream sources and dependencies. See the [build guide](docs/BUILD.en.md) for SDK and feed options.

```sh
./build-ipk.sh
```

Copy the downloaded IPK or your local `out/ps5-manage-full_0.3.2-r1_all.ipk` to the router as `/tmp/ps5-manage-full.ipk`. Run the remaining commands on the router as root.

### Before upgrading

For a fresh installation, skip to [Install the package](#install-the-package). For an upgrade, first back up `/etc/config/ps5-manage`, `/etc/ps5-manage/` and `/srv/ps5-manage/`. Keep `ps5-manage-full` and its configuration installed. If the old standalone LuCI package is installed, remove it before installing the new IPK so that opkg can transfer ownership of the interface files.

```sh
if opkg list-installed | grep -q '^luci-app-ps5-manage '; then
    opkg remove luci-app-ps5-manage
fi
```

### Install the package

```sh
opkg update
opkg install /tmp/ps5-manage-full.ipk
```

In LuCI open **Services → PS5 Manage → 网络与端口**. Leave the router IPv4 address, subnet and device empty to follow the logical `lan` interface. The default ports are 8443 for administration, 5353 for DNS, 8080 for the repository and 9443 for the guide.

### Choose a network mode

Add a LAN management address manually under **PS5 主机**. Adding a console leaves the gateway policy unchanged. Select a mode under **网络与端口 → 网络模式**.

| Mode | When to use it | Target IPv4 address (`ps5_ip`) |
|---|---|---|
| 仅管理 `management` | Default for new installations. Use it when another gateway or OpenClash manages traffic | Ignored |
| 只读检查 `observe` | Check this router for conflicts without active scans. Policy changes, rollbacks and configuration restores are disabled | Optional. On demand, count this console's IPv4 connections outside the LAN in the router's local `conntrack` table |
| 网关控制 `gateway` | This router handles policy DNS, guide redirects and IPv4 access control | Required. Reserve the console's DHCP address and configure the allowlist under **访问策略** first |

Management and observation leave policy DNS off and install no gateway rules. In management mode you can save or roll back policies in advance. They take effect when you enable gateway control.

In observation mode open **概览** to see the local connection count. A zero count does not prove the PS5 is offline. Local records alone cannot tell you which gateway the PS5 uses or whether another gateway enforces its rules.

**Check the mode after upgrading.** If a legacy configuration omits `network_mode`, a nonempty `ps5_ip` retains gateway control. An empty address selects management. Gateway control blocks external destinations outside the allowlist for the specified console's IPv4 traffic through this router. Manage IPv6 separately.

## Access and upgrades

LuCI uses the current session and a local Unix socket. The direct management page at `https://<LAN-IP>:8443/` uses a separate password and a self-signed certificate by default. On a fresh installation, read the generated password as root.

```sh
cat /etc/ps5-manage/data/initial-password
```

Change it under **设置与自检 → 管理密码**. This removes the initial password file. Upgrades preserve existing credentials. Change any old shared default password promptly.

After upgrading from 0.1, review existing UCI values, clear obsolete sample addresses, check upstream DNS and reboot when convenient to remove leftover iptables rules. Keep the services on a trusted LAN.

## Features

- Overview and network pages show procd status, backup activity and editable network settings.
- **高级功能** provides NAS management with the console offline, PS5 and NAS libraries, manual and automatic save backups, version retention and restore. WebDAV and FTP are supported. SMB requires the optional Python `smbc` module. A writable NAS and reachable console are required for save backups.
- **设置与自检** manages notifications, configuration backups and outbound HTTP or SOCKS5 proxy settings. PS5 and NAS connections remain direct. Upgrade the server, guide and LuCI interface together through `ps5-manage-full`.
- Review policy and activity, export history by time range as CSV, download diagnostic logs as text, check repository updates and roll back individual files.

If the connection fails, open **设置与自检 → 本地环境诊断**. Firmware, LuCI and service details remain available when the backend is down. Compare the local backend and API bridge checks and follow the E101–E108 hints. Run `logread | grep -F 'ps5-manage LuCI'` to see bridge errors and the stage where they occurred.

The same page checks local OpenClash status, Fake-IP and DNS interception settings, port conflicts, firewall components, PS5 rules and kernel IPv6 support. Select **导出脱敏报告** to generate `ps5-manage-diagnostics.json` in the browser. The report includes versions, components and check results. It excludes addresses, accounts, keys, raw configuration and logs.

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
