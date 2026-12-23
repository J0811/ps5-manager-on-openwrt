<div align="center">

<img src="https://raw.githubusercontent.com/J0811/ps5-manager-on-openwrt/main/docs/icon/icon.png" alt="ps5-manager-on-openwrt" width="160" />

#  PS5 Manage for OpenWrt / LuCI

 [简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md)

一个可运行在 OpenWrt 上的 [PS5管家  (PS5 Manage)](https://github.com/wujiezero/ps5-manage) 客户端

[![License](https://img.shields.io/github/license/J0811/ps5-manager-on-openwrt?style=flat-square&color=brightgreen)](LICENSE)
[![Release](https://img.shields.io/github/v/release/J0811/ps5-manager-on-openwrt?style=flat-square)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![Downloads](https://img.shields.io/github/downloads/J0811/ps5-manager-on-openwrt/total?style=flat-square)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-18.06%2B-00B5E2?style=flat-square&logo=openwrt&logoColor=white)](https://openwrt.org/)

</div>

## 简介

让 OpenWrt 路由器作为 PS5 的网络侧路由：策略 DNS、网关隔离、插件仓库、
PS5 文件/NAS/游戏库/金手指/存档管理，全部在原生 Lua LuCI 页面里完成，
不是 iframe。

> 本项目是独立的集成/打包项目，不是上游官方项目。后端、协议与原始 Web UI
> 来自上游，详见 [NOTICE](NOTICE) 与上游仓库。

---

## 功能

- **原生 LuCI 页面**（Lua LuCI，无 iframe）：概览、访问策略、网络活动、
  PS5 主机、插件仓库、高级功能、设置。
- **API 桥**：`/cgi-bin/luci/admin/services/ps5-manage/api`，受 LuCI 登录保护，
  把 JSON/二进制请求转发到本机后端 `https://<router>:8443`。
- **PS5 主机**：扫描、接入仓库、安装/停止载荷、自动加载、电源
  （唤醒/待机/配对/关机）、升级、账号。
- **插件仓库**：目录、上游镜像检查/应用/回滚、上传 `.elf`/`.bin`、编辑、删除。
- **访问策略**：域名白名单、受控网段、上游 DNS、回滚。
- **网络活动**：DNS/服务事件、按天统计、Top 拦截、服务日志。
- **高级功能**：PS5 文件、NAS 传输、游戏库、金手指、存档、PS5 账号。
- **设置**：自检、备份/恢复、服务/宿主更新、通知渠道、管理密码。

## 架构

```
PS5 / 局域网客户端
      │  DNS :53（重定向）/ HTTPS :443（DNAT）
      ▼
OpenWrt 路由器
  ├── ps5-manage-full   后端：策略 DNS、网关、宿主、仓库（8443/9443/5353/8080）
  └── luci-app-ps5-manage  原生 LuCI 页面 + /api 桥
```

- `ps5-manage-full` 是后端包，按目标架构编译；
- `luci-app-ps5-manage` 是 `Architecture: all`（Lua controller、view、JS、
  menu.d、ACL）；
- LuCI 桥由路由器本机调用后端，走后端的 local-trust 路径，不需要二次登录。

## 依赖

- OpenWrt 24.10.x，**Lua LuCI**（`luci-base`、`luci-compat`），例如仍使用
  `/usr/lib/lua/luci/controller` 的 BleachWrt / immortalwrt；
- `ps5-manage-full` 依赖：`python3`、`python3-sqlite3`、`python3-openssl`、
  `nftables-nojson` 或 `iptables`、`conntrack`、`openssl-util`、`curl`、
  `python3-cryptography`；
- 同一局域网内、路由器可达的 PS5。

## 编译

详细构建说明见 [docs/BUILD.md](docs/BUILD.md)。

### x86_64（测试 VM / x86 路由器）

```sh
./sdk-container.sh create
./sdk-container.sh init
./sdk-container.sh build
ls -l out/*.ipk
```

输出：

- `out/ps5-manage-full_<ver>_x86_64.ipk`
- `out/luci-app-ps5-manage_<ver>_x86_64.ipk`（或下面的 `_all` 包）

### aarch64（N1 / armsr-armv8）

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
ls -l out/*.ipk
```

默认目标：`openwrt/sdk:armsr-armv8-24.10.5`（`aarch64_cortex-a53`）。
如果设备子目标不同：

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:<target>-<subtarget>-24.10.5 ./build-arm64.sh build
```

先确认设备的包架构：

```sh
opkg print-architecture
```

### 只编 LuCI 包（`Architecture: all`）

```sh
./luci-app-ps5-manage/build-ipk.sh
ls -l out/luci-app-ps5-manage_*_all.ipk
```

## 安装

在路由器上：

```sh
opkg install ps5-manage-full_*.ipk
opkg install luci-app-ps5-manage_*_all.ipk

/etc/init.d/ps5-manage enable
/etc/init.d/ps5-manage start
```

然后打开 LuCI：

- **服务 → PS5 Manage**
- 后端管理 UI：`https://<router>:8443/`（临时密码 `ps5manage2026`，
  在 **设置 → 管理密码** 里修改）

## 自建 opkg 仓库

让别人从你的仓库安装：

```sh
mkdir -p repo && cp out/*.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

客户端路由器：

```sh
cat >> /etc/opkg/customfeeds.conf <<'CONF'
src/gz ps5-manage https://your.domain/ps5-manage
CONF
opkg update
opkg install luci-app-ps5-manage
```

每次重新编译后同步更新 `Packages`/`Packages.gz`。

## 配置

- UCI：`/etc/config/ps5-manage`
- 后端配置：`/etc/ps5-manage/config.toml`
- 数据：`/etc/ps5-manage/data`
- TLS：`/etc/ps5-manage/tls`
- 仓库：`/srv/ps5-manage`
- 管理 UI：`https://<router>:8443/`
- LuCI：`服务 → PS5 Manage`

检查更新需要出站 HTTPS。如果路由器不能直连 GitHub，给 `ps5-manage`
服务设置 `HTTPS_PROXY`（例如 OpenClash 的 HTTP 代理端口）后重启。

## 上游鸣谢

- 后端 / 原始 Web UI / 载荷协议：
  [wujiezero/ps5-manage](https://github.com/wujiezero/ps5-manage)
- 本仓库：OpenWrt 打包、原生 Lua LuCI 页面、API 桥、构建脚本与文档。

详见 [NOTICE](NOTICE)。

## 许可证

本仓库的集成/打包代码使用 MIT；上游派生部分遵循上游项目条款。
详见 [LICENSE](LICENSE)。

## 免责声明

本项目用于管理你自己的 PS5 和你自己的网络。破解、载荷与网络重定向可能
违反你所在地区的法律、保修或服务条款。使用风险自负。作者不对任何损坏、
封禁、数据丢失或法律后果负责。
