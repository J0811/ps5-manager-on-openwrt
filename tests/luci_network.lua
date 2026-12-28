-- lua5.1 tests/luci_network.lua [path/to/luci]
-- No network, system config or real process data are used by this test.
local source = arg[1] or "ps5-manage-full/luci/luasrc"
local network = assert(loadfile(source .. "/ps5manage/network.lua"))()
local marker = "private-value"
local address = "192.0.2.1"
local ps5 = "192.0.2.8"
local values = { ["ps5-manage"] = {ps5_ip = ps5, network_mode = "observe"},
	openclash = {en_mode = "fake-ip-tun", enable_redirect_dns = "2"}, dhcp = {ra = "server"} }
local config = values["ps5-manage"]
local forwarding = "/proc/sys/net/ipv6/conf/all/forwarding"
local services = {}
local files = {
	["/sbin/fw4"] = "", ["/usr/sbin/nft"] = "", ["/etc/init.d/openclash"] = "",
	["/proc/sys/net/ipv6/conf/all/disable_ipv6"] = "0\n",
	[forwarding] = "1\n",
	["/proc/21/cmdline"] = "/usr/bin/python3\0/usr/lib/ps5-manage/server/server.py\0"..marker,
	["/proc/22/cmdline"] = "/usr/bin/python3\0/usr/lib/ps5-manage/host.py\0"..marker,
	["/proc/23/cmdline"] = "/usr/bin/python3\0/usr/lib/ps5-manage/server/payload_repo.py\0"..marker,
	["/proc/24/cmdline"] = "mihomo\0"..marker
}
local netstat = [[Proto  Recv-Q Send-Q Local Address   Foreign Address   State    PID/Program name
tcp        0      0 192.0.2.1:8443    0.0.0.0:*           LISTEN     21/python3
tcp        0      0 192.0.2.1:9443    0.0.0.0:*           LISTEN     22/python3
tcp        0      0 192.0.2.1:8080    0.0.0.0:*           LISTEN     23/python3
tcp        0      0 127.0.0.1:15353   0.0.0.0:*           LISTEN     24/mihomo
udp        0      0 0.0.0.0:53        0.0.0.0:*                      29/dnsmasq
]]
local nft = [[table inet ps5guard {
    chain prerouting {
        type nat hook prerouting priority -105; policy accept;
        iifname "br-lan" ip saddr 192.0.2.8 udp dport 53 counter packets 0 bytes 0 dnat ip to 192.0.2.1:5353
        iifname "br-lan" ip saddr 192.0.2.8 tcp dport 53 counter packets 0 bytes 0 dnat ip to 192.0.2.1:5353
        iifname "br-lan" ip saddr 192.0.2.8 ip daddr 192.0.2.1 tcp dport 443 counter packets 0 bytes 0 dnat ip to 192.0.2.1:9443
    }
    chain forward {
        type filter hook forward priority -5; policy accept;
        iifname "br-lan" ip saddr 192.0.2.8 counter packets 0 bytes 0 jump console_v4
    }
}
]]
local proc = "(pidof clash clash_meta clash_tun clash-meta mihomo || test $? = 1)"
local sockets, tables, rules = "netstat -lnptu", "nft list tables", "nft -nt list table inet ps5guard"
local route = "ip -6 route show default"
local responses = {[proc]="", [sockets]=netstat, [tables]="table inet fw4\n", [rules]=nft,
	[route]="default via fe80::1 dev br-lan proto ra metric 1024\n"}
local function reader(data)
	return {read=function(_, n) return data:sub(1,n) end, close=function() end}
end
local unexpected = false
io.open = function(path, mode)
	if mode ~= "r" then unexpected = true end
	if files[path] then return reader(files[path]) end
end
io.popen = function(cmd)
	local command = cmd:match("^(.*) 2>/dev/null && echo __PS5_OK__$")
	if responses[command] == nil then unexpected = true end
	if responses[command] then return reader(responses[command].."__PS5_OK__\n") end
	return reader("failure "..marker)
end
package.loaded["nixio.fs"] = {stat=function(path)
	if files[path] then return {} end
	return nil, 2
end}
package.loaded["uci"] = {cursor=function() return {get=function(_, name, section, ...)
	local key = ...
	if not values[name] then return nil end
	assert((name=="ps5-manage" and section=="main") or (name=="openclash" and section=="config")
		or (name=="dhcp" and section=="lan"))
	if not key then assert(select("#",...)==0); return "main" end
	return values[name][key]
end} end}
package.loaded["luci.util"] = {ubus=function(object, action, req)
	if object=="network.interface.lan" and action=="status" then
		return {["ipv4-address"]={{address=address}}, l3_device="br-lan"}
	end
	assert(object=="service" and action=="list" and req.name=="openclash")
	return services
end}

