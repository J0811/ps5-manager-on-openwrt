> [简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md)

# PS5 Manage for OpenWrt / LuCI

Native LuCI pages and OpenWrt packaging for
[wujiezero/ps5-manage](https://github.com/wujiezero/ps5-manage).

This project lets an OpenWrt router act as a PS5 network side-router: policy DNS,
gateway isolation, payload repository, PS5 file/NAS/library/cheat/save tools —
all managed from a native Lua LuCI page, not an iframe.

> This is an independent integration/packaging project, not the upstream
> project. See [NOTICE](NOTICE) and the upstream repository for the
> backend, protocol and original web UI.

---

## Features

- **Native LuCI pages** (Lua LuCI, no iframe): overview, policy, activity,
  PS5 hosts, repository, advanced tools, settings.
- **API bridge**: `/cgi-bin/luci/admin/services/ps5-manage/api` proxies
  JSON/binary requests to the local backend on `https://<router>:8443`,
  behind the LuCI login.
- **PS5 hosts**: scan, attach repository, install/stop payloads, autoload,
  power (wake/standby/pair/shutdown), upgrade, profile.
- **Repository**: catalog, upstream mirror check/apply/rollback, upload
  `.elf`/`.bin`, edit and delete.
- **Policy**: domain allow-list, controlled subnets, upstream DNS, rollback.
- **Activity**: DNS/service events, per-day stats, top blocked, service logs.
- **Advanced**: PS5 files, NAS transfers, game library, cheats, saves,
  PS5 account profile.
- **Settings**: self-check, backup/restore, service/host updates, notify
  channels, admin password.

## Architecture

```
PS5 / LAN clients
      │  DNS :53 (redirected) / HTTPS :443 (DNAT)
      ▼
OpenWrt router
  ├── ps5-manage-full   backend: policy DNS, gateway, host, repo (8443/9443/5353/8080)
  └── luci-app-ps5-manage  native LuCI pages + /api bridge
```

- `ps5-manage-full` is the backend package (architecture-specific).
- `luci-app-ps5-manage` is `Architecture: all` (Lua controller, views, JS,
  menu.d, ACL).
- The LuCI bridge calls the backend from the router itself, so the backend's
  local-trust path is used; no second login inside LuCI.

## Requirements

- OpenWrt 24.10.x with **Lua LuCI** (`luci-base`, `luci-compat`) — e.g.
  BleachWrt / immortalwrt builds that still use `/usr/lib/lua/luci/controller`.
- `ps5-manage-full` dependencies: `python3`, `python3-sqlite3`,
  `python3-openssl`, `nftables-nojson` or `iptables`, `conntrack`,
  `openssl-util`, `curl`, `python3-cryptography`.
- A PS5 on the same LAN, reachable from the router.

## Build

See [docs/BUILD.md](docs/BUILD.md) for details.

### x86_64 (test VM / x86 router)

```sh
./sdk-container.sh create
./sdk-container.sh init      # first time: setup.sh + feeds + defconfig
./sdk-container.sh build
ls -l out/*.ipk
```

Outputs:

- `out/ps5-manage-full_<ver>_x86_64.ipk`
- `out/luci-app-ps5-manage_<ver>_x86_64.ipk` (or build `_all` with the script below)

### aarch64 (N1 / armsr-armv8)

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
ls -l out/*.ipk
```

Default target: `openwrt/sdk:armsr-armv8-24.10.5` (`aarch64_cortex-a53`).
If your device uses a different subtarget:

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:<target>-<subtarget>-24.10.5 ./build-arm64.sh build
```

Check the device's package architecture first:

```sh
opkg print-architecture
```

### LuCI app only (`Architecture: all`)

The LuCI package is independent of the target architecture:

```sh
./luci-app-ps5-manage/build-ipk.sh
ls -l out/luci-app-ps5-manage_*_all.ipk
```

## Install

On the router:

```sh
opkg install ps5-manage-full_*.ipk
opkg install luci-app-ps5-manage_*_all.ipk

/etc/init.d/ps5-manage enable
/etc/init.d/ps5-manage start
```

Then open LuCI:

- **Services → PS5 Manage**
- Backend admin UI: `https://<router>:8443/` (temporary password
  `ps5manage2026`; change it in **Settings → Admin password**).

## Custom opkg repository

Publish your own build so other users can install it from your repo:

```sh
# 1. Put the .ipk files in a directory served over HTTP(S)
mkdir -p repo && cp out/*.ipk repo/

# 2. Build the index
opkg-make-index repo > repo/Packages
gzip -k repo/Packages

# 3. On the client router
cat >> /etc/opkg/customfeeds.conf <<'CONF'
src/gz ps5-manage https://your.domain/ps5-manage
CONF
opkg update
opkg install luci-app-ps5-manage
```

Keep `Packages`/`Packages.gz` in sync whenever you rebuild.

## Configuration

- UCI: `/etc/config/ps5-manage`
- Backend config: `/etc/ps5-manage/config.toml`
- Data: `/etc/ps5-manage/data`
- TLS: `/etc/ps5-manage/tls`
- Repository: `/srv/ps5-manage`
- Admin UI: `https://<router>:8443/`
- LuCI: `Services → PS5 Manage`

The update check needs outbound HTTPS. If the router cannot reach GitHub
directly, set `HTTPS_PROXY` for the `ps5-manage` service (for example the
OpenClash HTTP proxy port) and restart it.

## Upstream credit

- Backend / original web UI / payload protocol:
  [wujiezero/ps5-manage](https://github.com/wujiezero/ps5-manage)
- This repository: OpenWrt packaging, native Lua LuCI pages, API bridge,
  build scripts and documentation.

See [NOTICE](NOTICE) for details.

## License

MIT for the integration/packaging code in this repository; upstream-derived
parts remain under the upstream project's terms. See [LICENSE](LICENSE).

## Disclaimer

This project is for managing your own PS5 on your own network. Jailbreaking,
payloads and network redirection may violate laws, warranties or terms of
service in your region. Use at your own risk. The authors are not responsible
for any damage, ban, data loss or legal consequence.
