-- Read the effective language on each request. LuCI may reuse Lua workers.
local M = {}

function M.current()
	-- ucode supplies the dispatcher language. Legacy LuCI exposes the
	-- selected catalog through its request-local i18n context.
	local dispatcher = _G.L and _G.L.dispatcher
	local language = dispatcher and dispatcher.lang
	if not language or language == "auto" then
		local context = require("luci.i18n").context
		language = context and context.lang
	end
	local code = (language or ""):lower():match("^([a-z]+)")
	if code == "zh" or code == "ja" then return code end
	return "en"
end

function M.translator()
	local lang = M.current()
	if lang == "zh" then return function(key) return key end end
	local values = require("luci.ps5manage.labels")[lang]
	return function(key) return values[key] or key end
end

return M
