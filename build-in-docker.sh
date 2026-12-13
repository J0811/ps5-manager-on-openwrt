#!/bin/sh
# Build the Phase 1 packages in an x86_64 Debian container.
#
#   ./build-in-docker.sh
#
# Apple Silicon: Docker Desktop must have "Use Rosetta for x86/amd64 emulation"
# enabled; the container runs as linux/amd64.  A native x86_64 Linux host or
# VM is faster.
#
# Override the SDK for another target, e.g. ARM:
#   SDK_URL=https://downloads.openwrt.org/releases/24.10.5/targets/armsr/armv8/openwrt-sdk-...tar.zst ./build-in-docker.sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SDK_URL=${SDK_URL:-https://downloads.openwrt.org/releases/24.10.5/targets/x86/64/openwrt-sdk-24.10.5-x86-64_gcc-13.3.0_musl.Linux-x86_64.tar.zst}

mkdir -p "$ROOT/out"

docker run --rm -it --platform linux/amd64 \
	-e SDK_URL="$SDK_URL" \
	-v "$ROOT:/work" -w /work debian:12 bash -lc '
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
	build-essential git curl wget unzip zstd file python3 python3-pip \
	libncurses5-dev gawk gettext rsync cpio swig ca-certificates

./prepare.sh

cd /tmp
rm -rf openwrt-sdk-* sdk.tar.zst
wget -q -O sdk.tar.zst "$SDK_URL"
tar --zstd -xf sdk.tar.zst
cd openwrt-sdk-*

./scripts/feeds update -a
./scripts/feeds install -a

rm -rf package/ps5-manage-full package/luci-app-ps5-manage
cp -r /work/ps5-manage-full package/
cp -r /work/luci-app-ps5-manage package/

make defconfig
make package/ps5-manage-full/compile V=s
make package/luci-app-ps5-manage/compile V=s

mkdir -p /work/out
rm -f /work/out/*.ipk
cp bin/packages/*/*/*.ipk /work/out/ 2>/dev/null || true
ls -l /work/out
'
