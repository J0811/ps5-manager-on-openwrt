> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# 构建指南

## 构建单个 IPK

预置源码包可在 macOS 或 Linux 使用 Python 3.9 或更新版本离线打包。从 Git 仓库首次构建时还需要 Git、curl 和 pip。进入源码根目录运行以下命令。

```sh
sh ./build-ipk.sh
```

唯一产物是 `out/ps5-manage-full_0.3.1-r2_all.ipk`。后端服务、原版 Web 管理页、LuCI 页面和 API 桥共用一份安装清单。即使只改动 LuCI 也执行相同命令。

目标机器仍需从 OpenWrt 24.10 软件源安装相应架构的运行依赖。若装过独立的 LuCI 包，请先按[升级步骤](../README.md#从旧版升级)备份，再移除旧的 `luci-app-ps5-manage`，保留 `ps5-manage-full` 和配置。

## LuCI 兼容性测试

在项目根目录使用 Lua 5.1 和 Node.js 18 或更高版本运行以下命令。测试加载项目中的控制器，模拟传统 LuCI 的协程、ucode 的 HTTP 接口，以及浏览器中两条诊断请求的成功和失败。

```sh
lua5.1 tests/luci_bridge.lua legacy
lua5.1 tests/luci_bridge.lua ucode
node tests/luci_diagnostics.js
```

GitHub Actions 先运行语法检查和上述模拟测试，再构建并校验两个 IPK。随后在 QEMU 中启动官方 OpenWrt 镜像。每个版本都分别测试 x86_64 和 ARM64。

| OpenWrt | 测试范围 | 发布条件 |
|---|---|---|
| 24.10.5、24.10.8 | 完整 IPK 测试 | 四组均须通过 |
| 23.05.6 | 完整 IPK 测试 | 仅供观察 |
| 25.12.7 | 仅检查启动和 APK 包管理器，不验证 IPK 兼容性 | 仅供观察 |

完整测试通过 opkg 安装 IPK 和依赖，检查服务启动，登录 LuCI 后读取 API、提交自检，并确认 LuCI 拒绝携带无效 CSRF 令牌的请求。随后停止主服务，检查独立诊断和服务恢复，验证升级后配置是否保留，最后测试卸载。

仅当推送到 `beta` 且全部必测项通过时，工作流才会自动发布预发布版。观察项失败不阻止发布。

升级测试使用 v0.3.1-beta.3 的旧包。旧版强制依赖 `nftables-nojson`，与官方 fw4 的 `nftables-json` 冲突。测试先校验旧包的 SHA-256，再仅将临时副本中的这项依赖改为 `nftables`。旧版安装内容和脚本保持原样。全新安装和升级时均使用本轮构建的原始候选 IPK。发布前再次核对四组必测记录中的包哈希。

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
find "$SDK_DIR/bin/packages" -name 'ps5-manage-full_0.3.1-r2_all.ipk'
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
cp out/ps5-manage-full_0.3.1-r2_all.ipk repo/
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

- SDK 找不到 LuCI 依赖时，检查 LuCI feed 和 SDK 目录中是否存在 `package/ps5-manage-full/luci/`。
- 缺少 `python3-cryptography` 时先确认设备和软件源对应，避免跳过依赖检查。
- 路由器上的更新检查失败时，先检查系统时间、CA 证书和 DNS，再在「设置与自检」中检测出站代理。
- `ps5-manage-doctor` 会报告监听地址、端口和服务状态。策略使用 fw4 环境下的独立 nftables 表 `inet ps5guard`，支持没有 JSON 输出的 nft。
