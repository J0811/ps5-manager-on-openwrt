> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# 构建指南

## 构建单个 IPK

预置源码包可在 macOS 或 Linux 使用 Python 3.9 或更新版本离线打包。从 Git 仓库首次构建时还需要 Git、curl 和 pip。进入源码根目录运行以下命令。

```sh
sh ./build-ipk.sh
```

唯一产物是 `out/ps5-manage-full_0.3.6-r1_all.ipk`。后端服务、原版 Web 管理页、LuCI 页面和 API 桥共用一份安装清单。即使只改动 LuCI 也执行相同命令。

目标机器仍需从 OpenWrt 24.10 软件源安装相应架构的运行依赖。若装过独立的 LuCI 包，请先按[升级步骤](../README.md#从旧版升级)备份，再移除旧的 `luci-app-ps5-manage`，保留 `ps5-manage-full` 和配置。

## 生成安装助手

先运行打包命令，再在项目根目录用同一个 IPK 生成助手。脚本会写入该包的版本、依赖、空间估算和 SHA-256。每次重新打包后都要重新生成助手。`scripts/install.sh.in` 是模板，不能直接运行。

```sh
python3 -B scripts/build-installer.py --output out/install.sh out/ps5-manage-full_0.3.6-r1_all.ipk
sh -n out/install.sh
```

本地助手没有发布标签，需要用 `--ipk` 指定本地文件。将 `out/install.sh` 和 IPK 一起复制到路由器，以 root 身份进入存放目录执行以下命令。

```sh
sh install.sh --check --ipk ps5-manage-full_0.3.6-r1_all.ipk &&
    sh install.sh --ipk ps5-manage-full_0.3.6-r1_all.ipk
```

`--check` 只检查本机环境，传入 `--ipk` 时也会核对文件摘要。安装前默认要求确认。`--yes` 只跳过确认，不能和 `--check` 合用。`--lang zh`、`--lang en` 或 `--lang ja` 仅改变本次脚本的提示语言。

GitHub Actions 用 `--tag v0.3.6-beta.<运行编号>` 和带 `arm64-`、`x86_64-` 前缀的两份 IPK 生成同一个发布版助手。它可按设备架构下载对应 IPK。校验发布版助手的步骤见[安装单包](../README.md#安装单包)。

助手支持使用 opkg 的 OpenWrt 24.10.x，架构为 `x86_64` 或 `aarch64_*`。缺少依赖时先刷新当前软件源。只有官方软件源更新和签名检查都成功、索引中仍找不到 `python3-cryptography` 时，以下两个已验证的官方 `aarch64_generic` 固件才可使用备用镜像。

- OpenWrt 24.10.5 `r29087-d9c5716d1d`
- OpenWrt 24.10.8 `r29233-443ec4032a`

备用包固定为 `python3-cryptography 41.0.7-r1`。助手用设备现有的 OpenWrt 密钥验证镜像索引签名，核对包名、版本、架构、文件名、大小和 SHA-256，再由 opkg 模拟安装并正式安装。助手不修改软件源配置。**2027-04-01 00:00 UTC** 是复核期限，此后本版助手停用备用镜像。校验失败请检查时间、软件源和固件，保留依赖检查。安装中断后已添加的包会列出并保留。

## 维护界面翻译

构建时，`ps5-manage-full/patches/localize.py` 读取 `ps5-manage-full/i18n/*.tsv`，将 LuCI 和独立 Web 管理页的翻译打入 IPK。每行一条，按**简体中文原文、英文、日文**的顺序用制表符分隔。修改文案时同步更新对应词条，保留变量前后的空格和标点。重新运行 `./build-ipk.sh` 并安装后，分别在 LuCI 中设置简体中文、英文、日文和「自动」。每次保存并应用后，刷新插件的 LuCI 页面和独立 Web 管理页，核对两者的显示语言。自动模式按浏览器发送的顺序匹配 LuCI 已登记的语言。没有匹配项或插件不支持匹配的语言时，应显示英文。

## LuCI 兼容性测试

在项目根目录使用 Lua 5.1、Node.js 18 或更高版本和 Python 3 运行以下命令。测试覆盖传统 LuCI 的协程、ucode 的 HTTP 接口、本机网络诊断、浏览器请求异常和性能采样逻辑。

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

构建后在源码根目录离线检查防火墙规则、配置恢复、语言选择、上游修复、分项代理、插件更新计划和本地同步。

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

在管理页手动测试分项代理时，当前表单设置用于访问服务和 WebKit 的版本接口以及默认插件索引。下载和通知分别测试 GitHub、Telegram 连通性，不会获取插件文件或发送通知。自动识别仅检查本机 UCI 配置的候选端口、监听进程和协议，模拟测试不能代替实际代理软件的连通性验证。

GitHub Actions 先检查语法并运行模拟测试，再在两个架构上分别构建单包、验证模式和校验 IPK。随后在 QEMU 中启动官方 OpenWrt 镜像。每个版本都分别测试 x86_64 和 ARM64。

| OpenWrt | 测试范围 | 发布条件 |
|---|---|---|
| 24.10.5、24.10.8 | 完整 IPK 测试 | 四组均须通过 |
| 23.05.6 | 直接用 opkg 安装和升级 IPK，不测试助手 | 仅供观察 |
| 25.12.7 | 仅检查启动和 APK 包管理器，不验证 IPK 兼容性 | 仅供观察 |

完整测试覆盖 opkg 安装、依赖解析、服务启动、LuCI 登录、API、自检、CSRF 校验、停服诊断、重启和卸载。新装的策略 DNS 端口应为 `15353`，升级应保留用户修改过的 UCI 配置中的 `5353`。测试还会验证三种网络模式、仅过滤、仅重定向，以及 TCP 或 UDP 单独被占用时的配置恢复。

隔离虚拟机通过 LuCI 验证[插件更新计划](../README.md#插件更新计划)默认关闭、拒绝无效设置、空仓库执行、重启后保留计划和结果，以及切回手动模式。空仓库检查无需下载插件，也不会向实际渠道发送通知。

网关测试在隔离的 QEMU 局域网启动另一台虚拟机，依次使用普通客户端和目标主机两个源地址，通过 UDP 和 TCP 查询路由器的 53 端口。普通客户端应由 dnsmasq 应答，目标主机应由策略 DNS 应答。测试会核对两条 DNAT 规则的计数。此项只验证测试网络中的 DNS 分流，实际 PS5 的默认网关和 IPv6 路径需要单独确认。

仅当推送到 `beta` 且全部必测项通过时，工作流才会自动发布预发布版。观察项失败不阻止发布。

升级测试从 [v0.3.5-beta.15](https://github.com/J0811/ps5-manager-on-openwrt/releases/tag/v0.3.5-beta.15) 下载并核验 `0.3.5-r1` 的原始 IPK。四组必测环境验证只读预检、助手和直接安装、重复安装、升级前拒绝被修改的 IPK、停服时的依赖诊断及软件源配置保持不变。测试使用临时凭据验证加密存储，升级后复查代理、插件历史版本、更新计划、下次检查时间和通知去重状态。发布前再次核对每组使用的 IPK 和助手的 SHA-256，并记录 `python3-cryptography` 的实际来源。

## 本地运行 QEMU 测试

在构建机安装 curl、`qemu-system-aarch64` 或 `qemu-system-x86_64`，可选安装 `resize2fs` 来扩展测试磁盘。先生成上面的本地助手。以下命令为候选包复制一份带架构前缀的文件，保留原包。测试需要联网获取镜像、基线包和依赖，`--cache` 指向已存在的缓存目录。

```sh
arch=arm64
ipk=ps5-manage-full_0.3.6-r1_all.ipk
mkdir -p out/qemu-cache
cp "out/$ipk" "out/qemu-cache/$arch-$ipk"
python3 -Bu .github/scripts/openwrt-qemu.py --version 24.10.8 --arch "$arch" \
    --cache out/qemu-cache --installer out/install.sh "out/qemu-cache/$arch-$ipk"
```

分别设置 `arch=arm64` 和 `arch=x86_64`，每种架构各运行 `24.10.5` 和 `24.10.8`，即可覆盖四组必测组合。`23.05.6` 仍需传入 `--installer` 参数，虚拟机内直接用 opkg。`25.12.7` 只检查启动和 APK，保留包路径参数即可。

## 软件源巡检

在开发机准备 curl 和含 `cryptography` 模块的 Python 3。第一条命令使用离线样例，第二条命令联网核验 OpenWrt 24.10 共享的 `base`、`packages`、`luci` 索引签名和依赖清单，并检查加密组件 IPK 的大小与摘要以及备用镜像。

```sh
python3 -B tests/feed_check.py
python3 -B .github/scripts/check-feeds.py
```

`.github/workflows/check-feeds.yml` 在每次推送 `beta` 时独立运行。巡检要求 `x86_64` 和 `aarch64_generic` 通过，`aarch64_cortex-a53` 和 `aarch64_cortex-a72` 仅供观察。巡检只有读取权限，不参与发布判定。等工作流合入默认分支 `main` 后，才会启用每日 02:37 UTC 巡检和手动触发。

## 网络配置恢复

服务启动或重新加载时，procd 运行一次验证，核对后端状态及管理、仓库和手册服务的监听进程。通过后将 `/etc/config/ps5-manage` 保存到 `/etc/ps5-manage/.network/last-good`，配置变化时将上一份有效配置保留为同目录的 `previous`。

网关错误持续 20 秒或服务约 75 秒仍未就绪时，验证程序会尝试恢复上次可用配置。若配置在验证期间发生变化或有未提交的修改，程序会避免覆盖。仅管理和只读检查不会自动切回网关控制。手动恢复及三个开关的用法见[网络模式](../README.md#选择网络模式)。恢复范围仅限本插件的 UCI 设置，故障期间的流量保护需另行配置。

## 性能基线测量

将源码仓库中的 [scripts/benchmark-openwrt.py](../scripts/benchmark-openwrt.py) 单独复制到路由器的 `/tmp/benchmark-openwrt.py`。确认三个服务均已运行，暂停传输，在路由器上以 root 身份执行以下命令。跨版本对比时，使用同一台路由器、相同固件和相近负载，重复测量几次。

```sh
python3 -B /tmp/benchmark-openwrt.py --seconds 10 --requests 30
```

结果以 JSON 输出。脚本只使用 Python 标准库和路由器自带的系统工具，不会启动或重启服务。

- `services` 和 `total` 分别记录三个服务进程及其合计值。先测量 10 秒内的平均 CPU 使用率（单个逻辑核心为 100%），再读取内存快照（KiB）。RSS 求和会重复计算共享页。PSS 按共享比例分摊，任一进程缺少此数据时，合计 `pss_kib` 为 `null`。
- `unix_version_http` 记录本地 Unix 套接字上 `GET /api/version` 的延时。预热一次后，逐次新建连接请求 30 次，按最近秩法报告第 50 和第 95 百分位数（`p50_ms`、`p95_ms`）。结果不涵盖 LuCI、局域网或 PS5 的传输性能。
- 可选的 `--wait-ready 60` 在采样前最多等待 60 秒。`poll_to_ready_ms` 从开始轮询计至首次收到就绪响应。服务已启动时此值可能很小，不能直接作为冷启动耗时。

## 跟进上游

```sh
./prepare.sh --check
./prepare.sh
./build-ipk.sh
```

- 第一条命令只查询发布标签。第二条重新准备源码，第三条使用准备好的源码打包。已有 `ps5-manage-full/src/UPSTREAM` 时，打包会复用本地源码。更改版本或补丁后请重新执行 `./prepare.sh`。
- 默认锁定 `v1.19.1` 和提交 `1f45d02328d1f199b713f4ee4bba308b6563729c`。更新前先比对上游变更、LuCI 调用的接口和 [OpenWrt 补丁](../ps5-manage-full/patches/apply_openwrt.py) 中的适配点，确认后一起更新 `prepare.sh` 里的 `PIN`、`PIN_COMMIT` 和 [Makefile](../ps5-manage-full/Makefile) 中的软件包版本。
- 可临时执行 `PS5_MANAGE_REF=<标签或分支> ./prepare.sh` 尝试其他版本。此操作会替换本地准备好的源码，非默认版本没有固定提交校验。再次执行不带变量的 `./prepare.sh` 可恢复默认版本。准备过程中若下载或适配失败，先前准备的源码仍可使用。

## 可选的 OpenWrt SDK

SDK 适合将单包加入自己的固件构建。先在路由器上确认目标和子目标。

```sh
opkg print-architecture
uname -m
cat /etc/openwrt_release
```

### 使用已有 SDK

只需复制 `ps5-manage-full/`，其中 `luci/` 包含管理界面和访问权限文件。旧 SDK 请先把已有的 `package/luci-app-ps5-manage/` 和旧的 `package/ps5-manage-full/` 移出构建树，保留自定义改动的备份。

在已配置好 packages 和 LuCI feeds 的 SDK 上构建时，从本项目根目录运行以下命令。把 `SDK_DIR` 换成实际路径，先保存自己的 SDK 配置。

```sh
SDK_DIR=/path/to/openwrt-sdk
[ -s ps5-manage-full/src/UPSTREAM ] || ./prepare.sh
cp -R ps5-manage-full "$SDK_DIR/package/"
make -C "$SDK_DIR" defconfig
make -C "$SDK_DIR" package/ps5-manage-full/compile V=s
find "$SDK_DIR/bin/packages" -name 'ps5-manage-full_0.3.6-r1_all.ipk'
```

SDK 可能联网下载依赖。使用下方 Docker 入口时，代码会自动挂载。旧双包容器需要重新执行 `create` 和 `init` 更新挂载，同名 SDK 卷会保留。更换目标时请在创建容器前设置 `OPENWRT_SDK_IMAGE`。

### Docker SDK 构建 x86_64

```sh
./sdk-container.sh create
./sdk-container.sh init
./sdk-container.sh build
```

持久容器名 `openwrt-sdk-2410`，卷名 `openwrt-sdk-builder`；
可用 `SDK_CONTAINER_NAME` / `SDK_VOLUME` / `OPENWRT_SDK_IMAGE` 覆盖。

### Docker SDK 构建 aarch64（N1）

```sh
./build-arm64.sh create
./build-arm64.sh init
./build-arm64.sh build
```

默认值：

- `OPENWRT_SDK_IMAGE=openwrt/sdk:armsr-armv8-24.10.5`
- `SDK_CONTAINER_NAME=openwrt-sdk-arm64`
- `SDK_VOLUME=openwrt-sdk-builder-arm64`

如果设备的子目标不同：

```sh
OPENWRT_SDK_IMAGE=openwrt/sdk:rockchip-armv8-24.10.5 ./build-arm64.sh create
```

SDK 镜像本身以 `linux/amd64` 运行，为目标交叉编译；
不要把 `--platform` 改成 arm64。

## 自建 opkg 仓库

```sh
mkdir -p repo
cp out/ps5-manage-full_0.3.6-r1_all.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

把 `repo/` 通过 HTTP(S) 提供出去，然后在客户端：

```sh
echo 'src/gz ps5-manage https://your.domain/ps5-manage' >> /etc/opkg/customfeeds.conf
opkg update
opkg install ps5-manage-full
```

发布前按目标系统的 opkg 配置签名索引并分发验证公钥。重新打包时同步更新索引并确保目录中只有要发布的版本。

## 排错

- `ps5-manage-doctor --dependencies` 可在停服时离线输出 JSON。`D201` / `D202` 表示 Python 缺失或无法运行，`D203` / `D204` 表示加密组件缺包或无法导入。`D205` 仅表示本地缓存索引未列出该包，`unknown` 表示缺少可判断状态的本机信息。
- SDK 找不到 LuCI 依赖时，检查 LuCI feed 和 SDK 目录中是否存在 `package/ps5-manage-full/luci/`。
- 缺少 `python3-cryptography` 时先确认设备和软件源对应，避免跳过依赖检查。
- 路由器上的更新检查失败时，先检查系统时间、CA 证书和 DNS，再在「设置与自检」中检测出站代理。
- `ps5-manage-doctor` 会报告监听地址、端口和服务状态。网关控制模式在 fw4 环境下使用独立的 nftables 表 `inet ps5guard`，支持没有 JSON 输出的 nft。
