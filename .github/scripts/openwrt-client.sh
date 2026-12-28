#!/bin/sh
# A second QEMU guest, booted straight into BusyBox. Only the router is
# attached to this virtual wire. Query its normal LAN DNS port both times.
set -eu
mount -t proc proc /proc
ip link set eth0 up
name=manuals.playstation.net
resolver=192.168.1.1

query() {
	ip addr add "$1/24" dev eth0
	# Do not accidentally accept nslookup's "Server" address as an answer.
	nslookup -type=a "$name" "$resolver" |
		awk -v ip="$2" '/^Name:/ {answer=1} answer && /^Address/ && $NF == ip {found=1} END {exit !found}'
	echo "UDP/53 $1 received $2"

	# TCP length, transaction 0x1234, one IN A question, no EDNS.
	reply="$(
		printf '\000\051\022\064\001\000\000\001\000\000\000\000\000\000\007manuals\013playstation\003net\000\000\001\000\001' |
			nc "$resolver" 53 | hexdump -v -e '1/1 "%02x"'
	)"
	# QR=1, NOERROR, one question and one answer ending in the expected A.
	echo "$reply" | grep -Eq "^....1234[89a-f]..000010001.*00010001........0004$3$"
	echo "TCP/53 $1 received $2"
	ip addr del "$1/24" dev eth0
}

query 192.168.1.201 192.0.2.53 c0000235   # ordinary client, dnsmasq
query 192.168.1.200 192.168.1.1 c0a80101  # managed console, DNAT
