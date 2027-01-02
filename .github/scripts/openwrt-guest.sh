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
	netstat -lntu | grep -E ':(5353|15353|8080|8443|9443) ' || :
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
no_dns() {
	local listeners pid
	# Other services (e.g. Avahi and our deliberate collision) may own 5353.
	listeners="$(netstat -lnptu)" || return 1
	for pid in $(echo "$listeners" | awk '$4 ~ /:(15353|5353)$/ {split($NF,p,"/"); print p[1]}'); do
		test -r "/proc/$pid/cmdline" || return 1
		if tr '\0' '\n' <"/proc/$pid/cmdline" | grep -Fxq /usr/lib/ps5-manage/server/server.py; then
			return 1
		fi
	done
	return 0
}
no_policy() {
	local tables
	tables="$(nft list tables)" || return 1
	! echo "$tables" | grep -Fxq 'table inet ps5guard' && no_dns
}
policy_ready() {
	local rules port
	case "$1" in
		management|observe) no_policy; return $? ;;
		gateway|filter-only|redirect-only) ;;
		*) return 1 ;;
	esac
	rules="$(nft -nt list table inet ps5guard)" || return 1
	if [ "$1" = redirect-only ]; then
		if echo "$rules" | grep -Fq 'hook forward '; then return 1; fi
	else
		echo "$rules" | grep -Fq 'hook forward ' || return 1
		echo "$rules" | grep -Eq 'ip saddr 192\.168\.1\.200 counter packets [0-9]+ bytes [0-9]+ jump console_v4' || return 1
	fi
	if [ "$1" = filter-only ]; then
		! echo "$rules" | grep -Fq 'hook prerouting ' && no_dns
		return $?
	fi
	port="$(uci get ps5-manage.main.dns_port)" || return 1
	for proto in udp tcp; do
		echo "$rules" | grep -F "$proto dport 53 " | grep -Fq "to 192.168.1.1:$port" || return 1
	done
	netstat -lnt | grep -Fq "192.168.1.1:$port " &&
		netstat -lnu | grep -Fq "192.168.1.1:$port "
}
confirmed() {
	local good=/etc/ps5-manage/.network/last-good
	test -s "$good" && test "$(sha256sum "$good" | cut -d ' ' -f 1)" = \
		"$(sha256sum /etc/config/ps5-manage | cut -d ' ' -f 1)"
}
version_ready() {
	curl -kfsS --max-time 3 https://192.168.1.1:8443/api/version |
		grep -Eq '"ready"[[:space:]]*:[[:space:]]*'"$1"
}
ready() {
	for service in ps5-manage ps5-manage-host ps5-manage-repo; do
		/etc/init.d/"$service" running || return 1
	done
	test -S /var/run/ps5-manage/luci.sock &&
		policy_ready "$1" &&
		version_ready true &&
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
opkg_fetch() {
	# Retry transport errors only. A broken package, signature or install
	# script must still fail the test, even alongside a failed download.
	local attempt=1 log=/tmp/opkg-fetch.log
	while ! opkg "$@" > "$log" 2>&1; do
		cat "$log"
		[ "$attempt" -lt 4 ] || return 1
		# opkg appends "Cannot install package" to dependency download
		# failures. This summary alone must never qualify for a retry.
		awk '
			/^ \* opkg_download: Failed to download .*wget returned 4\.$/ { network=1; next }
			/^ \* opkg_download: Check your network settings/ { next }
			/^ \* opkg_install_pkg: Failed to download / { next }
			/^ \* opkg_install_cmd: Cannot install package / { next }
			/^ \* / { other=1 }
			END { exit (!network || other) }
		' "$log" || return 1
		sleep "$((attempt * 5))"
		attempt=$((attempt + 1))
	done
	cat "$log"
}
install_candidate() {
	case "$DISTRIB_RELEASE" in
		24.10.*) sh /tmp/install.sh --yes --ipk /tmp/candidate.ipk ;;
		23.05.*) opkg_fetch install /tmp/candidate.ipk ;;
		*) return 1 ;;
	esac
	sha256sum -c /tmp/feeds.sha256
}
switch_mode() {
	stage="switch to $3"
	uci set "ps5-manage.main.network_mode=$1"
	uci commit ps5-manage
	/etc/init.d/ps5-manage "$2"
	wait_for ready "$3"
	wait_for confirmed
	echo "Verified firewall and DNS for $3 mode"
}
blocked() {
	test -S /var/run/ps5-manage/luci.sock && version_ready false && no_policy
}
restored() {
	sha256sum -c /tmp/observe.sha256 && ready observe
}
collision() {
	local holder
	stage="occupy $1 alone"
	python3 -Bu - "$1" > "/tmp/held-$1" <<'PY' &
import socket
import sys
import time
kind = socket.SOCK_STREAM if sys.argv[1] == 'tcp' else socket.SOCK_DGRAM
with socket.socket(socket.AF_INET, kind) as sock:
    sock.bind(('192.168.1.1', 5353))
    if kind == socket.SOCK_STREAM:
        sock.listen(1)
    print('bound')
    time.sleep(180)
PY
	holder=$!
	wait_for grep -qx bound "/tmp/held-$1"
	uci set ps5-manage.main.network_mode=gateway
	uci commit ps5-manage
	/etc/init.d/ps5-manage reload
	wait_for blocked
	test_luci "blocked-$1"
	stage="automatic recovery from $1 conflict"
	wait_for restored
	kill "$holder"
	wait "$holder" || :
	echo "Restored verified configuration with competing $1 listener still running"
}
client_dns() {
	local rules reply
	stage="independent LAN DNS clients"
	# The stock resolver must give a distinct, deterministic reply to the
	# control client. The managed console should instead reach policy DNS.
	echo '192.0.2.53 manuals.playstation.net' >> /etc/hosts
	/etc/init.d/dnsmasq restart
	echo RUN_LAN_CLIENT
	read -r reply
	test "$reply" = LAN_CLIENT_OK
	rules="$(nft -n list chain inet ps5guard prerouting)"
	for proto in udp tcp; do
		echo "$rules" | grep -Eq "$proto dport 53 counter packets [1-9][0-9]* bytes [1-9][0-9]* dnat "
	done
	echo "TCP and UDP DNAT counters both advanced"
}

