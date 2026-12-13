module("luci.controller.ps5manage", package.seeall)

local http = require "luci.http"
local sys = require "luci.sys"

local BASE = "https://192.168.0.11:8443"

local function shellquote(s)
	return "'" .. tostring(s or ""):gsub("'", "'\\''") .. "'"
end

local function readfile(path, mode)
	local f = io.open(path, mode or "rb")
	if not f then return nil end
	local data = f:read("*a")
	f:close()
	return data
end

local function download(path)
	local tmp = "/tmp/ps5-proxy-dl"
	local hdr = "/tmp/ps5-proxy-hdr"
	sys.exec("curl -k -s --noproxy '*' --max-time 300 -D " .. shellquote(hdr) ..
		" -o " .. shellquote(tmp) .. " " .. shellquote(BASE .. path))
	local hs = readfile(hdr, "r") or ""
	local ct = hs:match("[Cc]ontent%-[Tt]ype:%s*([^\r\n]+)") or "application/octet-stream"
	local cd = hs:match("[Cc]ontent%-[Dd]isposition:%s*([^\r\n]+)")
	http.header("Content-Type", ct)
	if cd then http.header("Content-Disposition", cd) end
	http.write(readfile(tmp, "rb") or "")
end

function api()
	local path = http.formvalue("path") or ""
	if not path:match("^/api/") then
		http.status(400, "Bad Request")
		http.prepare_content("application/json")
		http.write('{"error":"bad path"}')
		return
	end

	if http.formvalue("download") == "1" then
		download(path)
		return
	end

	local method = (http.getenv("REQUEST_METHOD") or "GET"):upper()
	local ctype = http.getenv("CONTENT_TYPE") or "application/json"
	local body = http.content() or ""

	local cmd = "curl -k -s --noproxy '*' --max-time 300 -X " .. method
	if body ~= "" then
		local tmp = "/tmp/ps5-proxy-body"
		local f = io.open(tmp, "wb")
		if f then f:write(body); f:close() end
		cmd = cmd .. " -H " .. shellquote("Content-Type: " .. ctype) ..
			" --data-binary " .. shellquote("@" .. tmp)
	end
	cmd = cmd .. " " .. shellquote(BASE .. path)

	local out = sys.exec(cmd .. " 2>/dev/null")
	http.prepare_content("application/json")
	http.write(out or "{}")
end

function index()
	entry({"admin", "services", "ps5-manage"},
		alias("admin", "services", "ps5-manage", "overview"),
		_("PS5 Manage"), 60).dependent = false

	entry({"admin", "services", "ps5-manage", "api"},
		call("api")).leaf = true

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

	entry({"admin", "services", "ps5-manage", "settings"},
		template("ps5-manage/settings"), _("设置与自检"), 50).leaf = true
end
