-- Keep LuCI runtime differences in one place. Do not retry requests on error.
local http = require "luci.http"
local util = require "luci.util"
local has_nixio, nixio = pcall(require, "nixio")
local has_json, json = pcall(require, "luci.jsonc")
local M = {}

local function ucode_http()
	return _G.L and _G.L.http
end

function M.capabilities()
	return {
		lua_version = _VERSION,
		runtime = ucode_http() and "ucode + Lua" or "Lua",
		copcall = type(util.copcall) == "function",
		nixio = has_nixio and type(nixio.socket) == "function",
		json = has_json and type(json.parse) == "function"
	}
end

function M.protected_call(fn, ...)
	-- Lua 5.1 http.status/header/write yield to the CGI dispatcher. A plain
	-- pcall around these calls aborts the response at the first yield.
	if type(util.copcall) == "function" then return util.copcall(fn, ...) end
	local thread, main = coroutine.running()
	if ucode_http() and (not thread or main) then return pcall(fn, ...) end
	return false, "E108"
end

function M.write(chunk)
	if #chunk == 0 then return end
	-- The ucode Lua adapter prints into the template buffer. Stream directly
	-- to the HTTP sink so downloads do not accumulate in memory.
	local sink = ucode_http()
	if sink and sink.write then return sink:write(chunk) end
	return http.write(chunk)
end

function M.parse_json(text)
	if not has_json or type(json.parse) ~= "function" then return nil, "E108" end
	local ok, value = pcall(json.parse, text)
	if ok and type(value) == "table" then return value end
	return nil, "E106"
end

function M.socket()
	if not has_nixio or type(nixio.socket) ~= "function" then return nil, "E108" end
	local sock = nixio.socket("unix", "stream")
	if sock then return sock end
	return nil, "E103"
end

function M.log(code, stage)
	-- Never include an exception string, path, request body or session data.
	if has_nixio and nixio.syslog then
		pcall(nixio.syslog, "err", "ps5-manage LuCI " .. code .. " stage=" .. stage)
	end
end

function M.authorized(ctx)
	if not ctx or not ctx.authsession or ctx.authsession == "" then return false end
	if ctx.authuser == "root" then return true end
	-- Even GET can return complete backups and private NAS files.
	local groups = (ctx.authacl or {})["access-group"] or {}
	for _, grant in ipairs(groups["luci-app-ps5-manage"] or {}) do
		if grant == "write" then return true end
	end
	return false
end

function M.token(ctx)
	return ctx and (ctx.authtoken or ctx.csrf_token) or ""
end

return M
