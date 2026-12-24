"""Test the installed LuCI application from inside a disposable OpenWrt VM."""
import http.client
import json
import re
import ssl
import sys
from urllib.parse import urlencode


ROOT = "/cgi-bin/luci/admin/services/ps5-manage"
LOOPBACK = "127.0.0.1"


def check(condition, message):
    if not condition:
        sys.exit(f"LuCI check failed: {message}")


class LuCI:
    cookie = None
    tls = False

    def request(self, path, data=None, content_type=None):
        # Never follow a Location header to another host, even on login.
        if self.tls:
            # uhttpd generates a self-signed certificate in the disposable VM.
            conn = http.client.HTTPSConnection(LOOPBACK, timeout=60, context=ssl._create_unverified_context())
        else:
            conn = http.client.HTTPConnection(LOOPBACK, timeout=60)
        headers = {"Connection": "close"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        if content_type:
            headers["Content-Type"] = content_type
        try:
            conn.request("GET" if data is None else "POST", path, data, headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def login(self, password):
        path = ROOT + "/diagnostics"
        status, headers, body = self.request(path)
        if status in (301, 302, 307, 308) and headers.get("Location", "").startswith("https://"):
            self.tls = True
            status, headers, body = self.request(path)
        check(status in (401, 403) and b'"capabilities"' not in body, f"anonymous diagnostics HTTP {status}")
        form = urlencode({"luci_username": "root", "luci_password": password})
        status, headers, _ = self.request(ROOT + "/settings", form, "application/x-www-form-urlencoded")
        for value in headers.get_all("Set-Cookie", []):
            cookie = value.split(";", 1)[0]
            if re.fullmatch(r"sysauth(?:_https?)?=[\w-]+", cookie):
                self.cookie = cookie
        check(status in (302, 303) and self.cookie, f"login HTTP {status}")
        print("Anonymous access denied, LuCI login passed")

    def settings(self):
        status, _, body = self.request(ROOT + "/settings")
        check(status == 200, f"settings HTTP {status}")
        page = body.decode()
        params = dict(re.findall(r"window\.(PS5_\w+)\s*=\s*'([^']*)'", page))
        check(params.get("PS5_API_URL") == ROOT + "/api", "API URL in settings")
        check(params.get("PS5_DIAGNOSTICS_URL") == ROOT + "/diagnostics", "diagnostics URL in settings")
        check(re.fullmatch(r"[\w-]+", params.get("PS5_CSRF", "")), "CSRF token in settings")
        script = re.search(r'src="(/[^"]*/ps5-manage/diagnostics\.js\?v=[\w.-]+)"', page)
        check(script and 'id="diag-refresh"' in page, "diagnostics section in settings")
        status, _, body = self.request(script[1])
        check(status == 200 and b"PS5_DIAGNOSTICS_URL" in body, f"diagnostics.js HTTP {status}")
        return params["PS5_CSRF"]

    def api(self, name, token=None, expected=200):
        path = ROOT + "/diagnostics"
        if name != "diagnostics":
            path = ROOT + "/api?" + urlencode({"path": "/api/" + name})
        if token is None:
            status, headers, body = self.request(path)
        else:
            status, headers, body = self.request(path, b"{}", "application/json; csrf=" + token)
        print("GET" if token is None else "POST", name, status)
        check(status == expected, f"{name} expected HTTP {expected}, got {status}")
        check(headers.get_content_type() == "application/json", f"{name} content type")
        obj = json.loads(body)
        check(isinstance(obj, (dict, list)), f"{name} JSON payload")
        return obj


def exercise(client, mode):
    token = client.settings()
    diag = client.api("diagnostics")
    caps = diag["capabilities"]
    print("LuCI runtime:", caps["runtime"], caps["lua_version"])
    check(caps["nixio"] and caps["json"], "Lua runtime dependencies")
    services = diag["services"]
    check(services["host"] == services["repo"] == "running", "guide or repository service down")
    if mode == "offline":
        check(services["server"] == "stopped" and diag["backend"].get("code") == "E101",
              "diagnostics must identify the stopped backend")
        check(client.api("version", expected=502).get("code") in ("E102", "E103"), "offline bridge error")
        return
    check(services["server"] == "running" and diag["socket"] == "present", "main service or socket")
    check(diag["backend"]["ok"] and diag["backend"]["status"] == 200, "backend version probe")
    check(client.api("version").get("version"), "missing backend version")
    if mode == "fresh":
        return
    for name in ("state", "selfcheck", "notify", "proxy", "updates", "host/updates", "saves/auto"):
        client.api(name)
    check(client.api("selfcheck", "invalid", 403).get("code") == "E107", "invalid CSRF token accepted")
    rows = client.api("selfcheck", token)["last"]["results"]
    statuses = {row["id"]: row["status"] for row in rows}
    print("Self-check:", statuses)
    for name in ("dns", "certificates", "repo", "conntrack", "resources"):
        check(statuses.get(name) in ("ok", "warn"), f"missing or unsuccessful {name} self-check")
    check(all(row["status"] in ("ok", "warn", "skip") for row in rows), "self-check failures")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("fresh", "online", "offline", "recovered"):
        sys.exit("Usage: openwrt-luci.py fresh|online|offline|recovered < temporary-password")
    mode = sys.argv[1]
    client = LuCI()
    password = sys.stdin.readline().rstrip("\r\n")
    check(password, "an ephemeral guest password is required")
    client.login(password)
    try:
        exercise(client, mode)
    finally:
        client.request("/cgi-bin/luci/admin/logout")
    print(f"LuCI {mode} passed")


if __name__ == "__main__":
    main()
