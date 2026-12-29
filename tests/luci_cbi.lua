-- lua5.1 tests/luci_cbi.lua [path/to/luci]
-- Execute the shipped CBI model and its validators without reading or writing UCI.
local source = arg[1] or "ps5-manage-full/luci/luasrc"
local model = assert(loadfile(source .. "/model/cbi/ps5manage.lua"))
local saved, form, fields, preview
package.loaded["luci.ip"] = {}
package.preload["luci.ps5manage.language"] = assert(loadfile(source .. "/ps5manage/language.lua"))
package.loaded["luci.http"] = { getenv = function() return "" end }
package.loaded["luci.i18n"] = { context = { lang = "zh-cn" } }
SimpleSection, NamedSection, Flag, ListValue, Value = {}, {}, {}, {}, {}

function Map(config)
	assert(config == "ps5-manage")
	local map = {}
	function map:get(sid)
		assert(sid == "main")
		return saved
	end
	function map:section(class, sid)
		if class == SimpleSection then
			preview = {}
			return preview
		end
		assert(class == NamedSection and sid == "main")
		local section = {}
		function section:option(kind, key)
			assert(not fields[key], "duplicate option " .. key)
			local field = { kind = kind, choices = {} }
			function field:value(value) self.choices[value] = true end
			function field:formvalue(id)
				assert(id == sid)
				return form[key]
			end
			function field:cfgvalue() return saved[key] or self.default end
			fields[key] = field
			return field
		end
		return section
	end
	return map
end

local switches = {"gateway_dns", "gateway_manual", "gateway_filter"}
local function load_config(config, expected_mode, expected_port)
	saved, form, fields, preview = config, {}, {}, nil
	assert(model())
	assert(preview.template == "ps5-manage/network_preview")
	local mode = fields.network_mode
	assert(mode.kind == ListValue and mode:cfgvalue() == expected_mode)
	assert(mode.choices.management and mode.choices.observe and mode.choices.gateway)
	assert(fields.dns_port:cfgvalue() == expected_port)
	for _, key in ipairs(switches) do
		local field = fields[key]
		assert(field.kind == Flag and field.default == "1" and field.rmempty == false)
		assert(field:cfgvalue() == (saved[key] or "1"))
	end
end

load_config({ps5_ip = "192.0.2.10", dns_port = "5353"}, "gateway", "5353")
load_config({network_mode = "observe", ps5_ip = "192.0.2.10", dns_port = "18453",
	gateway_dns = "0", gateway_manual = "0", gateway_filter = "0"}, "observe", "18453")
load_config({}, "management", "15353")

local mode = fields.network_mode
form.gateway_filter = "1"
assert(not mode:validate("gateway", "main"), "missing target accepted")
assert(not mode:validate("invalid", "main"))
form.ps5_ip = "192.0.2.10"
for mask = 0, 7 do
	for index, key in ipairs(switches) do
		-- Avoid bit operators for Lua 5.1. Unchecked boxes may be absent.
		form[key] = math.floor(mask / 2 ^ (index - 1)) % 2 == 1 and "1" or nil
	end
	assert(mode:validate("gateway", "main") == (mask ~= 0 and "gateway" or nil))
	assert(mode:validate("observe", "main") == "observe")
	assert(mode:validate("management", "main") == "management")
end
for _, key in ipairs(switches) do form[key] = "0" end
assert(not mode:validate("gateway", "main"), "all features disabled")

form.admin_port, form.repo_port, form.manual_port = "8443", "8080", "9443"
local dns = fields.dns_port
for _, port in ipairs({"0", "-1", "65536", "5353.5", "8080", "8443", "9443"}) do
	assert(not dns:validate(port, "main"), "invalid or duplicate DNS port " .. port)
end
for _, port in ipairs({"5353", "15353", "65535"}) do
	assert(dns:validate(port, "main") == port)
end
print("LuCI CBI network options passed")
