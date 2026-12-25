-- Read only local evidence. Only fixed status strings leave this module.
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
	if mode then mode = mode:gsub("%-tun$", ""):gsub("%-mix$", "") end
	d.fake_ip = ({["fake-ip"]="enabled", ["redir-host"]="disabled"})[mode] or unknown
	local dns = get("openclash", "config", "enable_redirect_dns")
	d.dns_hijack = ({["0"]="disabled", ["1"]="enabled", ["2"]="enabled"})[dns] or unknown
end

local scripts = {
	dns = "/usr/lib/ps5-manage/server/server.py",
	admin = "/usr/lib/ps5-manage/server/server.py",
	manual = "/usr/lib/ps5-manage/host.py",
	repo = "/usr/lib/ps5-manage/server/payload_repo.py"
}

local function bindings(d, ports, host)
	local data = output("netstat -lnptu")
	if not data or not data:find("Local Address", 1, true) then return end
	local found = {}
	d.dns53 = "free"
	for line in data:gmatch("[^\n]+") do
		local proto, addr, raw = line:match("^%s*(%a+6?)%s+%d+%s+%d+%s+(%S+):(%d+)%s+")
		local port = tonumber(raw)
		if port then
			if port == 53 then d.dns53 = "listening" end
			for name, expected in pairs(ports) do
				if port == expected and (name == "dns" or proto:sub(1,3) == "tcp") then
					local sockets = found[name] or {}
					found[name] = sockets
					-- These services bind the selected LAN IPv4. An unrelated
					-- localhost listener need not collide with that binding.
					local bound = addr == host or addr == "0.0.0.0"
					local pid = line:match("%s(%d+)/")
					local args = bound and pid and read("/proc/" .. pid .. "/cmdline")
					if args then
						if args:match("^[^%z]+%z([^%z]+)") == scripts[name] then
							sockets[proto] = true
						else
							sockets.conflict = true
						end
					elseif bound or addr == "::" or not host then
						sockets.uncertain = true
					end
				end
			end
		end
	end
	for name, port in pairs(ports) do
		local seen = found[name] or {}
		local state = "free"
		if port < 1 or port > 65535 then state = unknown
		elseif seen.conflict then state = "conflict"
		elseif seen.tcp and (name ~= "dns" or seen.udp) then state = "own"
		elseif seen.tcp or seen.udp or seen.uncertain then state = unknown end
		d["port_" .. name] = state
	end
end

local function policy(d, ip, ports)
	if d.nftables ~= "present" then return unknown end
	local tables = output("nft list tables")
	if not tables then return unknown end
	if not ("\n"..tables):find("\ntable inet ps5guard\n", 1, true) then return "absent" end
	-- Omit set elements: address leases can be large and are not needed here.
	local rules = output("nft -nt list table inet ps5guard")
	if not rules then return unknown end
	if not rules:find("hook ", 1, true) then return "inactive" end
	if d.mode == unknown then return unknown end
	if d.mode ~= "gateway" or d.target ~= "configured" then return "mismatch" end
	local jump, tcp, udp, manual, hits
	for line in rules:gmatch("[^\n]+") do
		if line:find("ip saddr "..ip.." ", 1, true) then
			local dest = tonumber(line:match("dnat .-:(%d+)"))
			if line:find("jump console_v4", 1, true) then jump = true end
			if dest == ports.dns and line:find("udp dport 53 ", 1, true) then udp = true end
			if dest == ports.dns and line:find("tcp dport 53 ", 1, true) then tcp = true end
			if dest == ports.manual and line:find("tcp dport 443 ", 1, true) then manual = true end
			if line:match("counter packets [1-9]") then hits = true end
		end
	end
	if not (jump and tcp and udp and manual and rules:find("hook prerouting ") and
		rules:find("hook forward ")) then return "mismatch" end
	return hits and "matched" or "loaded"
end

function M.collect()
	local d = {
		mode = unknown, target = unknown, openclash = unknown, fake_ip = unknown,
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
	local function option(key) return get("ps5-manage", "main", key) end
	if not option(nil) then return d end
	local ip, mode = option("ps5_ip"), option("network_mode")
	d.target = target(ip)
	if not mode or mode == "" then mode = d.target == "missing" and "management" or "gateway" end
	if mode == "management" or mode == "observe" or mode == "gateway" then d.mode = mode end
	local host = option("host_ip")
	if not host or host == "" then
		local lan = ubus("network.interface.lan", "status", {})
		local first = lan and (lan["ipv4-address"] or {})[1]
		host = first and first.address
	end
	local ports = {}
	for name, default in pairs({dns=5353, admin=8443, manual=9443, repo=8080}) do
		ports[name] = tonumber(option(name.."_port") or default) or 0
	end
	pcall(bindings, d, ports, host)
	local checked, status = pcall(policy, d, ip, ports)
	if checked then d.policy = status end
	return d
end

return M
