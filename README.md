<div align="center">

<img src="docs/icon/icon.png" alt="ps5-manager-on-openwrt" width="160" />

# PS5 Manage for OpenWrt / LuCI

[简体中文](README.md) · [English](README.en.md) · [日本語](README.ja.md)

一个可运行在 OpenWrt 上的 [PS5 管家 (PS5 Manage)](https://github.com/wujiezero/ps5-manage) 客户端

[![License](https://img.shields.io/github/license/J0811/ps5-manager-on-openwrt?style=flat-square&color=brightgreen)](LICENSE)
[![Release](https://img.shields.io/github/v/release/J0811/ps5-manager-on-openwrt?style=flat-square&include_prereleases)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![Downloads](https://img.shields.io/github/downloads/J0811/ps5-manager-on-openwrt/total?style=flat-square)](https://github.com/J0811/ps5-manager-on-openwrt/releases)
[![OpenWrt](https://img.shields.io/badge/OpenWrt-24.10.x-00B5E2?style=flat-square&logo=openwrt&logoColor=white)](https://openwrt.org/)

</div>

## 简介

在 OpenWrt 上通过 LuCI 管理 PS5、NAS、存档和访问策略。**ps5-manage-full 0.3.6-r1** 将后端服务、原版 Web 管理页、LuCI 界面和本地 API 桥合并在一个 IPK 中。上游版本固定为 [wujiezero/ps5-manage v1.19.1](https://github.com/wujiezero/ps5-manage/tree/v1.19.1)。第三方组件见 [NOTICE.md](NOTICE.md)。

## 界面语言

PS5 Manage 的 LuCI 页面和独立 Web 管理页都跟随路由器的 **LuCI 语言设置**，插件内不再提供语言选择器。在 LuCI 中修改语言，保存并应用后，刷新两个页面即可。插件不会改写 LuCI 的全局设置。旧版的 `ps5_language` Cookie 已不再生效，无需手动清除。

LuCI 设为「自动」时，按浏览器发送的语言顺序，使用首个在 LuCI 中登记的语言。插件支持简体中文、英文和日文。中文地区设置（包括 `zh-CN` 和 `zh-TW`）统一显示简体中文。没有匹配项或插件不支持所选语言时，显示英文。

翻译已内置在 IPK 中，可离线使用。日志和设备或上游服务返回的错误可能保留原文。

## 快速安装

目标环境为 OpenWrt 24.10.x、opkg、fw4 和带 Lua 兼容层的 LuCI。请确认软件源有对应架构的 Python 3.11 或更新版本、`python3-cryptography`、`python3-sqlite3`、`python3-openssl` 和 `nftables` 等依赖。预留 Python 运行环境和后续日志、仓库所需的存储空间。

从 [Releases](https://github.com/J0811/ps5-manager-on-openwrt/releases) 的同一份 **Pre-release → Assets** 下载 `SHA256SUMS`，再根据安装方式选择文件。升级前请先[备份配置](#从旧版升级)。

- **终端安装**。下载 `install.sh`，助手会按设备架构下载并校验本版 IPK。建议在首次安装或软件源缺包时使用。
- **LuCI 安装**。下载 `arm64-` 或 `x86_64-` 开头的一个 IPK，按清单校验后上传。两个包均为 `Architecture: all`，各自包含后端和 LuCI。直接上传由 opkg 解析依赖，要求依赖已安装或软件源可提供。

只有推送到 `beta` 才会触发自动预发布。[GitHub Actions](https://github.com/J0811/ps5-manager-on-openwrt/actions/workflows/build-ipk.yml?query=branch%3Abeta) 要求两个架构的构建和验包都成功，且 OpenWrt 24.10.5、24.10.8 在 x86_64 和 ARM64 上的四组 QEMU 测试全部通过。其他版本的测试范围见[构建指南](docs/BUILD.md#luci-兼容性测试)。

**自行打包**。使用预置源码包时，在 macOS 或 Linux 上解压，进入包含 `build-ipk.sh` 的目录，用 Python 3.9 或更新版本离线打包。从 Git 仓库首次构建还需要 Git、curl 和 pip 来准备上游源码。

```sh
sh ./build-ipk.sh
```

本地生成的包是 `out/ps5-manage-full_0.3.6-r1_all.ipk`。如需配套的本地安装助手，请按[构建指南](docs/BUILD.md#生成安装助手)生成。后续命令在路由器上以 root 身份执行。

### 从旧版升级

全新安装可直接跳到[安装单包](#安装单包)。升级前请备份 `/etc/config/ps5-manage`、`/etc/ps5-manage/` 和 `/srv/ps5-manage/`，并等待正在进行的传输或备份结束。

**保留 `ps5-manage-full` 和原有配置**。如果装过独立的 LuCI 包，先移除它，避免与新包中的页面、脚本和权限文件冲突。

```sh
if opkg list-installed | grep -q '^luci-app-ps5-manage '; then
    opkg remove luci-app-ps5-manage
fi
```

若移除失败，请先检查 opkg 提示的依赖关系。旧包成功移除后再安装新版，无需强制覆盖。

### 安装单包

三种方式任选其一。通过 LuCI 安装时，在 **系统 → 软件包** 更新列表后上传校验过的 IPK 即可。

**使用发布版助手**时，将 `install.sh` 和 `SHA256SUMS` 放入路由器上的同一目录，进入该目录执行以下命令。命令会先核对脚本摘要，再做离线预检，最后提示是否继续安装。

```sh
sum=$(sha256sum install.sh) && grep -Fx "$sum" SHA256SUMS &&
    sh install.sh --check &&
    sh install.sh
```

`--check` 不联网、不安装。若已另行下载本版 IPK 并保存为 `/tmp/ps5-manage-full.ipk`，可将最后一行换为 `sh install.sh --ipk /tmp/ps5-manage-full.ipk`。依赖齐全时可以离线安装。

助手优先使用当前软件源。仅当官方 OpenWrt 24.10.5 或 24.10.8 的已验证 `aarch64_generic` 固件确实缺少 `python3-cryptography` 时，才从镜像补齐这一项。助手会验证官方签名索引和固定的 SHA-256，不改软件源设置。此备用方案将于 **2027-04-01 00:00 UTC** 到期。若设备不符合条件或校验失败，请等待匹配的软件源恢复或使用新版助手，切勿跳过依赖检查。

**直接使用 opkg** 时，将校验过的 IPK 保存为 `/tmp/ps5-manage-full.ipk` 后执行以下命令。

```sh
opkg update && opkg install /tmp/ps5-manage-full.ipk
```

登录 **LuCI → 服务 → PS5 Manage → 网络与端口**。路由器 LAN 地址、网段和设备留空时，从逻辑接口 `lan` 自动获取。新装默认使用管理页 `8443`、策略 DNS `15353`、仓库 `8080` 和用户手册 `9443`。**升级时沿用所保留的 UCI 配置中显式指定的端口，包括旧版的 `5353`。** 未经修改的旧版默认配置可能由 opkg 更新为新默认值，升级后请核对端口。 点击 **检测端口** 可分别检查策略 DNS 的 TCP 和 UDP 占用。若有冲突，可采用推荐端口，再保存并应用。

### 选择网络模式

在 **PS5 主机** 中手动添加局域网内的管理地址。添加主机不会启用网关策略。请在 **网络与端口 → 网络模式** 中选择本机的职责。

| 模式 | 适用场景 | 检查或策略目标 IPv4 地址（`ps5_ip`） |
|---|---|---|
| 仅管理 `management` | 新安装的默认模式。适合由其他网关或 OpenClash 管理流量的用户 | 忽略此项 |
| 只读检查 `observe` | 排查本机网络冲突，不主动扫描。禁止修改或回滚访问策略、恢复配置备份 | 可选。填写后，按需读取本机 `conntrack`，统计该主机发往局域网外的 IPv4 连接 |
| 网关控制 `gateway` | 本机按所选开关处理目标主机的 IPv4 流量 | 必填。先为 PS5 保留 DHCP 地址，启用 IPv4 限制前请在 **访问策略** 配置白名单 |

仅管理和只读检查均不启动策略 DNS，也不安装网关规则。仅管理模式下可以预先保存或回滚访问策略，切换到网关控制后生效。

只读检查模式下，可在 **概览** 查看本机可见的连接数。连接数为零不代表 PS5 离线。仅凭本机记录无法判断 PS5 使用了哪个网关，也无法确认其他网关的规则是否生效。

**升级时请核对模式。** 旧配置中没有 `network_mode` 时，`ps5_ip` 非空会沿用网关控制，留空则使用仅管理。若 N1 单臂旁路由和 OpenClash 已负责 PS5 的 DNS 和分流，建议另一台运行插件的设备选择仅管理或只读检查。

网关控制有三个独立开关，默认全部开启，至少保留一项。仅处理经过本机的指定 PS5 的 IPv4 流量。IPv6 需另行管理。

| 开关 | 启用后的作用 |
|---|---|
| 策略 DNS `gateway_dns` | 将 TCP 和 UDP 的 53 端口查询转到本机策略 DNS。请避免与 OpenClash 重复接管 |
| 用户手册重定向 `gateway_manual` | 将发往本机 LAN 地址的 TCP 443 转到手册服务。关闭后仍可直接访问手册端口 |
| IPv4 白名单限制 `gateway_filter` | 拦截白名单外的外网目标。关闭策略 DNS 后只按静态 IPv4 地址和网段放行，域名白名单不生效 |

### 检查与恢复网络配置

在 **网络诊断** 分别查看 DNS、手册和转发规则的命中数，以及本机 IPv6 转发、默认路由和 LAN 路由器通告（RA）配置。仅 DNS 命中无法证明 PS5 的外网连接经过本机。主路由也可能向 PS5 通告 IPv6 路由。

服务启动或重新加载时会验证本插件的网络设置。网关错误持续 20 秒或服务约 75 秒仍未就绪时，插件会尝试恢复上次验证通过的配置。仅管理和只读检查不会因此自动切回网关控制。也可在 **网络与端口 → 恢复上次有效配置** 手动恢复，注意旧配置可能重新启用网关。恢复只覆盖本插件的网络与端口设置，无法保证故障期间持续拦截流量。

### 登录与升级

LuCI 使用当前登录会话，通过本地 Unix 套接字连接服务。直接打开概览中的后端管理页 `https://<路由器 LAN 地址>:8443/` 需要独立密码。首次启动会生成自签名证书和随机密码，在路由器上用 root 读取密码。

```sh
cat /etc/ps5-manage/data/initial-password
```

在 **设置与自检 → 管理密码** 修改后，初始密码文件会删除。升级保留已有密码。如果沿用旧版的公开密码，请尽快修改。管理端口仅供可信局域网使用。

从 0.1 升级后核对保留的 UCI 地址和端口，删除旧的示例地址即可恢复自动检测。核对访问策略里的上游 DNS。旧版的 iptables 规则可能仍在内存中，建议在方便时重启路由器。

## 功能入口

| LuCI 页面 | 可执行的操作 |
|---|---|
| 概览、网络与端口 | 查看 procd 服务、版本和备份状态，配置地址、端口与启用状态 |
| 高级功能 → NAS | PS5 离线时管理连接、查看读写权限、浏览和上传文件。主机在线后可发起传输 |
| 高级功能 → 游戏库 | 分别扫描 PS5 和 NAS 目录，查看封面、名称、大小及扫描错误 |
| 高级功能 → 存档 | 手动备份到 NAS、按游戏退出或定时备份、设置版本保留数、查看和恢复历史版本 |
| 设置与自检 | 配置 HTTP 或 SOCKS5 出站代理、检测连接、管理通知、备份和恢复配置、检查版本 |
| 访问策略、网络活动 | 修改白名单和上游 DNS，查看历史统计，按条件导出 CSV 或文本 |
| PS5 主机、插件仓库、用户手册 | 查看主机与手册状态，管理仓库目录，设置更新计划，按文件更新或回滚 |

NAS 支持 WebDAV 和 FTP。SMB 需另外提供 Python 的 `smbc` 模块。自动备份由后端执行，需可写的 NAS 和可连接的主机。出站代理不代理 PS5、NAS 或本机仓库。大文件传输还受 uhttpd 和反向代理超时设置影响。

LuCI 的账号页仅显示账号状态。需要修改账号或按具体插件、进程执行主机操作时，请使用概览中的「后端管理页」。

## 分项代理

在 LuCI 的 **设置与自检** 或独立 Web 页的 **设置** 中打开 **网络代理**，可分别设置服务版本检查、WebKit 版本检查、插件索引、插件下载和通知，升级后默认沿用全局设置。选择 **检查直连，下载自动** 可让前 3 项直连、下载自动选择本机代理，通知设置保持不变。逐项测试后再保存。通知渠道关闭代理时，该渠道始终直连。

自动选择依次检查 OpenClash、PassWall、PassWall2、Nikki (Mihomo)、HomeProxy (sing-box)，只采用能在路由器本机核实进程和协议的 HTTP 或 SOCKS5 监听端口。强制使用的全局代理、自动代理或指定软件不可用时，对应请求会报错。也可手动填写全局 HTTP 或 SOCKS5 代理。应用直连仍可能被透明代理接管。分项设置不改变 PS5、NAS 或本机仓库的连接方式。

## 插件更新计划

LuCI 和独立 Web 管理页的 **插件仓库 → 插件更新计划** 默认选择「仅手动检查」。计划由现有后端执行，关闭页面后仍然生效，无需另装守护进程。

1. 选择「定时检查并通知」，或选择「定时检查并同步到本地仓库」并勾选允许更新的插件。**同步只更新路由器本地仓库，不会向 PS5 安装或运行插件。**
2. 在 **设置与自检 → 通知渠道** 为已启用的渠道勾选「插件更新摘要」(`plugin.updates`)。每轮结果会合并并去重。支持 Webhook、Bark、ntfy 和 Telegram。邮件可通过 Webhook 转发，插件未内置 SMTP。
3. 选择检查间隔（6、12、24、48 或 168 小时，默认 24 小时），点击「保存计划」。首次检查在一个间隔后执行。要马上按已保存的设置检查或同步，可点击「立即执行计划」。

定时检查和自动同步仅使用内置镜像，沿用插件索引和下载的分项代理。只有唯一精确匹配、稳定数字版本明确更高且 SHA-256 校验通过的插件才会同步。模糊匹配、预发布版或版本不明的条目留给用户手动处理。手动替换文件或回滚后，如需继续同步，请重新勾选并保存。暂不支持为上传的插件指定 GitHub 更新来源。

计划和执行状态仅保存在本机 `/etc/ps5-manage/data/plugin-auto.json`，管理页导出的配置备份不包含该文件。

## 配置与维护

- 在 **设置与自检 → 本地环境诊断 → 检查安装依赖** 或用 `ps5-manage-doctor --dependencies` 查看软件包架构、剩余空间、Python、加密组件和本地索引状态。此检查不联网。若仅报告索引缺包（D205），已安装且可用的组件无需重装。
- 连接失败时先打开 **设置与自检 → 本地环境诊断**。即使后端停止，仍可查看固件版本、LuCI 运行环境和服务状态。对照本地后端与 API 桥的检测结果，按 E101–E108 提示排查。运行 `logread | grep -F 'ps5-manage LuCI'` 可查看桥接错误及发生阶段。
- **网络诊断** 可核对本机 OpenClash 的运行状态、透明代理配置线索、Fake-IP、DNS 接管和端口占用。选择 **导出脱敏报告** 可在浏览器中生成 `ps5-manage-diagnostics.json`，仅包含版本、组件和检测状态，不含规则包数、地址、账号、密钥、原始配置或日志。
- 需要对比服务开销时，按[性能基线测量](docs/BUILD.md#性能基线测量)运行 `scripts/benchmark-openwrt.py`，采集 CPU、内存及本地 API 延时。
- OpenWrt 服务从 `/etc/config/ps5-manage` 读取网络配置，优先于 `/etc/ps5-manage/config.toml`。数据和证书分别在 `/etc/ps5-manage/data/` 和 `/etc/ps5-manage/tls/`，仓库在 `/srv/ps5-manage/`。
- 运行 `ps5-manage-doctor` 可查看依赖、监听端口、LuCI 套接字和服务状态。排查启动失败时先检查 `logread`、LAN 地址和端口占用。
- 后端和手册服务通过 OpenWrt 软件包升级。开发者可用 `./prepare.sh --check` 对照上游发布标签，再按[构建指南](docs/BUILD.md)更新源码或使用 SDK。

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
