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
if [ ! -s "$ROOT/ps5-manage-full/src/UPSTREAM" ]; then
	"$ROOT/prepare.sh"
fi

mkdir -p "$ROOT/out" "$ROOT/dl"

docker run --rm --platform linux/amd64 -w /builder \
	-v "$ROOT/ps5-manage-full:/builder/package/ps5-manage-full" \
	-v "$ROOT/sdk-container.sh:/tmp/ps5-sdk-build.sh:ro" \
	-v "$ROOT/out:/builder/out" \
	-v "$ROOT/dl:/builder/dl" \
	"$IMAGE" sh -c '
set -eu
[ -d ./scripts ] || ./setup.sh
./scripts/feeds update -a
./scripts/feeds install -a
exec sh /tmp/ps5-sdk-build.sh --compile-in-sdk /builder/out
'
