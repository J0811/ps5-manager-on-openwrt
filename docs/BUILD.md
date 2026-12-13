> [简体中文](BUILD.md) · [English](BUILD.en.md) · [日本語](BUILD.ja.md)

# 构建指南

## 目标

| 目标 | SDK 镜像 | 包架构 | 用途 |
|---|---|---|---|
| x86_64 | `openwrt/sdk:x86-64-24.10.5` | `x86_64` | 测试 VM、x86 路由器 |
| aarch64 / armsr-armv8 | `openwrt/sdk:armsr-armv8-24.10.5` | `aarch64_cortex-a53` | N1 和大多数 ARMv8 盒子 |
| 只编 LuCI 包 | 不需要 | `all` | 任意使用 Lua LuCI 的 OpenWrt |

选 SDK 前先确认设备架构：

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

持久容器名 `openwrt-sdk-2410`，卷名 `openwrt-sdk-builder`；
可用 `SDK_CONTAINER_NAME` / `SDK_VOLUME` / `OPENWRT_SDK_IMAGE` 覆盖。

## aarch64（N1）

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
OPENWRT_SDK_IMAGE=openwrt/sdk:rockchip-armv8-24.10.5 ./build-arm64.sh build
```

SDK 镜像本身以 `linux/amd64` 运行，为目标交叉编译；
不要把 `--platform` 改成 arm64。

## 只编 LuCI 包

```sh
./luci-app-ps5-manage/build-ipk.sh
```

不需要 SDK，直接产出 `out/luci-app-ps5-manage_0.1.0-r1_all.ipk`。

## 自建 opkg 仓库

```sh
mkdir -p repo && cp out/*.ipk repo/
opkg-make-index repo > repo/Packages
gzip -k repo/Packages
```

把 `repo/` 通过 HTTP(S) 提供出去，然后在客户端：

```sh
echo 'src/gz ps5-manage https://your.domain/ps5-manage' >> /etc/opkg/customfeeds.conf
opkg update
opkg install luci-app-ps5-manage
```

## 构建产物

- `ps5-manage-full_<ver>_<arch>.ipk` —— 后端，按目标架构编译；
- `luci-app-ps5-manage_<ver>_<arch>.ipk` —— LuCI 页面，通常是 `all`。

安装顺序：先后端，再 LuCI 包，然后：

```sh
/etc/init.d/ps5-manage enable
/etc/init.d/ps5-manage start
```

## 排错

- **`No rule to make target 'package/luci-app-ps5-manage/compile'`**：
  用 `./luci-app-ps5-manage/build-ipk.sh` 单独编 LuCI 包（不依赖 SDK 的
  feed 布局），或把包放到 `feeds/luci/applications` 后执行
  `./scripts/feeds install -a`。
- **编 `python3-cryptography` 时出现 Rust / LLVM 错误**：
  改为从目标 feed 安装 `python3-cryptography`，不要自己编。
- **检查更新 SSL 错误**：路由器不能直连 GitHub；给 `ps5-manage` 服务设置
  `HTTPS_PROXY` 后重启。
- **`fw3` / `iptables` 与 `fw4` / `nftables`**：`ps5-manage-full` 自带
  firewall include；`fw3` 下用 `iptables`，`fw4` 下用 `nft`。
  确认对应工具已安装。
