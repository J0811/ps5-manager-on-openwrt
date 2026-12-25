-- lua5.1 tests/luci_network.lua [path/to/luci]
-- No network, system config or real process data are used by this test.
local source = arg[1] or "ps5-manage-full/luci/luasrc"
local network = assert(loadfile(source .. "/ps5manage/network.lua"))()
local marker = "private-value"
local address = "192.0.2.1"
local ps5 = "192.0.2.8"
local values = { ["ps5-manage"] = {ps5_ip = ps5, network_mode = "observe"},
	openclash = {en_mode = "fake-ip-tun", enable_redirect_dns = "2"} }
local services = {}
local files = {
	["/sbin/fw4"] = "", ["/usr/sbin/nft"] = "", ["/etc/init.d/openclash"] = "",
	["/proc/sys/net/ipv6/conf/all/disable_ipv6"] = "0\n",
	["/proc/21/cmdline"] = "/usr/bin/python3\0/usr/lib/ps5-manage/server/server.py\0"..marker,
	["/proc/22/cmdline"] = "/usr/bin/python3\0/usr/lib/ps5-manage/host.py\0"..marker,
	["/proc/23/cmdline"] = "/usr/bin/python3\0/usr/lib/ps5-manage/server/payload_repo.py\0"..marker,
	["/proc/24/cmdline"] = "mihomo\0"..marker
}
local netstat = [[Proto  Recv-Q Send-Q Local Address   Foreign Address   State    PID/Program name
tcp        0      0 192.0.2.1:8443    0.0.0.0:*           LISTEN     21/python3
tcp        0      0 192.0.2.1:9443    0.0.0.0:*           LISTEN     22/python3
tcp        0      0 192.0.2.1:8080    0.0.0.0:*           LISTEN     23/python3
tcp        0      0 127.0.0.1:5353    0.0.0.0:*           LISTEN     24/mihomo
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
        iifname "br-lan" ip saddr 192.0.2.8 jump console_v4
    }
}
]]
local proc = "(pidof clash clash_meta clash_tun clash-meta mihomo || test $? = 1)"
local sockets, tables, rules = "netstat -lnptu", "nft list tables", "nft -nt list table inet ps5guard"
local responses = {[proc]="", [sockets]=netstat, [tables]="table inet fw4\n", [rules]=nft}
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
package.loaded["uci"] = {cursor=function() return {get=function(_, name, section, key)
	if not values[name] then return nil end
	assert((name=="ps5-manage" and section=="main") or (name=="openclash" and section=="config"))
	if not key then return "main" end
	return values[name][key]
end} end}
package.loaded["luci.util"] = {ubus=function(object, action, req)
	if object=="network.interface.lan" and action=="status" then
		return {["ipv4-address"]={{address=address}}}
	end
	assert(object=="service" and action=="list" and req.name=="openclash")
	return services
end}

local function expect(fields)
	local result = network.collect()
	for key, value in pairs(fields) do
		assert(result[key]==value, key..": expected "..value..", got "..tostring(result[key]))
	end
	for _, value in pairs(result) do
		assert(type(value)=="string" and value:match("^[a-z0-9_]+$") and value ~= marker)
	end
	assert(not unexpected)
end

expect({mode="observe", target="configured", openclash="stopped", fake_ip="unknown",
	dns_hijack="unknown", dns53="listening", port_admin="own", port_manual="own", port_repo="own",
	port_dns="free", policy="absent", fw3="absent", fw4="present", nftables="present",
	iptables="absent", ipv6="enabled"})
services.openclash = {instances={openclash={running=true, command=marker}}}
expect({openclash="running", fake_ip="enabled", dns_hijack="enabled"})
values.openclash = {en_mode="redir-host-mix", enable_redirect_dns="0"}
expect({openclash="running", fake_ip="disabled", dns_hijack="disabled"})
services.openclash = nil
files["/etc/init.d/openclash"] = nil
expect({openclash="absent"})
responses[proc] = "24\n"
expect({openclash="other_clash", fake_ip="unknown", dns_hijack="unknown"})
files["/proc/24/cmdline"] = "/etc/openclash/clash\0-f\0"..marker
expect({openclash="running"})
responses[sockets] = netstat.."udp 0 0 0.0.0.0:5353 0.0.0.0:* 24/clash\n"
expect({port_dns="conflict"})
responses[sockets] = netstat.."tcp 0 0 192.0.2.1:5353 0.0.0.0:* LISTEN 21/python3\n"
expect({port_dns="unknown"})
responses[sockets] = responses[sockets].."udp 0 0 192.0.2.1:5353 0.0.0.0:* 21/python3\n"
responses[tables] = "table inet fw4\ntable inet ps5guard\n"
expect({port_dns="own", policy="mismatch"})
values["ps5-manage"].network_mode = nil
expect({mode="gateway", policy="loaded"})
responses[rules] = nft:gsub("packets 0", "packets 3")
expect({policy="matched"})
values["ps5-manage"].dns_port = "5354"
expect({port_dns="free", policy="mismatch"})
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
