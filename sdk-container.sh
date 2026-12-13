#!/bin/sh
# Persistent official OpenWrt SDK container helper.
#
#   ./sdk-container.sh create   # create the named volume + container
#   ./sdk-container.sh init     # first run: setup.sh + feeds + defconfig
#   ./sdk-container.sh shell    # enter the container
#   ./sdk-container.sh build    # compile the two packages, copy .ipk to ./out
#   ./sdk-container.sh stop
#   ./sdk-container.sh rm       # remove container, keep the SDK volume
#   ./sdk-container.sh reset    # remove container + SDK volume (re-download)
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
NAME=${SDK_CONTAINER_NAME:-openwrt-sdk-2410}
VOLUME=${SDK_VOLUME:-openwrt-sdk-builder}
IMAGE=${OPENWRT_SDK_IMAGE:-openwrt/sdk:x86-64-24.10.5}

# Linux: host networking is the reliable way to get the host's DNS and any
# proxy listening on 127.0.0.1.  macOS: use the bridge + explicit DNS.
NETWORK_ARGS="--dns 223.5.5.5 --dns 1.1.1.1"
case "$(uname -s)" in
Linux) NETWORK_ARGS="--network host" ;;
esac
if [ -n "${SDK_DOCKER_NETWORK:-}" ]; then
	NETWORK_ARGS="--network $SDK_DOCKER_NETWORK"
fi

PROXY_ARGS=""
for var in https_proxy http_proxy all_proxy HTTPS_PROXY HTTP_PROXY ALL_PROXY; do
	eval "value=\${$var:-}"
	if [ -n "$value" ]; then
		PROXY_ARGS="$PROXY_ARGS -e $var=$value"
	fi
done

case "${1:-}" in
create)
	[ -f "$ROOT/ps5-manage-full/src/server/server.py" ] || "$ROOT/prepare.sh"
	mkdir -p "$ROOT/out" "$ROOT/dl"
	chmod 777 "$ROOT/out" "$ROOT/dl" 2>/dev/null || true
	docker volume create "$VOLUME" >/dev/null
	docker rm -f "$NAME" >/dev/null 2>&1 || true
	docker run -dit --name "$NAME" --platform linux/amd64 \
		$NETWORK_ARGS $PROXY_ARGS \
		-v "$VOLUME:/builder" \
		-v "$ROOT/ps5-manage-full:/builder/package/ps5-manage-full" \
		-v "$ROOT/luci-app-ps5-manage:/builder/package/luci-app-ps5-manage" \
		-v "$ROOT/out:/builder/out" \
		-v "$ROOT/dl:/builder/dl" \
		"$IMAGE" sh -c 'sleep infinity'
	echo "created container: $NAME (volume: $VOLUME)"
	;;
init)
	docker start "$NAME" >/dev/null
	if [ -f "$ROOT/feeds.conf" ]; then
		docker cp "$ROOT/feeds.conf" "$NAME:/builder/feeds.conf"
	fi
	docker exec -it "$NAME" sh -c '
		cd /builder
		[ -d ./scripts ] || ./setup.sh
		rm -rf feeds/base feeds/packages feeds/luci feeds/routing feeds/telephony feeds/*.index
		./scripts/feeds update -a
		./scripts/feeds install -a
		make defconfig
	'
	;;
shell)
	docker start "$NAME" >/dev/null
	docker exec -it "$NAME" bash 2>/dev/null || docker exec -it "$NAME" sh
	;;
build)
	docker start "$NAME" >/dev/null
	docker exec -it "$NAME" sh -c '
		cd /builder
		make package/ps5-manage-full/compile V=s
		make package/luci-app-ps5-manage/compile V=s
		mkdir -p /builder/out
		cp bin/packages/*/*/ps5-manage-full_*.ipk /builder/out/ 2>/dev/null || true
		cp bin/packages/*/*/luci-app-ps5-manage_*.ipk /builder/out/ 2>/dev/null || true
		ls -l /builder/out
	'
	;;
stop)
	docker stop "$NAME"
	;;
rm)
	docker rm -f "$NAME"
	;;
reset)
	docker rm -f "$NAME" >/dev/null 2>&1 || true
	docker volume rm "$VOLUME" >/dev/null 2>&1 || true
	echo "removed $NAME and volume $VOLUME"
	;;
*)
	echo "usage: $0 {create|init|shell|build|stop|rm|reset}" >&2
	exit 1
	;;
esac
