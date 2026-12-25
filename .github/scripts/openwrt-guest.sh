#!/bin/sh
# Runs ONLY in a disposable QEMU guest. The second disk is a read-only tar.
set -eu
cd /tmp
test -f /tmp/openwrt-guest.sh
test -b /dev/vdb
. /etc/openwrt_release
echo "OpenWrt $DISTRIB_RELEASE $DISTRIB_TARGET $(uname -m)"
test "$DISTRIB_RELEASE" = "$1"
test "$DISTRIB_TARGET" = "$2"
test "$(uname -m)" = "$3"
case "$DISTRIB_RELEASE" in
	25.12.*)
		apk --version
		if command -v opkg >/dev/null; then exit 1; fi
		echo "APK preflight only. No IPK installed or qualified."
		exit 0 ;;
esac

stage=boot
failure() {
	echo "FAILED at $stage"
	df -h /
	opkg list-installed ps5-manage-full
	ls -l /etc/init.d/ps5-manage /usr/lib/lua/luci/controller/ps5manage.lua /var/run/ps5-manage/luci.sock 2>/dev/null || :
	nft list tables | grep 'inet ps5guard' || :
	netstat -lntu | grep -E ':(5353|8080|8443|9443) ' || :
	# Never dump the root password, config, HTTP bodies or a complete system log.
	logread | grep -E 'ps5-manage LuCI E10|crash loop|ModuleNotFoundError|ImportError|SyntaxError|Address already in use' | tail -20
}
trap 'code=$?; if [ "$code" != 0 ]; then failure; fi' EXIT

wait_for() {
	local count=0
	until "$@" >/dev/null 2>&1; do
		count=$((count + 1))
		if [ "$count" -ge 90 ]; then echo "Not ready: $1"; return 1; fi
		sleep 1
	done
}
network_ready() {
	ip -4 addr | grep -q 'inet 192.168.1.1/' && ip route | grep -q '^default via 10.0.2.2 '
}
no_policy() {
	local tables listeners
	# A failed query must not count as evidence of absence.
	tables="$(nft list tables)" || return 1
	listeners="$(netstat -lntu)" || return 1
	! echo "$tables" | grep -Fxq 'table inet ps5guard' &&
		! echo "$listeners" | grep -q ':5353 '
}
policy_ready() {
	local forward
	case "$1" in
		management|observe) no_policy; return $? ;;
		# The previous release always created an unhooked table and started DNS.
		baseline) nft list table inet ps5guard || return 1 ;;
		gateway)
			forward="$(nft -n list chain inet ps5guard forward)" || return 1
			echo "$forward" | grep -Fq 'hook forward ' || return 1
			echo "$forward" | grep -Fq 'ip saddr 192.168.1.200 jump console_v4' || return 1 ;;
		*) return 1 ;;
	esac
	netstat -lnt | grep -Fq '192.168.1.1:5353 ' &&
		netstat -lnu | grep -Fq '192.168.1.1:5353 '
}
ready() {
	for service in ps5-manage ps5-manage-host ps5-manage-repo; do
		/etc/init.d/"$service" running || return 1
	done
	test -S /var/run/ps5-manage/luci.sock &&
		policy_ready "$1" &&
		curl -kfsS --max-time 3 https://192.168.1.1:8443/api/version &&
		netstat -lnt | grep -q ':9443 ' &&
		netstat -lnt | grep -q ':8080 '
}
version_is() {
	opkg list-installed ps5-manage-full | grep -Fx "ps5-manage-full - $1"
}
stopped() {
	test ! -S /var/run/ps5-manage/luci.sock &&
		no_policy &&
		! netstat -lnt | grep -q ':8443 '
}
removed() {
	stopped && ! netstat -lnt | grep -qE ':(8080|9443) '
}
remove_package() {
	opkg remove ps5-manage-full
	test -z "$(opkg list-installed ps5-manage-full)"
	test ! -e /usr/lib/lua/luci/controller/ps5manage.lua
	test ! -e /etc/init.d/ps5-manage
	# procd returns while service processes may still be closing sockets.
	wait_for removed
	echo "Package removed, sockets closed and firewall table absent"
}
test_luci() {
	stage="LuCI $1"
	printf '%s\n' "$secret" | python3 -Bu /tmp/openwrt-luci.py "$1"
}
switch_mode() {
	stage="switch to $1"
	uci set "ps5-manage.main.network_mode=$1"
	uci commit ps5-manage
	/etc/init.d/ps5-manage "$2"
	wait_for ready "$1"
	echo "Verified firewall and DNS for $1 mode"
}

wait_for network_ready
# Set a fresh local password without sending it over the console.
secret="$(head -c 32 /dev/urandom | sha256sum | cut -c1-28)"
printf '%s\n%s\n' "$secret" "$secret" | passwd root >/dev/null 2>&1
stage=feeds
# Only these signed distribution feeds supply our dependencies.
sed -i '/openwrt_routing /d; /openwrt_telephony /d' /etc/opkg/distfeeds.conf
opkg update || { sleep 5; opkg update; }
if ! opkg list-installed luci-base | grep -q '^luci-base '; then opkg install luci; fi
wait_for /etc/init.d/uhttpd running
stage="clean install"
echo "Installing candidate on clean OpenWrt"
# Leave dependency selection to opkg. No forced installs or package overrides.
opkg install /tmp/candidate.ipk
version_is "$4"
wait_for ready management
echo "Three services and the admin API are ready"
test_luci fresh
stage="clean removal"
remove_package

stage="upgrade from 0.3.1-r2"
opkg install /tmp/baseline.ipk
version_is 0.3.1-r2
wait_for ready baseline
# Use slirp's DNS server for the upstream check. It is independent of the LAN.
echo '# CI local setting' >> /etc/config/ps5-manage
echo '# CI local setting' >> /etc/ps5-manage/config.toml
echo '{"active":{"domains":[],"networks":[],"upstream_dns":"10.0.2.3"},"previous":null}' > /etc/ps5-manage/data/config.json
sha256sum /etc/config/ps5-manage /etc/ps5-manage/config.toml /etc/ps5-manage/data/config.json > /tmp/config.sha256
opkg install /tmp/candidate.ipk
version_is "$4"
wait_for ready management
sha256sum -c /tmp/config.sha256
# Service state is cached for ten seconds at startup.
sleep 11
test_luci online
stage="stop service"
/etc/init.d/ps5-manage stop
wait_for stopped
test_luci offline
stage="restart service"
/etc/init.d/ps5-manage start
wait_for ready management
sleep 11
test_luci recovered
sha256sum -c /tmp/config.sha256

# Observation has the same socket and table state as management. Stop first
# to ensure readiness does not accidentally match the previous instance.
stage="prepare network modes"
/etc/init.d/ps5-manage stop
wait_for stopped
uci set ps5-manage.main.ps5_ip=192.168.1.200
switch_mode observe start
sleep 11
test_luci observe
switch_mode gateway reload
sleep 11
test_luci gateway
# Keep the configured target and exercise cleanup on reload, not just stop.
switch_mode management reload
stage="final removal"
remove_package
echo "IPK install, upgrade, LuCI, recovery, network modes and removal passed"
