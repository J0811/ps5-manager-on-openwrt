#!/bin/sh
# Build with the official OpenWrt SDK Docker image.
#
#   ./build-with-official-sdk.sh
#
# The image is the official `openwrt/sdk` (also mirrored on ghcr.io/quay.io),
# built for x86_64 Linux.  On Apple Silicon use Docker Desktop with Rosetta;
# on an x86 Synology/NAS it runs natively.
#
# The tag is the release: x86-64-24.10.5 (24.10.5 x86/64).
# If that tag is missing, try x86_64-24.10.5, or the ghcr/quay mirror:
#   OPENWRT_SDK_IMAGE=ghcr.io/openwrt/sdk:x86-64-24.10.5 ./build-with-official-sdk.sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
IMAGE=${OPENWRT_SDK_IMAGE:-openwrt/sdk:x86-64-24.10.5}

# prepare.sh runs on the host (macOS/Linux) and populates ps5-manage-full/src.
if [ ! -f "$ROOT/ps5-manage-full/src/server/server.py" ]; then
	"$ROOT/prepare.sh"
fi

mkdir -p "$ROOT/out" "$ROOT/dl"

docker run --rm -it --platform linux/amd64 \
	-v "$ROOT/ps5-manage-full:/builder/package/ps5-manage-full" \
	-v "$ROOT/luci-app-ps5-manage:/builder/package/luci-app-ps5-manage" \
	-v "$ROOT/out:/builder/out" \
	-v "$ROOT/dl:/builder/dl" \
	"$IMAGE" sh -c '
set -eu
[ -d ./scripts ] || ./setup.sh
./scripts/feeds update -a
./scripts/feeds install -a
make defconfig
make package/ps5-manage-full/compile V=s
make package/luci-app-ps5-manage/compile V=s
mkdir -p /builder/out
cp bin/packages/*/*/*.ipk /builder/out/ 2>/dev/null || true
ls -l /builder/out
'
