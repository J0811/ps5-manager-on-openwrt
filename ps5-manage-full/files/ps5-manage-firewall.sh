#!/bin/sh
# Runs from the fw3 include on every firewall reload.
. /lib/functions.sh

config_load ps5-manage
config_get ps5_ip main ps5_ip '192.168.0.5'
config_get host_ip main host_ip '192.168.0.11'
config_get manual_port main manual_port '9443'
config_get dns_port main dns_port '5353'

add_nat() {
	iptables -t nat -C "$@" 2>/dev/null || iptables -t nat -I PREROUTING 1 "$@"
}
add_mangle() {
	iptables -t mangle -C "$@" 2>/dev/null || iptables -t mangle -I PREROUTING 1 "$@"
}

# Insert RETURN first, then DNS, then HTTPS.  Because every rule goes to
# position 1, the final order is: HTTPS -> DNS -> RETURN.
add_nat -s "$ps5_ip" -j RETURN
add_nat -s "$ps5_ip" -p udp --dport 53 -j DNAT --to-destination "$host_ip:$dns_port"
add_nat -s "$ps5_ip" -p tcp --dport 53 -j DNAT --to-destination "$host_ip:$dns_port"
add_nat -s "$ps5_ip" -d "$host_ip" -p tcp --dport 443 -j DNAT --to-destination "$host_ip:$manual_port"

# OpenClash uses mangle for UDP as well; let the PS5 bypass it.
add_mangle -s "$ps5_ip" -j RETURN