wait_for network_ready
# Set a fresh local password without sending it over the console.
secret="$(head -c 32 /dev/urandom | sha256sum | cut -c1-28)"
printf '%s\n%s\n' "$secret" "$secret" | passwd root >/dev/null 2>&1
stage=feeds
# Keep the stock signed feeds needed by the tests. The 24.10 installer
# refreshes the index itself and must leave all feed settings unchanged.
sed -i '/openwrt_routing /d; /openwrt_telephony /d' /etc/opkg/distfeeds.conf
sha256sum /etc/opkg.conf /etc/opkg/*.conf > /tmp/feeds.sha256
if ! opkg list-installed luci-base | grep -q '^luci-base '; then
	opkg_fetch update
	opkg_fetch install luci
elif [ "$DISTRIB_RELEASE" = 23.05.6 ]; then
	opkg_fetch update
fi
wait_for /etc/init.d/uhttpd running
case "$DISTRIB_RELEASE" in
	24.10.*)
		stage="read-only installer preflight"
		sha256sum /usr/lib/opkg/status > /tmp/status.sha256
		sh /tmp/install.sh --check --ipk /tmp/candidate.ipk
		sha256sum -c /tmp/status.sha256
		sha256sum -c /tmp/feeds.sha256 ;;
esac
stage="clean install"
echo "Installing candidate on clean OpenWrt"
install_candidate
version_is "$4"
PYTHONPATH=/usr/lib/ps5-manage/server:/usr/lib/ps5-manage/vendor python3 -B - <<'PY'
from tempfile import TemporaryDirectory
from nas import SecretBox
with TemporaryDirectory() as folder:
    box = SecretBox(folder + '/test.key')
    blob = box.seal('ci', 'example', 'test')
    assert box.open('ci', blob) == ('example', 'test')
print('Credential storage round trip passed')
PY
test "$(uci get ps5-manage.main.dns_port)" = 15353
# Reproduce the restricted command path of the LuCI worker on 23.05.
PATH=/bin:/usr/bin python3 -B /usr/lib/ps5-manage/server/openwrt_network.py ports 15353 |
	python3 -c 'import json,sys; assert json.load(sys.stdin)["ok"] is True'
for feature in gateway_dns gateway_manual gateway_filter; do
	test "$(uci get "ps5-manage.main.$feature")" = 1
done
wait_for ready management
wait_for confirmed
echo "Three services and the admin API are ready"
test_luci fresh
stage="clean removal"
remove_package

# Test a direct local IPK install independently of the installer too, now
# that all dependencies are available. Neither path forces dependencies.
case "$DISTRIB_RELEASE" in
	24.10.*)
		stage="direct IPK installation"
		opkg install /tmp/candidate.ipk
		version_is "$4"
		wait_for ready management
		remove_package ;;
esac

stage="upgrade from 0.3.5-r1"
opkg install /tmp/baseline.ipk
version_is 0.3.5-r1
test "$(uci get ps5-manage.main.dns_port)" = 15353
# Simulate an existing installation retaining its previous DNS port.
uci set ps5-manage.main.dns_port=5353
uci commit ps5-manage
test "$(uci get ps5-manage.main.dns_port)" = 5353
wait_for ready management
# Use slirp's DNS server for the upstream check. It is independent of the LAN.
echo '# CI local setting' >> /etc/config/ps5-manage
echo '# CI local setting' >> /etc/ps5-manage/config.toml
echo '{"version":1,"mode":"direct","host":"","port":0,"username":"","secret":""}' > /etc/ps5-manage/data/proxy.json
chmod 600 /etc/ps5-manage/data/proxy.json
echo '{"active":{"domains":[],"networks":[],"upstream_dns":"10.0.2.3"},"previous":null}' > /etc/ps5-manage/data/config.json
sha256sum /etc/config/ps5-manage /etc/ps5-manage/config.toml /etc/ps5-manage/data/config.json > /tmp/config.sha256
test_luci plugin-baseline
sha256sum /etc/ps5-manage/data/plugin-auto.json /etc/ps5-manage/data/proxy.json > /tmp/baseline.sha256
case "$DISTRIB_RELEASE" in
	24.10.*)
		stage="reject altered candidate before upgrade"
		cp /tmp/candidate.ipk /tmp/altered.ipk
		echo 'changed' >> /tmp/altered.ipk
		if sh /tmp/install.sh --yes --ipk /tmp/altered.ipk; then
			echo "Installer accepted a modified IPK"
			exit 1
		fi
		version_is 0.3.5-r1
		sha256sum -c /tmp/config.sha256
		sha256sum -c /tmp/baseline.sha256
		sha256sum -c /tmp/feeds.sha256
		wait_for ready management ;;
esac
stage="upgrade from 0.3.5-r1"
install_candidate
version_is "$4"
case "$DISTRIB_RELEASE" in
	24.10.*)
		stage="repeat installer"
		install_candidate
		version_is "$4" ;;
esac
sha256sum -c /tmp/baseline.sha256
test "$(uci get ps5-manage.main.dns_port)" = 5353
wait_for ready management
wait_for confirmed
sha256sum -c /tmp/config.sha256
# Service state is cached for ten seconds at startup.
sleep 11
test_luci plugin-upgraded
test_luci online
test_luci languages
test_luci plugin-auto
stage="stop service"
/etc/init.d/ps5-manage stop
wait_for stopped
test_luci offline
stage="restart service"
/etc/init.d/ps5-manage start
wait_for ready management
sleep 11
test_luci recovered
test_luci plugin-resumed
sha256sum -c /tmp/config.sha256

# Observation has the same socket and table state as management. Stop first
# to ensure readiness does not accidentally match the previous instance.
stage="prepare network modes"
/etc/init.d/ps5-manage stop
wait_for stopped
uci set ps5-manage.main.ps5_ip=192.168.1.200
switch_mode observe start observe
sleep 11
test_luci observe
sha256sum /etc/config/ps5-manage > /tmp/observe.sha256
collision tcp
collision udp

stage="gateway defaults for pre-0.3.2 configuration"
# The implicit gateway opt-in must still work when a legacy file lacks
# network_mode and all three per-feature options. Keep the old DNS port.
uci delete ps5-manage.main.network_mode
for feature in gateway_dns gateway_manual gateway_filter; do
    uci delete "ps5-manage.main.$feature"
done
uci commit ps5-manage
echo 1 > /proc/sys/net/ipv6/conf/all/forwarding
/etc/init.d/ps5-manage reload
wait_for ready gateway
wait_for confirmed
sleep 11
test_luci gateway
stage="direct DNS over both transports"
PYTHONPATH=/usr/lib/ps5-manage/vendor python3 -B - <<'PY'
import dns.message
import dns.query
for query in (dns.query.tcp, dns.query.udp):
    response = query(dns.message.make_query('manuals.playstation.net', 'A'), '192.168.1.1', port=5353, timeout=4)
    if response.rcode() or not response.answer or response.answer[0][0].address != '192.168.1.1':
        raise SystemExit('Incorrect local policy DNS response')
print('Direct TCP and UDP policy DNS queries passed')
PY
client_dns
test_luci matched

uci set ps5-manage.main.gateway_dns=0
uci set ps5-manage.main.gateway_manual=0
uci set ps5-manage.main.gateway_filter=1
switch_mode gateway reload filter-only
test_luci filter-only
uci set ps5-manage.main.gateway_dns=1
uci set ps5-manage.main.gateway_manual=1
uci set ps5-manage.main.gateway_filter=0
switch_mode gateway reload redirect-only
test_luci redirect-only
# Keep the configured target and exercise cleanup on reload, not just stop.
switch_mode management reload management
stage="final removal"
remove_package
echo "IPK install, upgrade, LuCI, recovery, network modes and removal passed"
