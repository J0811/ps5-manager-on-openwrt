-- Usage: lua5.1 tests/luci_bridge.lua legacy|ucode [path/to/luci]
-- Load the real controller and bridge. The HTTP sinks and socket are in memory.
local legacy = arg[1] == "legacy"
assert(legacy or arg[1] == "ucode", "Specify legacy or ucode")
local source = arg[2] or "ps5-manage-full/luci/luasrc"
for _, file in ipairs({"controller/ps5manage", "ps5manage/compat", "ps5manage/bridge", "ps5manage/diagnostics", "ps5manage/language"}) do
	package.preload["luci." .. file:gsub("/", ".")] = assert(loadfile(source .. "/" .. file .. ".lua"))
end

-- Legacy LuCI forwards each HTTP event through coroutine.yield(). Running the
-- relay under plain pcall() on Lua 5.1 breaks this contract on the first event.
local function copcall(fn, ...)
	local thread, main = coroutine.running()
	if not thread or main then return pcall(fn, ...) end
	local co = coroutine.create(fn)
	local ok, a, b, c = coroutine.resume(co, ...)
	while ok and coroutine.status(co) == "suspended" do
		ok, a, b, c = coroutine.resume(co, coroutine.yield(a, b, c))
	end
	if not ok then return false, debug.traceback(co, a) end
	return ok, a, b, c
end

local request
local function record(kind, key, value)
	if kind == "status" then
		assert(not request.status, "Second HTTP status")
		request.status = key
	elseif kind == "header" then
		request.headers[key:lower()] = value
	elseif kind == "body" then
		request.body = request.body .. key
	elseif kind == "json" then
		request.json = key
	else
		error("Unknown HTTP event")
	end
end

local emit = legacy and coroutine.yield or record
local http = {}
function http.getenv(name) return request.env[name] end
function http.formvalue(name) return request[name] end
function http.status(code) emit("status", code) end
function http.header(k, v) emit("header", k, v) end
function http.prepare_content(v) http.header("Content-Type", v) end
function http.write_json(v)
	if not request.status then http.status(200) end
	emit("json", v)
end
function http.write(chunk)
	assert(legacy, "ucode downloads must bypass the template buffer")
	emit("body", chunk)
	return true
end
function http.setfilehandler(handler) request.handler = handler end
function http.content()
	if request.cached then return request.upload end
	request.handler({}, request.upload:sub(1, 2), false)
	request.handler({}, request.upload:sub(3), false)
	request.handler({}, nil, true)
	return request.upload -- A cached copy must not trigger a second transmission.
end
if not legacy then
	_G.L = { http = { write = function(_, chunk) record("body", chunk); return true end } }
end

local socket = {}
function socket:setopt() return true end
function socket:connect(path)
	assert(path == "/var/run/ps5-manage/luci.sock")
	if request.errno then return nil, request.errno, "connect failed" end
	return true
