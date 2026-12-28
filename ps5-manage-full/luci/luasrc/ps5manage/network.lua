-- Return only local status enums and packet counts. Never return raw probes.
local M = {}
local unknown = "unknown"

local function present(...)
	local ok, fs = pcall(require, "nixio.fs")
	if not ok then return unknown end
	local status = "absent"
	for _, path in ipairs({...}) do
		local checked, stat, errno = pcall(fs.stat, path)
		if checked and stat then return "present" end
		if not checked or errno ~= 2 then status = unknown end
	end
	return status
end

local function read(path)
	local f = io.open(path, "r")
	if not f then return nil end
	local data = f:read(512)
	f:close()
	return data
end

-- Only constant commands. Lua 5.1 does not reliably return pclose's exit code.
local function output(command)
	local f = io.popen(command .. " 2>/dev/null && echo __PS5_OK__")
	if not f then return nil end
	local data = f:read(65536)
	f:close()
	if data then return data:match("^(.*)__PS5_OK__%s*$") end
end

local function config()
	local ok, uci = pcall(require, "uci")
	if not ok then uci = require "luci.model.uci" end
	local cursor = uci.cursor()
	return function(name, section, key)
		local success, value
		if key then
			success, value = pcall(cursor.get, cursor, name, section, key)
		else
			success, value = pcall(cursor.get, cursor, name, section)
		end
		if success and type(value) == "string" then return value end
	end
end

local function target(value)
	if not value or value == "" then return "missing" end
	local a,b,c,d = value:match("^(%d+)%.(%d+)%.(%d+)%.(%d+)$")
	if not a then return "invalid" end
	for _, part in ipairs({a,b,c,d}) do
		if #part > 3 or tonumber(part) > 255 or tostring(tonumber(part)) ~= part then return "invalid" end
	end
	if a == "0" or a == "127" or tonumber(a) >= 224 then return "invalid" end
	return "configured"
end

local function ubus(object, method, args)
	local ok, util = pcall(require, "luci.util")
	if not ok then return nil end
	local success, reply = pcall(util.ubus, object, method, args)
	if success and type(reply) == "table" then return reply end
end

local function toggle(value)
	if value == "1" or value == "on" or value == "true" or value == "yes" then return "enabled" end
	if value == "0" or value == "off" or value == "false" or value == "no" then return "disabled" end
	return unknown
end

local function ipv6(d, get)
	local forwarding = read("/proc/sys/net/ipv6/conf/all/forwarding") or ""
	d.ipv6_forwarding = toggle(forwarding:match("^([01])%s*$"))
	-- The local LAN's odhcpd setting cannot reveal another router's RAs.
	d.ipv6_ra = ({server="enabled", hybrid="enabled", relay="enabled", disabled="disabled"})[
		get("dhcp", "lan", "ra")] or unknown
	local routes = output("ip -6 route show default")
	if not routes then return end
	if routes:match("^%s*$") then d.ipv6_default_route = "disabled"; return end
	for line in routes:gmatch("[^\n]+") do
		if line:match("^default%s") or line:match("^::/0%s") then
			d.ipv6_default_route = "enabled"
			return
		end
	end
end

local function openclash()
	local info = ubus("service", "list", {name = "openclash"})
	local instances = info and info.openclash and info.openclash.instances
	for _, instance in pairs(instances or {}) do
		if instance.running == true or instance.running == 1 then return "running" end
	end
	-- Older init scripts start the core outside procd. A process name alone
	-- is insufficient: another service may be using the same core.
	local pids = output("(pidof clash clash_meta clash_tun clash-meta mihomo || test $? = 1)")
	if not pids then return unknown end
	local other = false
	for pid in pids:gmatch("%d+") do
		local line = read("/proc/" .. pid .. "/cmdline")
		if not line then return unknown end
		local exe = line:match("^[^%z]*"):gsub("^/tmp/", "/")
		if exe == "/etc/openclash/clash" or exe:match("^/etc/openclash/core/") then
			return "running"
		end
		other = true
	end
	if other then return "other_clash" end
	local installed = present("/etc/init.d/openclash")
	return ({present = "stopped", absent = "absent"})[installed] or unknown
end

local function clash_settings(d, get)
	d.openclash = openclash()
	if d.openclash ~= "running" then return end
	local mode = get("openclash", "config", "en_mode")
	-- An explicit TUN or mixed configuration is a clue, not a packet trace.
	-- Neither the DNS mode alone nor a running core establishes interception.
	local tunnel = mode and (mode:match("%-tun$") or mode:match("%-mix$"))
	if mode then mode = mode:gsub("%-tun$", ""):gsub("%-mix$", "") end
	d.fake_ip = ({["fake-ip"]="enabled", ["redir-host"]="disabled"})[mode] or unknown
	if tunnel and d.fake_ip ~= unknown then d.transparent_proxy = "enabled" end
	local dns = get("openclash", "config", "enable_redirect_dns")
	d.dns_hijack = ({["0"]="disabled", ["1"]="enabled", ["2"]="enabled"})[dns] or unknown
