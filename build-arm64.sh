#!/bin/sh
# Build ps5-manage-full + luci-app-ps5-manage for aarch64 OpenWrt (e.g. N1 / armsr-armv8).
#
#   ./build-arm64.sh create
#   ./build-arm64.sh init
#   ./build-arm64.sh build
#
# Override the target if your device uses a different subtarget:
#   OPENWRT_SDK_IMAGE=openwrt/sdk:<target>-<subtarget>-24.10.5 ./build-arm64.sh build
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export OPENWRT_SDK_IMAGE=${OPENWRT_SDK_IMAGE:-openwrt/sdk:armsr-armv8-24.10.5}
export SDK_CONTAINER_NAME=${SDK_CONTAINER_NAME:-openwrt-sdk-arm64}
export SDK_VOLUME=${SDK_VOLUME:-openwrt-sdk-builder-arm64}
exec "$ROOT/sdk-container.sh" "${1:-build}"
