local ip = require "luci.ip"
local m = Map("ps5-manage", "网络与端口",
	"保存并应用会重新加载相关服务。请在传输或备份完成后再更改。")
local config = m:get("main") or {}
local section = m:section(NamedSection, "main", config[".type"] or "main", "OpenWrt")

local enabled = section:option(Flag, "enabled", "启用服务")
enabled.default = "1"
enabled.rmempty = false

local function address(key, label, hint)
	local field = section:option(Value, key, label, hint)
	field.datatype = "ip4addr"
	field.rmempty = true
	return field
end

local console = address("ps5_ip", "PS5 的固定 IPv4 地址",
	"留空时关闭该设备的 DNS、手册重定向和 IPv4 访问限制。请先设置静态租约和访问白名单，启用后将拦截未放行的外网 IPv4 目标。")
local host = address("host_ip", "路由器 LAN 地址", "留空时使用 LAN 接口地址。")
local subnet = section:option(Value, "subnet", "局域网网段", "留空时使用 LAN 接口的子网。")
subnet.datatype = "cidr4"
subnet.placeholder = "自动"
local interface = section:option(Value, "interface", "LAN 设备", "留空时自动读取，例如 br-lan。")
interface.placeholder = "自动"

function interface.validate(self, value)
	if #value > 15 or value:find("[^%w_%.:%-]") then return nil, "设备名称无效" end
	return value
end

local function validate_address(self, value, sid)
	local addr = value and ip.IPv4(value)
	if not addr or value:find("/", 1, true) then return nil, "请填写 IPv4 地址，不包含前缀长度" end
	local lan = require("luci.model.network").init():get_network("lan")
	if self == console and (value == host:formvalue(sid) or (lan and value == lan:ipaddr())) then
		return nil, "请填写 PS5 的地址，不能使用路由器本机地址"
	end
	local cidr = subnet:formvalue(sid)
	if (not cidr or cidr == "") and lan then cidr = lan:ipaddrs()[1] end
	local net = cidr and cidr ~= "" and ip.IPv4(cidr)
	if net and (net:prefix() > 30 or not net:contains(addr) or
	   net:network():string():match("^[^/]+") == value or
	   net:broadcast():string():match("^[^/]+") == value) then
		return nil, "请填写网段内可用的主机地址"
	end
	return value
end
console.validate, host.validate = validate_address, validate_address

local ports = {}
local function validate_port(self, value, sid)
	if not value or not value:match("^%d+$") or tonumber(value) < 1 or tonumber(value) > 65535 then
		return nil, "端口范围为 1 到 65535"
	end
	for _, other in ipairs(ports) do
		if other ~= self and tonumber(other:formvalue(sid)) == tonumber(value) then
			return nil, "各服务需要使用不同端口"
		end
	end
	return value
end
for _, item in ipairs({
	{ "admin_port", "管理端口", "8443" }, { "dns_port", "策略 DNS 端口", "5353" },
	{ "repo_port", "仓库端口", "8080" }, { "manual_port", "手册端口", "9443" }
}) do
	local field = section:option(Value, item[1], item[2])
	field.default, field.datatype, field.rmempty = item[3], "port", false
	field.validate = validate_port
	ports[#ports + 1] = field
end

return m