end
function socket:send(bytes)
	-- Exercise partial sends and fragmented response headers.
	local n = math.min(#bytes, 17)
	request.wire = request.wire .. bytes:sub(1, n)
	return n
end
function socket:recv(size)
	if request.timeout then return nil, 11, "timeout" end
	local n = math.min(size, 29)
	local chunk = request.reply:sub(1, n)
	request.reply = request.reply:sub(n + 1)
	return chunk
end
function socket:close() request.closed = request.closed + 1 end
local function open(family, kind)
	assert(family == "unix" and kind == "stream")
	request.opened = request.opened + 1
	return socket
end

local dispatcher = {}
local response = '{"version":"test"}'
package.loaded["luci.jsonc"] = {parse = function(text)
	if text == response then return {version = "test"} end
end}
package.loaded["nixio"] = {socket = open, syslog = function(_, message)
	request.logs = request.logs .. message
end}
package.loaded["nixio.fs"] = {stat = function(path)
	if path == "/sbin/fw4" then return nil, 2 end
	if path == "/sbin/fw3" or path == "/etc/init.d/openclash" then return {type = "reg"} end
	if request.missing and path == "/var/run/ps5-manage/luci.sock" then return nil, 2 end
	return {type = "sock"}
end}
package.loaded["luci.http"] = http
package.loaded["luci.i18n"] = { context = { lang = "zh-cn" } }
package.loaded["luci.util"] = {copcall = copcall, ubus = function(service, method, args)
	assert(service == "service" and method == "list")
	request.queries = request.queries + 1
	return {[args.name] = {instances = {main = {running = not request.stopped}}}}
end}
package.loaded["luci.dispatcher"] = dispatcher

local controller = require "luci.controller.ps5manage"
local function exchange(opts, expected, error_code)
	request = opts
	local session = {authuser = "root", authsession = "session", authtoken = "csrf-test"}
	if opts.anonymous then session.authsession = nil end
	if opts.grant then
		session.authuser = "operator"
		session.authacl = {["access-group"] = {["luci-app-ps5-manage"] = {opts.grant}}}
	end
	dispatcher.context = session
	request.env = {
		REQUEST_METHOD = opts.upload and "POST" or "GET",
		CONTENT_TYPE = (opts.mime or "application/json") .. "; csrf=" .. (opts.token or "csrf-test"),
		CONTENT_LENGTH = tostring(#(opts.upload or ""))
	}
	request.path = opts.path or "/api/version"
	request.opened, request.closed, request.queries = 0, 0, 0
	request.wire, request.body, request.headers, request.logs = "", "", {}, ""
	local data = opts.data or response
	request.reply = opts.reply or ("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n" ..
		"Content-Length: " .. #data .. "\r\nSet-Cookie: ignored\r\n\r\n" .. data)
	local handler = opts.diagnostics and controller.diagnostics or controller.api
	if legacy or opts.ucode_coroutine then
		local co = coroutine.create(handler)
		repeat
			local ok, event, k, v = coroutine.resume(co)
			assert(ok, event)
			if coroutine.status(co) == "suspended" then record(event, k, v) end
		until coroutine.status(co) == "dead"
	else
		handler()
	end
	assert(request.status == expected, ("Expected HTTP %d, got %s"):format(expected, tostring(request.status)))
	assert(request.opened == request.closed, "Unbalanced socket lifetime")
	assert(request.opened <= 1, "The request was replayed")
	if expected == 403 then assert(request.opened == 0 and request.queries == 0) end
	if error_code then
		assert(request.json and request.json.code == error_code, "Expected " .. error_code)
	end
	return request
end

local get = exchange({grant = "write"}, 200)
assert(get.wire:match("^GET /api/version HTTP/1%.0\r\n"))
assert(get.body == response and get.headers["content-type"] == "application/json")
assert(not get.headers["set-cookie"])

local post = exchange({path = "/api/selfcheck", upload = "{}", cached = true}, 200)
assert(post.wire:match("^POST /api/selfcheck ") and post.wire:match("\r\n\r\n(.*)$") == "{}")
assert(not post.wire:find("csrf-test", 1, true))
local bytes = string.rep("A\0B\r\n", 70)
local stream = exchange({upload = bytes, mime = "application/octet-stream", data = bytes}, 200)
assert(stream.wire:match("\r\n\r\n(.*)$") == bytes and stream.body == bytes)
exchange({reply = "HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n"}, 502, "E105")
local truncated = exchange({reply = "HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\nab"}, 200)
assert(truncated.body == "ab" and not truncated.json and truncated.logs:find("E105"))

exchange({anonymous = true}, 403, "E107")
exchange({grant = "read"}, 403, "E107")
exchange({upload = "{}", token = "invalid"}, 403, "E107")
exchange({diagnostics = true, anonymous = true}, 403, "E107")
assert(exchange({diagnostics = true, upload = "{}"}, 405).queries == 0)
local down = exchange({diagnostics = true, missing = true, stopped = true}, 200)
assert(down.json.backend.code == "E101" and down.json.services.server == "stopped")
assert(down.opened == 0 and down.json.capabilities.lua_version)
local missing = exchange({diagnostics = true, missing = true}, 200)
assert(missing.json.backend.code == "E102" and missing.json.services.server == "running")
local healthy = exchange({diagnostics = true}, 200).json
assert(healthy.backend.ok and healthy.backend.status == 200)
assert(healthy.components.fw3 == "present" and healthy.components.fw4 == "missing")
assert(healthy.components.openclash == "present")
assert(healthy.capabilities.runtime == (legacy and "Lua" or "ucode + Lua"))
assert(exchange({diagnostics = true, data = "invalid"}, 200).json.backend.code == "E106")

-- Dependency probes require the same access as the main diagnostics, even
-- when no backend is running. Never relay arbitrary helper output.
local old_popen, old_parse = io.popen, package.loaded["luci.jsonc"].parse
local probes = 0
io.popen = function(command)
	assert(command == "/usr/sbin/ps5-manage-doctor --dependencies 2>/dev/null")
	probes = probes + 1
	return { read = function(_, n) assert(n == 1024); return "probe" end, close = function() end }
end
package.loaded["luci.jsonc"].parse = function(text)
	assert(text == "probe")
	return request.dependency_data
end
exchange({diagnostics = true, scope = "dependencies", anonymous = true}, 403, "E107")
exchange({diagnostics = true, scope = "dependencies", upload = "{}"}, 405)
assert(probes == 0)
local probe = exchange({diagnostics = true, scope = "dependencies", missing = true, stopped = true,
	dependency_data = {architecture = "aarch64_cortex-a53", package = "installed", python = "ok",
		cryptography = "broken", index = "unlisted", free_kib = 32000, code = "D204"}}, 200)
assert(probes == 1 and probe.opened == 0 and probe.queries == 0)
assert(probe.json.architecture == "aarch64_cortex-a53" and probe.json.code == "D204")
assert(probe.json.index == "unlisted" and probe.json.cryptography == "broken" and probe.json.free_kib == 32000)
local scrubbed = exchange({diagnostics = true, scope = "dependencies",
	dependency_data = {architecture = "https://secret", package = "secret", free_kib = -1, code = "secret",
		cache_url = "secret", python = true, cryptography = {"broken"}}}, 200).json
assert(not scrubbed.cache_url and not scrubbed.free_kib and scrubbed.architecture == "unknown")
assert(scrubbed.code == "unknown" and scrubbed.package == "unknown" and scrubbed.cryptography == "unknown")
exchange({diagnostics = true, scope = "dependencies"}, 503, "E108")
io.popen, package.loaded["luci.jsonc"].parse = old_popen, old_parse

exchange({errno = 2}, 502, "E102")
local stopped = exchange({errno = 2, ucode_coroutine = true}, 502, "E102")
assert(not stopped.logs:find("traceback") and not stopped.json.error:find("traceback"))
exchange({errno = 111}, 502, "E103")
local timeout = exchange({timeout = true, upload = '{"marker":"private-test"}'}, 504, "E104")
assert(timeout.logs:find("E104") and not timeout.logs:find("private-test", 1, true))
exchange({reply = "not an HTTP status\r\n\r\n"}, 502, "E105")

-- Only the non-coroutine ucode adapter can fall back to plain pcall.
package.loaded["luci.util"].copcall = nil
if legacy then
	assert(exchange({}, 503, "E108").wire == "")
else
	assert(exchange({}, 200).body == response)
end
print("LuCI bridge passed (" .. arg[1] .. ")")
