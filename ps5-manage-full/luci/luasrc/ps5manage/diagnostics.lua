-- Local probes must remain usable even when the management service is down.
local compat = require "luci.ps5manage.compat"
local M = {}

local function read(path)
	local file = io.open(path, "r")
	if not file then return "" end
	local data = file:read(4096)
	file:close()
	return data or ""
end

local function service_status(ubus, name)
	if type(ubus) ~= "function" then return "unknown" end
	-- Only expose the running state. procd replies can contain command lines and credentials.
	local ok, reply = pcall(ubus, "service", "list", { name = name })
	if not ok or type(reply) ~= "table" then return "unknown" end
	local service = reply[name]
	if not service and not next(reply) then return "stopped" end
	if type(service) ~= "table" or type(service.instances) ~= "table" then return "unknown" end
	for key, instance in pairs(service.instances) do
		if type(instance) ~= "table" then return "unknown" end
		if key ~= "network_check" and (instance.running == true or instance.running == 1) then return "running" end
	end
	return "stopped"
end

local function path_status(path)
	local ok, fs = pcall(require, "nixio.fs")
	if not ok or type(fs.stat) ~= "function" then return "unknown" end
	local checked, stat, errno = pcall(fs.stat, path)
	if checked and stat then return "present" end
	return checked and errno == 2 and "missing" or "unknown"
end

local function backend_status(socket)
	if socket == "missing" then return { ok = false, code = "E102" } end
	local loaded, bridge = pcall(require, "luci.ps5manage.bridge")
	if not loaded then return { ok = false, code = "E108" } end
	local checked, ok, result = pcall(bridge.probe)
	if checked and ok and result == 200 then return { ok = true, status = result } end
	if not checked or type(result) ~= "string" or not result:match("^E10[1-8]$") then
		result = "E105"
	end
	return { ok = false, code = result }
end

function M.collect()
	local release = "\n" .. read("/etc/openwrt_release")
	local function field(name)
		return release:match("\nDISTRIB_" .. name .. "=['\"]?([^'\"%c]+)")
	end
	local loaded, util = pcall(require, "luci.util")
	local ubus = loaded and util.ubus
	local services = {
		server = service_status(ubus, "ps5-manage"),
		host = service_status(ubus, "ps5-manage-host"),
		repo = service_status(ubus, "ps5-manage-repo")
	}
	local socket = path_status("/var/run/ps5-manage/luci.sock")
	-- A missing optional probe on an older firmware must not hide other checks.
	local network_ok, network = pcall(function()
		return require("luci.ps5manage.network").collect()
	end)
	local backend = backend_status(socket)
	if backend.ok then socket = "present" end
	if backend.code == "E102" then
		socket = "missing"
		if services.server == "stopped" then backend.code = "E101" end
	end
	return {
		firmware = field("DESCRIPTION") or field("ID"),
		release = field("RELEASE"),
		network = network_ok and network or {mode = "unknown"},
		architecture = field("ARCH"),
		-- File presence alone does not tell us which rules or services are active.
		components = {
			fw3 = path_status("/sbin/fw3"),
			fw4 = path_status("/sbin/fw4"),
			openclash = path_status("/etc/init.d/openclash")
		},
		python = path_status("/usr/bin/python3"),
		upstream = read("/usr/lib/ps5-manage/UPSTREAM"):match("^([%w%.%+_%-]+)"),
		capabilities = compat.capabilities(),
		services = services,
		socket = socket,
		backend = backend
	}
end

return M
