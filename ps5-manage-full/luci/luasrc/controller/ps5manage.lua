module("luci.controller.ps5manage", package.seeall)

local http = require "luci.http"
local nixio = require "nixio"

local function fail(code, message)
	http.status(code, "PS5 Manage")
	http.prepare_content("application/json")
	http.write_json({ error = message })
end

local function send(sock, data)
	while #data > 0 do
		local count = sock:send(data)
		if not count or count <= 0 then return false end
		data = data:sub(count + 1)
	end
	return true
end

local function write_chunk(data)
	-- On ucode LuCI, luci.http.write() prints into the template render buffer.
	-- Use the HTTP sink itself so a download never grows that buffer.
	if _G.L and _G.L.http then return _G.L.http:write(data) end
	return http.write(data)
end

local function relay(sock, method, path, ctype, filename)
	sock:setopt("socket", "rcvtimeo", 300)
	sock:setopt("socket", "sndtimeo", 300)
	assert(sock:connect("/var/run/ps5-manage/luci.sock"))
	local headers = { method .. " " .. path .. " HTTP/1.0", "Host: localhost", "Connection: close" }
	if method == "POST" then
		local length = tostring(http.getenv("CONTENT_LENGTH") or "")
		if not length:match("^%d+$") then return fail(411, "上传需要明确的文件大小") end
		headers[#headers + 1] = "Content-Length: " .. length
		headers[#headers + 1] = "Content-Type: " .. ctype
		if filename then headers[#headers + 1] = "X-Filename: " .. filename end
	end
	assert(send(sock, table.concat(headers, "\r\n") .. "\r\n\r\n"))
	if method == "POST" then
		-- Register the callback before parsing. Never buffer whole files or write
		-- credentials to /tmp. The server may already have answered (e.g. 413).
		local sending, received = true, false
		http.setfilehandler(function(meta, chunk)
			if sending and chunk then
				received = true
				sending = send(sock, chunk)
			end
		end)
		local cached = http.content()
		if not received and type(cached) == "string" then send(sock, cached) end
	end

	local buffer = ""
	local pos
	repeat
		local chunk = sock:recv(4096)
		assert(chunk and #chunk > 0 and #buffer < 32768)
		buffer = buffer .. chunk
		pos = buffer:find("\r\n\r\n", 1, true)
	until pos
	local head = buffer:sub(1, pos - 1)
	local code, reason = head:match("^HTTP/1%.[01] (%d%d%d) ([^\r\n]*)")
	assert(code)
	http.status(tonumber(code), reason)
	http.header("Cache-Control", "no-store")
	http.header("X-Content-Type-Options", "nosniff")
	http.header("Content-Security-Policy", "default-src 'none'; sandbox")
	for key, value in head:gmatch("\r\n([%w%-]+):%s*([^\r\n]+)") do
		local name = key:lower()
		if name == "content-type" or name == "content-disposition" or name == "content-length" then
			http.header(key, value)
		end
	end
	write_chunk(buffer:sub(pos + 4))
	while true do
		local chunk = sock:recv(8192)
		if not chunk or #chunk == 0 then break end
		write_chunk(chunk)
	end
end

function api()
	local ctx = require("luci.dispatcher").context
	local method = http.getenv("REQUEST_METHOD")
	-- Even GET can return complete backups and private NAS files.
	local groups = (ctx.authacl or {})["access-group"] or {}
	local permitted = ctx.authuser == "root"
	if not permitted then
		for _, grant in ipairs(groups["luci-app-ps5-manage"] or {}) do
			if grant == "write" then permitted = true end
		end
	end
	if not ctx.authsession or not permitted then return fail(403, "需要 PS5 Manage 管理权限") end
	if method ~= "GET" and method ~= "POST" then return fail(405, "不支持此请求方法") end
	local path = http.formvalue("path", true)
	if type(path) ~= "string" or #path > 16384 or path:find("[%c%s#]") or
	   not (path:match("^[^?]+") or ""):match("^/api/[%w_/%-]+$") then
		return fail(400, "无效的接口路径")
	end
	local ctype, filename
	if method == "POST" then
		-- uhttpd does not pass arbitrary X-* headers to CGI scripts.
		local raw = http.getenv("CONTENT_TYPE") or ""
		local token = ctx.authtoken or ctx.csrf_token
		if not token or token == "" or raw:match(";%s*csrf=([%w_%-]+)$") ~= token then
			return fail(403, "登录校验已失效，请刷新页面")
		end
		ctype = raw:match("^([^;]+)")
		if ctype ~= "application/json" and ctype ~= "application/octet-stream" then
			return fail(415, "不支持的请求类型")
		end
		filename = http.formvalue("filename", true)
		if filename and (type(filename) ~= "string" or #filename > 4096 or filename:find("[%c%s]")) then
			return fail(400, "文件名无效")
		end
	end
	local sock = nixio.socket("unix", "stream")
	if not sock then return fail(502, "无法创建本地连接") end
	local ok = pcall(relay, sock, method, path, ctype, filename)
	sock:close()
	if not ok then return fail(502, "无法连接 PS5 Manage，请检查服务状态和版本") end
end

function index()
	local root = entry({"admin", "services", "ps5-manage"},
		alias("admin", "services", "ps5-manage", "overview"),
		_("PS5 Manage"), 60)
	root.dependent = false
	root.acl_depends = { "luci-app-ps5-manage" }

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

	entry({"admin", "services", "ps5-manage", "network"},
		cbi("ps5manage"), _("网络与端口"), 48).leaf = true

	entry({"admin", "services", "ps5-manage", "settings"},
		template("ps5-manage/settings"), _("设置与自检"), 50).leaf = true
end
