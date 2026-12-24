-- One local request per operation. No replay, including on partial uploads.
local http = require "luci.http"
local compat = require "luci.ps5manage.compat"
local M = {}
local socket_path = "/var/run/ps5-manage/luci.sock"

local function socket_error(errno, default)
	if errno == 11 or errno == 110 then error("E104", 0) end
	error(default, 0)
end

local function send(sock, data)
	while #data > 0 do
		local count, errno = sock:send(data)
		if not count or count <= 0 then return false, errno end
		data = data:sub(count + 1)
	end
	return true
end

local function upload(sock)
	-- Older LuCI may already have parsed the body. Use only one source.
	local received, sending, errno = 0, true, nil
	http.setfilehandler(function(_, chunk)
		if chunk and #chunk > 0 then
			received = received + #chunk
			if sending then sending, errno = send(sock, chunk) end
		end
		return true
	end)
	local cached = http.content()
	if received == 0 and type(cached) == "string" then
		received = #cached
		sending, errno = send(sock, cached)
	end
	-- If the receiver closed early (e.g. 413), still read its HTTP response.
	if not sending and (errno == 11 or errno == 110) then error("E104", 0) end
	return received
end

local function read_head(sock)
	local buffer, pos = "", nil
	repeat
		local chunk, errno = sock:recv(4096)
		if not chunk or #chunk == 0 then socket_error(errno, "E105") end
		buffer = buffer .. chunk
		pos = buffer:find("\r\n\r\n", 1, true)
		if (pos or #buffer) > 32768 then error("E105", 0) end
	until pos
	local head = buffer:sub(1, pos - 1)
	local code, reason = head:match("^HTTP/1%.[01] (%d%d%d) ([^\r\n]*)")
	if not code then error("E105", 0) end
	local headers, length = {}, nil
	for key, value in head:gmatch("\r\n([%w%-]+):[ \t]*([^\r\n]+)") do
		local name = key:lower()
		if name == "content-length" then
			if not value:match("^%d+$") then error("E105", 0) end
			length = tonumber(value)
		end
		if name == "content-type" or name == "content-disposition" or name == "content-length" then
			headers[key] = value
		end
	end
	return tonumber(code), reason, headers, length, buffer:sub(pos + 4)
end

local function forward(req, sock)
	local timeout = req.probe and 2 or 300
	sock:setopt("socket", "rcvtimeo", timeout)
	sock:setopt("socket", "sndtimeo", timeout)
	local connected, errno = sock:connect(socket_path)
	if not connected then socket_error(errno, errno == 2 and "E102" or "E103") end

	req.stage = "send"
	local headers = { req.method .. " " .. req.path .. " HTTP/1.0", "Host: localhost", "Connection: close" }
	if req.length then
		headers[#headers + 1] = "Content-Length: " .. req.length
		headers[#headers + 1] = "Content-Type: " .. req.ctype
		if req.filename then headers[#headers + 1] = "X-Filename: " .. req.filename end
	end
	local sent, err = send(sock, table.concat(headers, "\r\n") .. "\r\n\r\n")
	if not sent then socket_error(err, "E103") end
	if req.length and tonumber(req.length) > 0 and upload(sock) ~= tonumber(req.length) then
		error("E105", 0)
	end

	req.stage = "headers"
	local status, reason, fields, length, chunk = read_head(sock)
	if req.probe and (status ~= 200 or not length or length > 8192) then error("E105", 0) end
	-- Reject an empty/truncated reply before sending a successful status.
	if length and length > 0 and #chunk == 0 then
		chunk, errno = sock:recv(8192)
		if not chunk or #chunk == 0 then socket_error(errno, "E105") end
	end
	if length and #chunk > length then error("E105", 0) end
	if not req.probe then
		req.stage = "output"
		http.status(status, reason)
		req.started = true
		http.header("Cache-Control", "no-store")
		http.header("X-Content-Type-Options", "nosniff")
		http.header("Content-Security-Policy", "default-src 'none'; sandbox")
		for key, value in pairs(fields) do http.header(key, value) end
	end

	local total, body = 0, ""
	while true do
		if #chunk > 0 then
			total = total + #chunk
			if length and total > length then error("E105", 0) end
			if req.probe then
				body = body .. chunk
			else
				compat.write(chunk)
			end
		end
		if total == length then break end
		chunk, errno = sock:recv(8192)
		if not chunk or #chunk == 0 then
			if errno or (length and total ~= length) then socket_error(errno, "E105") end
			break
		end
	end
	if req.probe then
		local obj, code = compat.parse_json(body)
		if not obj or type(obj.version) ~= "string" or obj.version == "" then error(code or "E106", 0) end
	end
	return status
end

local function request(req)
	req.stage = "connect"
	local sock, code = compat.socket()
	if not sock then return false, code end
	-- A probe never calls a LuCI HTTP sink. It can run even without copcall.
	local protect = req.probe and pcall or compat.protected_call
	local ok, result = protect(forward, req, sock)
	sock:close()
	if ok then return true, result end
	-- LuCI's coroutine copcall appends a traceback to the original error.
	-- Only the exact error code on the first line may leave the bridge.
	local first = type(result) == "string" and result:match("^[^\r\n]+")
	return false, first and first:match("^E10[1-8]$") or "E105"
end

function M.probe()
	return request({ method = "GET", path = "/api/version", probe = true })
end

function M.relay(req)
	local ok, code = request(req)
	if not ok then
		compat.log(code, req.stage)
		-- Once the response has begun, appending an error would corrupt a download.
		if not req.started then return code end
	end
end

return M