end

local scripts = {
	dns = "/usr/lib/ps5-manage/server/server.py",
	admin = "/usr/lib/ps5-manage/server/server.py",
	manual = "/usr/lib/ps5-manage/host.py",
	repo = "/usr/lib/ps5-manage/server/payload_repo.py"
}

local function listener(name, host, addr, pid)
	-- A socket on another IPv4 or on loopback is not a collision. An
	-- IPv6 wildcard may also bind IPv4 (IPV6_V6ONLY isn't in netstat).
	if addr == "::" or addr == "[::]" or addr == "*" then return unknown, "wildcard" end
	if addr ~= "0.0.0.0" and addr ~= host then
		if addr:match("^127%.") or addr == "::1" or addr == "[::1]" then return "free", "loopback" end
		if not host or addr:find("::ffff:", 1, true) then return unknown, unknown end
		return "free", "other"
	end
	local bind = addr == "0.0.0.0" and "wildcard" or "lan"
	local args = pid and read("/proc/" .. pid .. "/cmdline")
	if not args then return unknown, bind end
	if args:match("^[^%z]+%z([^%z]+)") == scripts[name] then return "own", bind end
	return "conflict", bind
end

local function bindings(d, ports, host)
	local data = output("netstat -lnptu")
	if not data or not data:find("Local Address", 1, true) then return end
	local rank = {free=0, unknown=1, own=2, conflict=3}
	local relevance = {none=0, unknown=1, loopback=2, other=3, lan=4, wildcard=5}
	for name, port in pairs(ports) do
		local state = (port >= 1 and port <= 65535) and "free" or unknown
		if name == "dns" then
			d.port_dns_tcp, d.port_dns_udp = state, state
			if state == "free" then d.port_dns_tcp_bind, d.port_dns_udp_bind = "none", "none" end
		else
			d["port_"..name] = state
		end
	end
	d.dns53 = "free"
	for line in data:gmatch("[^\n]+") do
		local proto, addr, raw = line:match("^%s*(%a+)6?%s+%d+%s+%d+%s+(%S+):(%d+)%s+")
		local port = tonumber(raw)
		if port and (proto == "tcp" or proto == "udp") then
			if port == 53 then d.dns53 = "listening" end
			for name, expected in pairs(ports) do
				if port == expected and (name == "dns" or proto == "tcp") then
					local key = name == "dns" and "port_dns_"..proto or "port_"..name
					local state, bind = listener(name, host, addr, line:match("%s(%d+)/"))
					if rank[state] > rank[d[key]] or (name == "dns" and state == d[key]
						and relevance[bind] > relevance[d[key.."_bind"]]) then
						d[key] = state
						if name == "dns" then d[key.."_bind"] = bind end
					end
				end
			end
		end
	end
	local tcp, udp = d.port_dns_tcp, d.port_dns_udp
	if tcp == "conflict" or udp == "conflict" then d.port_dns = "conflict"
	elseif tcp == udp then d.port_dns = tcp end
end

local function record(d, name, count)
	d[name.."_hits"] = count > 0 and "matched" or "idle"
	-- Larger integer counters lose precision in Lua 5.1 and JavaScript.
	if count <= 9007199254740991 then d[name.."_packets"] = count end
end

-- Only parse this package's fixed rule shapes. nft's text interface works
-- with nftables-nojson and -t skips potentially large address sets.
local function rule_counter(line, chain, ip, ports, host, interface)
	local device, src, rule = line:match('^%s*iifname "([^"]+)" ip saddr (%S+) (.-)%s*$')
	if not device or src ~= ip or (interface and device ~= interface) then return end
	local before, raw, action = rule:match("^(.-)counter packets (%d+) bytes %d+ (.+)$")
	if not raw then return end
	if chain == "forward" then
		if before == "" and action == "jump console_v4" then return "forward", tonumber(raw) end
		return
	end
	local dst, port = action:gsub("^dnat ip to ", "dnat to "):match("^dnat to ([%d.]+):(%d+)$")
	if not dst or (host and dst ~= host) then return end
	if tonumber(port) == ports.dns then
		if before == "udp dport 53 " then return "udp", tonumber(raw) end
		if before == "tcp dport 53 " then return "tcp", tonumber(raw) end
	elseif tonumber(port) == ports.manual and before == "ip daddr "..dst.." tcp dport 443 " then
		return "manual", tonumber(raw)
	end
end

local function inspect_rules(d, rules, ip, ports, host, interface)
	local chain, hooks, counts = nil, {}, {}
	local mismatch = false
	for line in rules:gmatch("[^\n]+") do
		local name = line:match("^%s*chain%s+(%S+)%s*{")
		if name then
			chain = name
		elseif line:match("^%s*}") then
			chain = nil
		elseif chain == "prerouting" or chain == "forward" then
			local kind, hook = line:match("type (%w+) hook (%w+) ")
			if hook then
				hooks[chain] = hook == chain and kind == (chain == "forward" and "filter" or "nat")
			elseif line:match("%S") then
				local key, count = rule_counter(line, chain, ip, ports, host, interface)
				if not key or counts[key] then
					mismatch = true
				else
					counts[key] = count
				end
			end
		end
	end
	local function check(name, hook, count)
		if d[name.."_hits"] == "disabled" then
			if count then mismatch = true end
		elseif hooks[hook] and count then
			record(d, name, count)
		else
			mismatch = true
		end
	end
	check("dns", "prerouting", counts.tcp and counts.udp and counts.tcp + counts.udp)
	check("manual", "prerouting", counts.manual)
	check("forward", "forward", counts.forward)
	if mismatch or (d.dns_hits == "disabled" and (counts.tcp or counts.udp)) then return "mismatch" end
	if (hooks.forward and d.forward_hits == "disabled") or
		(hooks.prerouting and d.dns_hits == "disabled" and d.manual_hits == "disabled") then return "mismatch" end
	if d.dns_hits == "matched" or d.manual_hits == "matched" or d.forward_hits == "matched" then
		return "matched"
	end
	return "loaded"
end

local function policy(d, ip, ports, host, interface)
	if d.nftables ~= "present" then return unknown end
	local tables = output("nft list tables")
	if not tables then return unknown end
	if not ("\n"..tables):find("\ntable inet ps5guard\n", 1, true) then return "absent" end
	local rules = output("nft -nt list table inet ps5guard")
	if not rules then return unknown end
	if not rules:find("hook ", 1, true) then return "inactive" end
	if d.mode == unknown then return unknown end
	if d.mode ~= "gateway" or d.target ~= "configured" then return "mismatch" end
	if d.gateway_dns == unknown or d.gateway_manual == unknown or d.gateway_filter == unknown then return unknown end
	return inspect_rules(d, rules, ip, ports, host, interface)
end

function M.collect()
	local d = {
		mode = unknown, target = unknown, openclash = unknown, fake_ip = unknown,
		transparent_proxy = unknown, ipv6_forwarding = unknown, ipv6_default_route = unknown, ipv6_ra = unknown,
		port_dns_tcp = unknown, port_dns_udp = unknown, port_dns_tcp_bind = unknown, port_dns_udp_bind = unknown,
		gateway_dns = unknown, gateway_manual = unknown, gateway_filter = unknown,
		dns_hits = unknown, manual_hits = unknown, forward_hits = unknown,
		dns_hijack = unknown, dns53 = unknown, port_dns = unknown, port_admin = unknown,
		port_manual = unknown, port_repo = unknown, policy = unknown,
		fw3 = present("/sbin/fw3"), fw4 = present("/sbin/fw4"),
		nftables = present("/usr/sbin/nft", "/sbin/nft", "/usr/bin/nft"),
		iptables = present("/usr/sbin/iptables", "/sbin/iptables"),
		ipv6 = ({["0"]="enabled", ["1"]="disabled"})[
			(read("/proc/sys/net/ipv6/conf/all/disable_ipv6") or ""):match("^%d")] or unknown
	}
	local ok, get = pcall(config)
	if not ok then get = function() end end
	pcall(clash_settings, d, get)
	pcall(ipv6, d, get)
	local function option(key)
		local value = get("ps5-manage", "main", key)
		if value ~= "" then return value end
	end
	if not option(nil) then return d end
	local ip, mode = option("ps5_ip"), option("network_mode")
	d.target = target(ip)
	if not mode or mode == "" then mode = d.target == "missing" and "management" or "gateway" end
	if mode == "management" or mode == "observe" or mode == "gateway" then d.mode = mode end
	for name, key in pairs({dns="gateway_dns", manual="gateway_manual", forward="gateway_filter"}) do
		d[key] = toggle(option(key) or "1")
		if d.mode == "management" or d.mode == "observe" or d[key] == "disabled" then
			d[name.."_hits"] = "disabled"
		end
	end
	local host = option("host_ip")
	local interface = option("interface")
	local lan = ubus("network.interface.lan", "status", {})
	if not interface or interface == "" then interface = lan and (lan.l3_device or lan.device) end
	if not host or host == "" then
		local first = lan and (lan["ipv4-address"] or {})[1]
		host = first and first.address
	end
	local ports = {}
	for name, default in pairs({dns=15353, admin=8443, manual=9443, repo=8080}) do
		ports[name] = tonumber(option(name.."_port") or default) or 0
	end
	pcall(bindings, d, ports, host)
	local checked, status = pcall(policy, d, ip, ports, host, interface)
	if checked then d.policy = status end
	return d
end

return M