local function expect(fields)
	local result = network.collect()
	for key, value in pairs(fields) do
		assert(result[key]==value, key..": expected "..value..", got "..tostring(result[key]))
	end
	for key, value in pairs(result) do
		if key=="dns_packets" or key=="manual_packets" or key=="forward_packets" then
			assert(type(value)=="number" and value >= 0 and value % 1 == 0)
		else
			assert(type(value)=="string" and value:match("^[a-z0-9_]+$") and value ~= marker)
		end
	end
	for _, name in ipairs({"dns", "manual", "forward"}) do
		local hits = result[name.."_hits"]
		if hits == "unknown" or hits == "disabled" then assert(result[name.."_packets"] == nil) end
	end
	assert(not unexpected)
	return result
end

expect({mode="observe", target="configured", openclash="stopped", fake_ip="unknown",
	dns_hijack="unknown", dns53="listening", port_admin="own", port_manual="own", port_repo="own",
	port_dns="free", policy="absent", fw3="absent", fw4="present", nftables="present",
	iptables="absent", ipv6="enabled", ipv6_forwarding="enabled", ipv6_default_route="enabled", ipv6_ra="enabled",
	port_dns_tcp="free", port_dns_udp="free", port_dns_tcp_bind="loopback", port_dns_udp_bind="none",
	gateway_dns="enabled", gateway_manual="enabled", gateway_filter="enabled",
	dns_hits="disabled", manual_hits="disabled", forward_hits="disabled", transparent_proxy="unknown"})
-- Local forwarding, default route and RA configuration are independent.
files[forwarding], responses[route], values.dhcp.ra = "0\n", "", "disabled"
expect({ipv6="enabled", ipv6_forwarding="disabled", ipv6_default_route="disabled", ipv6_ra="disabled"})
files[forwarding], responses[route], values.dhcp.ra = nil, false, nil
expect({ipv6_forwarding="unknown", ipv6_default_route="unknown", ipv6_ra="unknown"})
responses[route], values.dhcp.ra = "unexpected "..marker, "relay"
expect({ipv6_default_route="unknown", ipv6_ra="enabled"})
services.openclash = {instances={openclash={running=true, command=marker}}}
expect({openclash="running", fake_ip="enabled", dns_hijack="enabled", transparent_proxy="enabled"})
values.openclash = {en_mode="redir-host-mix", enable_redirect_dns="0"}
expect({openclash="running", fake_ip="disabled", dns_hijack="disabled", transparent_proxy="enabled"})
values.openclash.en_mode = "fake-ip"
expect({openclash="running", fake_ip="enabled", transparent_proxy="unknown"})
services.openclash = nil
files["/etc/init.d/openclash"] = nil
expect({openclash="absent"})
responses[proc] = "24\n"
expect({openclash="other_clash", fake_ip="unknown", dns_hijack="unknown", transparent_proxy="unknown"})
files["/proc/24/cmdline"] = "/etc/openclash/clash\0-f\0"..marker
expect({openclash="running"})
responses[sockets] = netstat.."udp 0 0 0.0.0.0:15353 0.0.0.0:* 24/clash\n"
expect({port_dns="conflict", port_dns_tcp="free", port_dns_udp="conflict", port_dns_udp_bind="wildcard"})
responses[sockets] = netstat.."udp6 0 0 :::15353 :::* 24/clash\n"
expect({port_dns="unknown", port_dns_udp="unknown", port_dns_udp_bind="wildcard"})
responses[sockets] = netstat.."udp 0 0 192.0.2.55:15353 0.0.0.0:* 24/clash\n"
expect({port_dns="free", port_dns_udp_bind="other"})
responses[sockets] = netstat.."tcp 0 0 192.0.2.1:15353 0.0.0.0:* LISTEN -\n"
expect({port_dns="unknown", port_dns_tcp="unknown", port_dns_tcp_bind="lan"})
responses[sockets] = netstat.."tcp 0 0 192.0.2.1:15353 0.0.0.0:* LISTEN 24/clash\n"
expect({port_dns="conflict", port_dns_tcp="conflict", port_dns_tcp_bind="lan", port_dns_udp="free"})
-- A saved 5353 port survives an upgrade. No implicit remapping by probes.
config.dns_port = "5353"
expect({port_dns="free", port_dns_tcp_bind="none", port_dns_udp_bind="none"})
responses[sockets] = netstat.."udp 0 0 0.0.0.0:5353 0.0.0.0:* 24/clash\n"
expect({port_dns="conflict", port_dns_udp="conflict"})
responses[sockets] = netstat.."tcp 0 0 192.0.2.1:5353 0.0.0.0:* LISTEN 21/python3\n"
expect({port_dns="unknown", port_dns_tcp="own", port_dns_udp="free", port_dns_tcp_bind="lan"})
responses[sockets] = responses[sockets].."udp 0 0 192.0.2.1:5353 0.0.0.0:* 21/python3\n"
responses[tables] = "table inet fw4\ntable inet ps5guard\n"
expect({port_dns="own", port_dns_tcp="own", port_dns_udp="own", port_dns_udp_bind="lan", policy="mismatch"})
config.network_mode = nil
expect({mode="gateway", policy="loaded", dns_hits="idle", manual_hits="idle", forward_hits="idle",
	dns_packets=0, manual_packets=0, forward_packets=0})
