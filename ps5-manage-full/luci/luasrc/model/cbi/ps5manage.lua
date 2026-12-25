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

local mode = section:option(ListValue, "network_mode", "网络模式",
	"在「PS5 主机」中添加管理地址。仅管理和只读检查均不接管流量。只读检查可查看本机连接记录和网络冲突，禁止修改访问策略。")
mode:value("management", "仅管理")
mode:value("observe", "只读检查")
mode:value("gateway", "网关控制")
mode.default = (config.ps5_ip and config.ps5_ip ~= "") and "gateway" or "management"
mode.rmempty = false
local console = address("ps5_ip", "检查或策略目标 IPv4 地址",
	"只读检查时可选，仅统计目标经过本机的连接。网关控制时必填，启用前请设置静态租约和白名单。启用后将重定向 DNS 和用户手册，并拦截未放行的外网 IPv4 目标。仅管理时忽略此地址。")
function mode.validate(self, value, sid)
	if value ~= "management" and value ~= "observe" and value ~= "gateway" then return nil, "请选择网络模式" end
	if value == "gateway" and (console:formvalue(sid) or "") == "" then
		return nil, "网关控制需要指定策略目标 IPv4 地址"
	end
	return value
end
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
	if self == console and mode:formvalue(sid) == "management" and value == config.ps5_ip then
		return value
	end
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
