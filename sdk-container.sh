#!/bin/sh
# Persistent official OpenWrt SDK container helper.
#
#   ./sdk-container.sh create   # create the named volume + container
#   ./sdk-container.sh init     # first run: setup.sh + feeds + defconfig
#   ./sdk-container.sh shell    # enter the container
#   ./sdk-container.sh build    # compile ps5-manage-full with LuCI into ./out
#   ./sdk-container.sh stop
#   ./sdk-container.sh rm       # remove container, keep the SDK volume
#   ./sdk-container.sh reset    # remove container + SDK volume (re-download)
set -eu

# Shared by the Docker entry points. Run from the extracted SDK directory.
if [ "${1:-}" = "--compile-in-sdk" ]; then
	output=${2:?missing SDK output directory}
	pkg=ps5-manage-full
	recipe="package/$pkg/Makefile"
	version=$(sed -n 's/^PKG_VERSION:=[[:space:]]*//p' "$recipe")
	release=$(sed -n 's/^PKG_RELEASE:=[[:space:]]*//p' "$recipe")
	if [ -z "$version" ] || [ -z "$release" ] || [ ! -d "package/$pkg/luci" ]; then
		echo "Missing package metadata or bundled LuCI files in package/$pkg" >&2
		exit 1
	fi
	ipk="${pkg}_${version}-r${release}_all.ipk"
	make defconfig
	make "package/$pkg/clean" V=s
	make "package/$pkg/compile" V=s
	# Persistent SDK volumes may contain artifacts for previous releases.
	set -- bin/packages/*/*/"$ipk"
	if [ "$#" -ne 1 ] || [ ! -s "$1" ]; then
		echo "Expected exactly one $ipk in the SDK package output" >&2
		exit 1
	fi
	mkdir -p "$output"
	cp "$1" "$output/$ipk"
	ls -l "$output/$ipk"
	exit 0
fi

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
NAME=${SDK_CONTAINER_NAME:-openwrt-sdk-2410}
VOLUME=${SDK_VOLUME:-openwrt-sdk-builder}
IMAGE=${OPENWRT_SDK_IMAGE:-openwrt/sdk:x86-64-24.10.5}

# Starting a container with obsolete bind mounts can recreate retired source
# directories on the host. Recreate only the container, keeping its SDK volume.
case "${1:-}" in
init|shell|build)
	layout=$(docker inspect --type container --format '{{with .Config.Labels}}{{index . "ps5-manage.sdk-layout"}}{{end}}' "$NAME")
	if [ "$layout" != "bundled-luci" ]; then
		echo "Container $NAME has an older layout. Run create, then init with the same wrapper and SDK volume ($VOLUME)." >&2
		exit 1
	fi
	;;
esac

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
	[ -s "$ROOT/ps5-manage-full/src/UPSTREAM" ] || "$ROOT/prepare.sh"
	mkdir -p "$ROOT/out" "$ROOT/dl"
	chmod 777 "$ROOT/out" "$ROOT/dl" 2>/dev/null || true
	docker volume create "$VOLUME" >/dev/null
	docker rm -f "$NAME" >/dev/null 2>&1 || true
	docker run -dit --name "$NAME" --platform linux/amd64 \
		--label ps5-manage.sdk-layout=bundled-luci \
		$NETWORK_ARGS $PROXY_ARGS \
		-v "$VOLUME:/builder" \
		-v "$ROOT/ps5-manage-full:/builder/package/ps5-manage-full" \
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
	docker exec "$NAME" sh -c '
		set -eu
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
	[ -s "$ROOT/ps5-manage-full/src/UPSTREAM" ] || "$ROOT/prepare.sh"
	docker start "$NAME" >/dev/null
	# Supply the current build script without a second persistent source mount.
	docker exec -i -w /builder "$NAME" sh -s -- --compile-in-sdk /builder/out < "$ROOT/sdk-container.sh"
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
