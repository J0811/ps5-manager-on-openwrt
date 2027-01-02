module("luci.controller.ps5manage", package.seeall)

local http = require "luci.http"
local compat = require "luci.ps5manage.compat"

local errors = {
	E102 = { 502, "本地套接字不存在，请检查主服务是否运行" },
	E103 = { 502, "无法连接本地套接字，请检查服务状态和权限" },
	E104 = { 504, "本地服务响应超时，请查看系统日志" },
	E105 = { 502, "LuCI 响应转发异常，请查看本地环境诊断" },
	E106 = { 502, "本地服务返回的数据格式异常" },
	E107 = { 403, "登录已失效或权限不足，请重新登录 LuCI" },
	E108 = { 503, "LuCI 运行组件不完整，请查看本地环境诊断" }
}

local function respond(status, data)
	http.status(status, "PS5 Manage")
	http.header("Cache-Control", "no-store")
	http.prepare_content("application/json")
	http.write_json(data)
end

local function fail(code, message)
	local tr = require("luci.ps5manage.language").translator()
	if type(code) == "number" then return respond(code, { error = tr(message) }) end
	local info = errors[code]
	return respond(info[1], { code = code, error = code .. " · " .. tr(info[2]) })
end

function diagnostics()
	if not compat.authorized(require("luci.dispatcher").context) then return fail("E107") end
	if http.getenv("REQUEST_METHOD") ~= "GET" then return fail(405, "不支持此请求方法") end
	-- Only local probes run here. Write HTTP outside pcall, even on errors.
	local dependencies = http.formvalue("scope", true) == "dependencies"
	local ok, data = pcall(function()
		local probes = require("luci.ps5manage.diagnostics")
		if dependencies then return probes.dependencies() end
		return probes.collect()
	end)
	if not ok or not data then
		compat.log("E108", "diagnostics")
		return fail("E108")
	end
	return respond(200, data)
end

function network_action()
	local ctx = require("luci.dispatcher").context
	if not compat.authorized(ctx) then return fail("E107") end
	if http.getenv("REQUEST_METHOD") ~= "POST" then return fail(405, "仅支持 POST") end
	local token, raw = compat.token(ctx), http.getenv("CONTENT_TYPE") or ""
	if token == "" or raw:match("^application/json;%s*csrf=([%w_%-]+)$") ~= token then
		return fail("E107")
	end
	local action = http.formvalue("action", true)
	local cmd = "/usr/bin/python3 -B /usr/lib/ps5-manage/server/openwrt_network.py "
	local port
	if action == "ports" then
		local value = http.formvalue("port", true)
		if type(value) ~= "string" or #value > 5 or not value:match("^%d+$") then
			return fail(400, "请输入有效端口")
		end
		port = tonumber(value)
		if port < 1 or port > 65535 then return fail(400, "端口范围为 1 到 65535") end
		cmd = cmd .. "ports " .. string.format("%d", port)
	elseif action == "rollback" then
		cmd = cmd .. "rollback"
	else
		return fail(400, "未知网络操作")
	end
	local pipe = io.popen(cmd .. " 2>/dev/null")
	if not pipe then return fail("E108") end
	local body = pipe:read(4096)
	pipe:close()
	local data = compat.parse_json(body)
	if not data then return fail("E106") end
	if port and data.ok and data.configured == port then
		local ok, state = pcall(function() return require("luci.ps5manage.network").collect() end)
		if ok then
			for _, proto in ipairs({"tcp", "udp"}) do
				if state["port_dns_" .. proto] == "own" then data[proto] = "own" end
			end
		end
	end
	return respond(200, data)
end

function api()
	local ctx = require("luci.dispatcher").context
	if not compat.authorized(ctx) then return fail("E107") end
	local method = http.getenv("REQUEST_METHOD")
	if method ~= "GET" and method ~= "POST" then return fail(405, "不支持此请求方法") end
	local path = http.formvalue("path", true)
	if type(path) ~= "string" or #path > 16384 or path:find("[%c%s#]") or
	   not (path:match("^[^?]+") or ""):match("^/api/[%w_/%-]+$") then
		return fail(400, "无效的接口路径")
	end
	local req = { method = method, path = path }
	if method == "POST" then
		-- uhttpd does not pass arbitrary X-* headers to CGI scripts.
		local raw = http.getenv("CONTENT_TYPE") or ""
		local token = compat.token(ctx)
		if token == "" or raw:match(";%s*csrf=([%w_%-]+)$") ~= token then return fail("E107") end
		req.ctype = raw:match("^([^;]+)")
		if req.ctype ~= "application/json" and req.ctype ~= "application/octet-stream" then
			return fail(415, "不支持的请求类型")
		end
		req.filename = http.formvalue("filename", true)
		if req.filename and (type(req.filename) ~= "string" or #req.filename > 4096 or req.filename:find("[%c%s]")) then
			return fail(400, "文件名无效")
		end
		req.length = tostring(http.getenv("CONTENT_LENGTH") or "")
		if not req.length:match("^%d+$") then return fail(411, "上传需要明确的文件大小") end
	end
	local code = require("luci.ps5manage.bridge").relay(req)
	if code then return fail(code) end
end

function index()
	local root = entry({"admin", "services", "ps5-manage"},
		alias("admin", "services", "ps5-manage", "overview"),
		_("PS5 Manage"), 60)
	root.dependent = false
	root.acl_depends = { "luci-app-ps5-manage" }

	entry({"admin", "services", "ps5-manage", "api"},
		call("api")).leaf = true
	entry({"admin", "services", "ps5-manage", "network_action"},
		call("network_action")).leaf = true

	entry({"admin", "services", "ps5-manage", "diagnostics"},
		call("diagnostics")).leaf = true

	entry({"admin", "services", "ps5-manage", "overview"},
		template("ps5-manage/overview"), _("概览"), 10).leaf = true

	entry({"admin", "services", "ps5-manage", "ps5"},
		template("ps5-manage/ps5"), _("PS5 主机"), 20).leaf = true

	entry({"admin", "services", "ps5-manage", "policy"},
		template("ps5-manage/policy"), _("访问策略"), 25).leaf = true

	entry({"admin", "services", "ps5-manage", "repo"},
		template("ps5-manage/repo"), _("插件仓库"), 30).leaf = true

	entry({"admin", "services", "ps5-manage", "activity"},
		template("ps5-manage/activity"), _("网络活动"), 35).leaf = true

	entry({"admin", "services", "ps5-manage", "advanced"},
		template("ps5-manage/advanced"), _("高级功能"), 40).leaf = true

	entry({"admin", "services", "ps5-manage", "manual"},
		template("ps5-manage/manual"), _("用户手册"), 45).leaf = true

	entry({"admin", "services", "ps5-manage", "network"},
		cbi("ps5manage"), _("网络与端口"), 48).leaf = true

	entry({"admin", "services", "ps5-manage", "network_diag"},
		template("ps5-manage/network_diag"), _("网络诊断"), 49).leaf = true

	entry({"admin", "services", "ps5-manage", "settings"},
		template("ps5-manage/settings"), _("设置与自检"), 50).leaf = true
end