responses[rules] = nft:gsub("packets 0", "packets 3")
expect({policy="matched", dns_hits="matched", manual_hits="matched", forward_hits="matched",
	dns_packets=6, manual_packets=3, forward_packets=3})
responses[rules] = nft:gsub("packets 0", "packets 4", 1)
expect({policy="matched", dns_hits="matched", dns_packets=4, manual_hits="idle", forward_hits="idle"})
responses[rules] = nft:gsub("packets 0 bytes 0 jump", "packets 8 bytes 1000 jump")
expect({policy="matched", dns_hits="idle", manual_hits="idle", forward_hits="matched", forward_packets=8})
responses[rules] = nft:gsub("443 counter packets 0", "443 counter packets 2")
expect({policy="matched", dns_hits="idle", manual_hits="matched", manual_packets=2, forward_hits="idle"})
responses[rules] = nft:gsub("counter packets 0 bytes 0 jump", "jump")
expect({policy="mismatch", forward_hits="unknown"})
responses[rules] = nft:gsub("counter packets 0 bytes 0 jump", "tcp dport 80 counter packets 1 bytes 60 jump")
expect({policy="mismatch", forward_hits="unknown"})
responses[rules] = nft:gsub("dnat ip to", "dnat to")
expect({policy="loaded", dns_hits="idle", manual_hits="idle"})
responses[rules] = nft:gsub("[^\n]+udp dport 53 [^\n]+\n", "")
expect({policy="mismatch", dns_hits="unknown", manual_hits="idle", forward_hits="idle"})
responses[rules] = nft:gsub("hook forward", "hook input")
expect({policy="mismatch", forward_hits="unknown"})
responses[rules] = nft:gsub("192%.0%.2%.1:5353", "192.0.2.44:5353")
expect({policy="mismatch", dns_hits="unknown", forward_hits="idle"})
responses[rules] = nft:gsub("br%-lan", "wan")
expect({policy="mismatch", dns_hits="unknown", manual_hits="unknown", forward_hits="unknown"})
responses[rules] = nft:gsub("packets 0", "packets 9007199254740993")
local large = expect({policy="matched", dns_hits="matched", forward_hits="matched"})
assert(large.dns_packets == nil and large.forward_packets == nil)
responses[rules] = nft
config.dns_port = "5354"
expect({port_dns="free", policy="mismatch", dns_hits="unknown", manual_hits="idle", forward_hits="idle"})
config.dns_port = nil
responses[rules] = nft:gsub(":5353", ":15353")
expect({policy="loaded", dns_hits="idle"})
config.gateway_dns = "0"
expect({policy="mismatch", gateway_dns="disabled", dns_hits="disabled"})
responses[rules] = nft:gsub("[^\n]+dport 53 [^\n]+\n", "")
expect({policy="loaded", dns_hits="disabled", manual_hits="idle", forward_hits="idle"})
config.gateway_manual = "0"
responses[rules] = nft:gsub("    chain prerouting {.-    }\n", "")
expect({policy="loaded", gateway_manual="disabled", dns_hits="disabled", manual_hits="disabled", forward_hits="idle"})
config.gateway_dns, config.gateway_manual, config.gateway_filter = "1", "1", "0"
responses[rules] = nft:gsub(":5353", ":15353"):gsub("    chain forward {.-    }\n", "")
expect({policy="loaded", gateway_filter="disabled", dns_hits="idle", manual_hits="idle", forward_hits="disabled"})
config.gateway_dns, config.gateway_manual = "0", "0"
responses[tables] = "table inet fw4\n"
expect({policy="absent", dns_hits="disabled", manual_hits="disabled", forward_hits="disabled"})
config.gateway_dns, config.gateway_manual, config.gateway_filter = nil, nil, nil
expect({policy="absent", dns_hits="unknown", manual_hits="unknown", forward_hits="unknown"})
responses[tables] = "table inet ps5guard\n"
responses[rules] = "table inet ps5guard { }"
expect({policy="inactive"})
values["ps5-manage"].ps5_ip = ""
expect({mode="management", target="missing"})
values["ps5-manage"] = {ps5_ip="999.0.0.1", network_mode=marker}
files["/proc/sys/net/ipv6/conf/all/disable_ipv6"] = "1"
responses[sockets], responses[proc], responses[tables] = false, false, false
expect({mode="unknown", target="invalid", openclash="unknown", policy="unknown",
	port_admin="unknown", dns53="unknown", ipv6="disabled"})
values["ps5-manage"] = nil
expect({mode="unknown", target="unknown"})
print("LuCI local network diagnostics passed")
