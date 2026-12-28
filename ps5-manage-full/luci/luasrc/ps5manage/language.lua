-- LuCI workers may handle several sessions. Never cache a request's language.
local M = {}
local known = { zh = true, en = true, ja = true }

function M.current()
	local http = require "luci.http"
	local cookie = http.getenv("HTTP_COOKIE") or ""
	for key, value in cookie:gmatch("([^;= ]+)=([^;]*)") do
		if key == "ps5_language" and known[value] then return value end
	end
	local lang = (http.getenv("HTTP_ACCEPT_LANGUAGE") or ""):lower():match("^%s*(%a%a)")
	return known[lang] and lang or "zh"
end

function M.translator()
	local lang = M.current()
	if lang == "zh" then return function(key) return key end end
	local values = require("luci.ps5manage.labels")[lang]
	return function(key) return values[key] or key end
end

return M
