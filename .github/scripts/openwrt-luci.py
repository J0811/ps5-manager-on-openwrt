"""Test the installed LuCI application from inside a disposable OpenWrt VM."""
import http.client
import ipaddress
import json
from pathlib import Path
import re
import ssl
import subprocess
import sys
import time
from urllib.parse import urlencode


ROOT = "/cgi-bin/luci/admin/services/ps5-manage"
LOOPBACK = "127.0.0.1"
MODES = ("languages", "plugin-baseline", "plugin-upgraded", "plugin-auto", "plugin-resumed",
         "fresh", "online", "offline", "recovered",
         "observe", "gateway", "blocked-tcp", "blocked-udp", "matched", "filter-only", "redirect-only")


def check(condition, message):
    if not condition:
        sys.exit(f"LuCI check failed: {message}")


class LuCI:
    cookie = None
    tls = False

    def request(self, path, data=None, content_type=None, *, language=None, preference=None):
        # Never follow a Location header to another host, even on login.
        if self.tls:
            # uhttpd generates a self-signed certificate in the disposable VM.
            conn = http.client.HTTPSConnection(LOOPBACK, timeout=60, context=ssl._create_unverified_context())
        else:
            conn = http.client.HTTPConnection(LOOPBACK, timeout=60)
        headers = {"Connection": "close"}
        if language:
            headers["Accept-Language"] = language
        if self.cookie:
            headers["Cookie"] = self.cookie
            if preference:
                # Only this request gets an override. Keep the session cookie unchanged.
                headers["Cookie"] += "; ps5_language=" + preference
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
        script = re.search(r'src="(/[^"]*/ps5-manage/(?:en/|ja/)?diagnostics\.js\?v=[\w.-]+)"', page)
        check(script and 'id="diag-refresh"' in page and 'id="diag-export"' in page
              and '@PS5_VERSION@' not in page, "diagnostics section in settings")
        status, _, body = self.request(script[1])
        check(status == 200 and b"PS5_DIAGNOSTICS_URL" in body, f"diagnostics.js HTTP {status}")
        return params["PS5_CSRF"]

    def api(self, name, token=None, expected=200, *, port=15353, payload=None):
        if name == "ports":
            path = ROOT + "/network_action?" + urlencode({"action": "ports", "port": port})
        elif name == "diagnostics":
            path = ROOT + "/diagnostics"
        elif name == "dependencies":
            path = ROOT + "/diagnostics?scope=dependencies"
        else:
            path = ROOT + "/api?" + urlencode({"path": "/api/" + name})
        if token is None:
            status, headers, body = self.request(path)
        else:
            status, headers, body = self.request(path, json.dumps(payload or {}).encode(), "application/json; csrf=" + token)
        print("GET" if token is None else "POST", name, status)
        check(status == expected, f"{name} expected HTTP {expected}, got {status}")
        check(headers.get_content_type() == "application/json", f"{name} content type")
        obj = json.loads(body)
        check(isinstance(obj, (dict, list)), f"{name} JSON payload")
        return obj


def check_languages(client, state, language, expected):
    # The standalone service listens on the LAN address, not necessarily loopback.
    # Only contact a numeric IPv4 assigned here. Never forward LuCI credentials.
    host = str(ipaddress.IPv4Address(state["status"]["host_ip"]))
    port = state["service"]["ports"]["admin"]
    addresses = subprocess.check_output(["ip", "-4", "addr", "show"], text=True)
    check(host in re.findall(r"\binet ([0-9.]+)/", addresses) and type(port) is int and 0 < port <= 65535,
          "local standalone listener address")
    labels = {
        "settings": ("设置与自检", "Settings and self-check", "設定とセルフチェック"),
        "network": ("网络模式", "Network mode", "ネットワークモード"),
        "network_diag": ("网关运行状态", "Gateway runtime status", "ゲートウェイの稼働状態"),
        "overview": ("服务概览", "Service overview", "サービス概要"),
    }
    login = ("管理员登录", "Administrator sign-in", "管理者ログイン")
    # Old plugin cookies and the browser must not override the router.
    preference = "zh" if expected != "zh" else "ja"
    index = ("zh", "en", "ja").index(expected)
    prefix = expected + "/" if index else ""
    for path in labels:
        status, _, body = client.request(ROOT + "/" + path, language=language, preference=preference)
        check(status == 200 and b"data-ps5-language" not in body and labels[path][index].encode() in body,
              f"LuCI {path} language {expected} HTTP {status}")
        if path == "settings":
            check(f"/ps5-manage/{prefix}diagnostics.js?v=".encode() in body,
                  f"LuCI {expected} diagnostics script")
            check(f"/ps5-manage/{prefix}proxy_routes.js?v=".encode() in body,
                  f"LuCI {expected} proxy editor")
    headers = {"Accept-Language": language, "Host": f"{host}:{port}"}
    headers["Cookie"] = "ps5_language=" + preference
    conn = http.client.HTTPSConnection(host, port, timeout=30, context=ssl._create_unverified_context())
    try:
        conn.request("GET", "/", headers=headers)
        response = conn.getresponse()
        body = response.read()
        tag = expected if index else "zh-CN"
        suffix = "." + expected if index else ""
        check(response.status == 200 and f'<html lang="{tag}">'.encode() in body
              and b"data-ps5-language" not in body and login[index].encode() in body
              and f'/core{suffix}.js'.encode() in body, f"standalone {expected} HTTP {response.status}")
        vary = {v.strip().lower() for v in response.getheader("Vary", "").split(",")}
        check("accept-language" in vary and "cookie" not in vary, "standalone language cache headers")
    finally:
        conn.close()
    print("LuCI and standalone", expected, "passed with Accept-Language", language)


def disposable_guest():
    return Path("/dev/vdb").is_block_device() and Path("/tmp/openwrt-guest.sh").is_file()


def exercise_languages(client):
    # Explicitly opt into changing configuration only on the disposable QEMU guest.
    check(disposable_guest(), "guest expected")
    token = client.settings()
    initial = client.api("proxy")
    check(initial["mode"] == "direct" and set(initial["routes"].values()) == {"inherit"},
          "legacy proxy migration")
    changes = {"index": "direct", "download": "auto", "notify": "passwall2"}
    saved = client.api("proxy", token, payload={"routes": changes})
    check(saved["mode"] == "direct" and all(saved["routes"][k] == v for k, v in changes.items()),
          "per-purpose save changed global proxy")
    legacy = client.api("proxy", token, payload={"mode": "direct"})
    check(legacy["routes"] == saved["routes"], "legacy editor erased per-purpose settings")
    print("Migrated legacy proxy and preserved custom routes")
    state = client.api("state")
    config = Path("/etc/config/luci")
    original = config.read_bytes()
    try:
        # No translation package downloads are needed to simulate registered tags.
        subprocess.run(["uci", "set", "luci.languages=internal"], check=True)
        for key in ("ja", "zh_cn"):
            subprocess.run(["uci", "set", "luci.languages." + key + "=" + key], check=True)
        for lang, accept, expected in (
                ("zh_cn", "en-US", "zh"), ("en", "ja-JP", "en"), ("ja", "zh-CN", "ja"),
                ("auto", "xx-YY,ja-JP;q=0.9", "ja"), ("auto", "zh-CN", "zh"),
                ("auto", "xx-YY", "en")):
            subprocess.run(["uci", "set", "luci.main.lang=" + lang], check=True)
            subprocess.run(["uci", "commit", "luci"], check=True)
            check_languages(client, state, accept, expected)
    finally:
        subprocess.run(["uci", "-q", "revert", "luci"], check=False)
        config.write_bytes(original)
    print("LuCI and standalone follow router language, including auto and legacy cookies")


def check_plugin_defaults(plan):
    check(plan["mode"] == "manual" and plan["interval_hours"] == 24 and plan["plugins"] == [],
          "plugin schedule was enabled or preselected by default")
    check(plan["running"] is False and plan["last_run"] == plan["next_run"] == 0,
          "unexpected plugin check on startup")


def check_plugin_upgrade(client, before):
    # Set a real schedule through the baseline's API. After the upgrade, check
    # the exact deadline and return to defaults before the separate run test.
    check(disposable_guest(), "guest expected")
    sys.path[:0] = ["/usr/lib/ps5-manage/server", "/usr/lib/ps5-manage/vendor"]
    from server import RepoManager
    from storage import atomic_write_json

    token = client.settings()
    snapshot = Path("/tmp/plugin-deadline")
    schedule = Path("/etc/ps5-manage/data/plugin-auto.json")
    repo = RepoManager("/srv/ps5-manage")
    filename = "upgrade-test.bin"
    marker = "a" * 64
    if before:
        check_plugin_defaults(client.api("repo/auto"))
        plan = client.api("repo/auto", token, payload={"mode": "notify", "interval_hours": 48, "plugins": []})
        snapshot.write_text(str(plan["next_run"]))
        # A synthetic deduplication marker and inert text revisions exercise
        # persisted state without contacting a real channel or plugin source.
        data = json.loads(schedule.read_text())
        data["notified"] = [marker]
        atomic_write_json(schedule, data)
        repo.add(filename, b"old revision", "upgrade-test", version="1.0")
        repo.upgrade(filename, filename, b"new revision", version="1.1")
    else:
        plan = client.api("repo/auto")
    check(plan["mode"] == "notify" and plan["interval_hours"] == 48 and plan["plugins"] == [],
          "upgrade lost scheduled notifications")
    check(plan["running"] is False and plan["last_run"] == 0 and plan["next_run"] == int(snapshot.read_text()) > 0,
          "upgrade ran or rescheduled a check")
    if not before:
        check((repo.payloads / filename).read_bytes() == b"new revision", "lost current plugin")
        record, = repo.history()["upgrade-test"]
        check((repo.versions / record["checksum"]).read_bytes() == b"old revision", "lost plugin history")
        repo.delete(filename)
        client.api("repo/auto", token, payload={"mode": "manual", "interval_hours": 24, "plugins": []})
        check(json.loads(schedule.read_text())["notified"] == [marker], "lost notification deduplication state")
        check_plugin_defaults(client.api("repo/auto"))


def exercise_plugins(client, resumed):
    # Only the empty, disposable guest may change or run a schedule. No upstream
    # fetch or notification should be needed, even on the first manual run.
    check(disposable_guest(), "guest expected")
    token = client.settings()
    plan = client.api("repo/auto")
    check(plan["choices"] == [] and plan["subscribers"] == 0, "expected an empty plugin test environment")
    check("plugin.updates" in client.api("notify")["events"], "plugin update event missing")
    if not resumed:
        check_plugin_defaults(plan)
        settings = {"mode": "notify", "interval_hours": 12, "plugins": []}
        for path, body in (("repo/auto", settings), ("repo/auto/run", {})):
            check(client.api(path, "invalid", 403, payload=body).get("code") == "E107",
                  f"invalid CSRF token accepted for {path}")
        client.api("repo/auto/run", token, 400)
        for invalid in ({"mode": "invalid"}, {"interval_hours": 1}, {"mode": "sync", "plugins": ["missing"]}):
            client.api("repo/auto", token, 400, payload={**settings, **invalid})
        check_plugin_defaults(client.api("repo/auto"))
        saved = client.api("repo/auto", token, payload=settings)
        check(saved["mode"] == "notify" and saved["interval_hours"] == 12, "plugin schedule save")
        client.api("repo/auto/run", token)
        deadline = time.monotonic() + 20
        while True:
            plan = client.api("repo/auto")
            if not plan["running"] and plan["last_result"]:
                break
            check(time.monotonic() < deadline, "empty plugin check did not finish")
            time.sleep(0.5)
    check(plan["mode"] == "notify" and plan["interval_hours"] == 12 and plan["plugins"] == [],
          "plugin schedule did not persist")
    check(plan["running"] is False and 0 < plan["last_run"] < plan["next_run"],
          "plugin schedule timestamps missing")
    result = plan["last_result"] or {}
    check(result.get("status") == "empty" and result["synced"] == result["queued"] == 0,
          "expected an empty plugin run without writes or notifications")
    if resumed:
        client.api("repo/auto", token, payload={"mode": "manual", "interval_hours": 24, "plugins": []})
        disabled = client.api("repo/auto")
        check(disabled["mode"] == "manual" and disabled["next_run"] == 0, "plugin schedule still active")


def check_ports(client, token, port):
    result = client.api("ports", token, port=port)
    check(result.get("ok") is True, "port check")
    for proto in ("tcp", "udp"):
        check(result.get(proto) in ("free", "conflict", "own", "unknown"), f"port check {proto}")
    recommended = result.get("recommended")
    check(type(recommended) is int and 0 <= recommended <= 65535, "port recommendation")
    check(not recommended or port != recommended or result["tcp"] == result["udp"] == "free",
          "recommended an occupied port")
    return result


def check_conflict(client, token, network, proto):
    # Run these checks promptly while the candidate is still in the grace
    # period. The guest separately checks restoration of the saved settings.
    check(client.api("version").get("ready") is False, "unhealthy gateway reported ready")
    state = client.api("state")
    status = state["status"]
    check(status["gateway"] == status["dns"] == "error" and status["gateway_error"],
          "missing gateway failure")
    check(network["policy"] == "absent", "failed gateway left active rules")
    ports = check_ports(client, token, 5353)
    for name in ("tcp", "udp"):
        wanted = "conflict" if name == proto else "free"
        check(ports[name] == network["port_dns_" + name] == wanted, f"wrong {name} listener state")
    check(ports["recommended"] == 15353, "expected the free default DNS port")
    rows = client.api("selfcheck", token)["last"]["results"]
    statuses = {row["id"]: row["status"] for row in rows}
    check(statuses.get("gateway") == "fail", "IPv4 failure missed in self-check")


def exercise(client, mode):
    token = client.settings()
    diag = client.api("diagnostics")
    caps = diag["capabilities"]
    print("LuCI runtime:", caps["runtime"], caps["lua_version"])
    check(caps["nixio"] and caps["json"], "Lua runtime dependencies")
    network = diag["network"]
    blocked = mode.startswith("blocked-")
    gateway = blocked or mode in ("gateway", "matched", "filter-only", "redirect-only")
    expected = "gateway" if gateway else "observe" if mode == "observe" else "management"
    check(network.get("mode") == expected, "network mode in local diagnostics")
    for key in ("openclash", "port_dns", "port_admin", "port_manual", "port_repo", "policy"):
        check(re.fullmatch("[a-z_]+", network.get(key, "")), f"invalid network field {key}")
    print("Network:", expected, network["policy"], network["port_admin"], network["port_dns"])
    for key in ("ipv6_forwarding", "ipv6_ra", "ipv6_default_route"):
        check(network.get(key) in ("enabled", "disabled", "unknown"), f"invalid {key}")
    for proto in ("tcp", "udp"):
        owner = network["port_dns_" + proto]
        check(owner in ("own", "free", "conflict", "unknown"), f"invalid {proto} port owner")
        if not gateway:
            # An unrelated listener such as Avahi on UDP 5353 can remain.
            check(owner != "own", f"unexpected policy DNS {proto} listener")
    if not blocked:
        desired = "matched" if mode == "matched" else "loaded" if gateway else "absent"
        check(network["policy"] == desired, "gateway rules in diagnostics")
        for key, switch in (("dns", "gateway_dns"), ("manual", "gateway_manual"), ("forward", "gateway_filter")):
            active = gateway and (mode != "filter-only" or key == "forward") and (
                mode != "redirect-only" or key != "forward")
            if gateway:
                check(network[switch] == ("enabled" if active else "disabled"), switch)
            hits = "matched" if key == "dns" and mode == "matched" else "idle" if active else "disabled"
            check(network[key + "_hits"] == hits, f"expected {key} counters {hits}")
        if mode == "matched":
            check(network["dns_packets"] >= 2, "missing client DNS packets")
            return
    if mode in ("online", "offline"):
        packages = client.api("dependencies")
        check(packages.get("architecture") and packages.get("free_kib", 0) > 0, "architecture and storage")
        check(packages.get("package") == "installed" and packages.get("python") == "ok"
              and packages.get("cryptography") == "ok", "runtime dependencies")
        check(packages.get("index") in ("listed", "unlisted", "unknown"), "local package index status")
        status, _, body = client.request(ROOT + "/network_diag")
        check(status == 200 and b'id="diag-runtime"' in body and b'id="diag-export"' in body
              and b"@PS5_VERSION@" not in body, "network diagnostics page")
        check(client.api("ports", "invalid", 403).get("code") == "E107", "port check CSRF")
        client.api("ports", expected=405)
        client.api("ports", token, 400, port=65536)
        check_ports(client, token, 15353)
    services = diag["services"]
    check(services["host"] == services["repo"] == "running", "guide or repository service down")
    if mode == "offline":
        check(services["server"] == "stopped" and diag["backend"].get("code") == "E101",
              "diagnostics must identify the stopped backend")
        check(client.api("version", expected=502).get("code") in ("E102", "E103"), "offline bridge error")
        return
    check(services["server"] == "running" and diag["socket"] == "present", "main service or socket")
    check(diag["backend"]["ok"] and diag["backend"]["status"] == 200, "backend version probe")
    if blocked:
        check_conflict(client, token, network, mode.split("-")[1])
        return
    version = client.api("version")
    check(version.get("version") and version.get("ready"), "backend not ready")
    state = client.api("state")
    service = state["service"]
    check(service["network_mode"] == expected, "service and UCI network mode disagree")
    dns = gateway and mode != "filter-only"
    check(state["status"]["gateway"] == ("active" if gateway else "disabled"), "gateway state")
    check(state["status"]["dns"] == ("running" if dns else "disabled"), "policy DNS state")
    check(bool(service["ps5_ip"]) == gateway, "policy target")
    if dns:
        ports = check_ports(client, token, 5353)
        check(ports["tcp"] == ports["udp"] == "own", "DNS bind ownership")
    if mode in ("filter-only", "redirect-only"):
        return
    if mode == "observe":
        check(bool(service["observe_ip"]) == (network["target"] == "configured"), "observe target")
        count = service["observed_connections"]
        check((type(count) is int and count >= 0) if service["observe_ip"] else count is None,
              "connection count")
        for name in ("config", "rollback", "allow", "backup/restore"):
            error = client.api(name, token, expected=409)
            check("只读检查" in error.get("error", ""), f"missing read-only response for {name}")
    else:
        check(not service["observe_ip"] and service["observed_connections"] is None, "unexpected observation")
    if mode == "online":
        for path, marker in (("network", "network_mode"), ("ps5", "ps5-add-form"),
                             ("policy", "pol-mode"), ("overview", "network_mode")):
            status, _, body = client.request(ROOT + "/" + path)
            check(status == 200 and marker.encode() in body, f"{path} page HTTP {status}")
            if path == "network":
                check(b'PS5_NETWORK_ACTION_URL' in body and b'id="preview-check"' in body
                      and b'network_preview.js?v=' in body and b'@PS5_VERSION@' not in body, "gateway preview")
            print("LuCI page", path, status)
    if mode == "fresh":
        check_plugin_defaults(client.api("repo/auto"))
        ports = check_ports(client, token, 15353)
        check(ports["tcp"] == ports["udp"] == "free", "fresh DNS ports")
        return
    proxy = client.api("proxy")
    keys = {"service", "webkit", "index", "download", "notify"}
    check(set(proxy["routes"]) == set(proxy["effective_routes"]) == keys, "proxy purposes")
    check(isinstance(proxy["providers"], list) and "password" not in proxy, "proxy disclosure")
    if mode == "online":
        client.api("proxy/test", token, 400, payload={"purpose": "invalid"})
        denied = client.api("proxy/test", token, 502, payload={
            "mode": "direct", "routes": {"index": "configured"}, "purpose": "index"})
        check(denied.get("error"), "unavailable proxy was not blocked")
        check(client.api("proxy")["routes"] == proxy["routes"], "proxy test changed saved routes")
    for name in ("selfcheck", "notify", "updates", "host/updates", "saves/auto", "repo/auto"):
        client.api(name)
    check(client.api("selfcheck", "invalid", 403).get("code") == "E107", "invalid CSRF token accepted")
    rows = client.api("selfcheck", token)["last"]["results"]
    statuses = {row["id"]: row["status"] for row in rows}
    print("Self-check:", statuses)
    if disposable_guest():
        for row in rows:
            if row["status"] == "fail":
                print("Guest self-check failed:", row["id"], repr(str(row.get("detail", ""))[:180]))
    for name in ("certificates", "repo", "conntrack", "resources"):
        check(statuses.get(name) in ("ok", "warn"), f"missing or unsuccessful {name} self-check")
    check(statuses.get("dns") == ("ok" if gateway else "skip"), "policy DNS self-check")
    if not gateway:
        check(all(statuses.get(k) == "skip" for k in ("gateway", "upstream", "ps5")),
              "unexpected gateway self-check")
    else:
        check(statuses.get("gateway") == "ok", "IPv4 gateway self-check")
        check(network["ipv6_forwarding"] == "enabled" and state["status"]["ipv6_forwarding"],
              "missing IPv6 forwarding evidence")
        check(statuses.get("ipv6") == "warn", "missing independent IPv6 warning")
    check(statuses.get("ipv6") in ("ok", "warn", "skip"), "IPv6 self-check")
    check(all(row["status"] in ("ok", "warn", "skip") for row in rows), "self-check failures")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        sys.exit("Usage: openwrt-luci.py " + "|".join(MODES) + " < temporary-password")
    mode = sys.argv[1]
    client = LuCI()
    password = sys.stdin.readline().rstrip("\r\n")
    check(password, "an ephemeral guest password is required")
    client.login(password)
    try:
        if mode == "languages":
            exercise_languages(client)
        elif mode in ("plugin-baseline", "plugin-upgraded"):
            check_plugin_upgrade(client, before=mode == "plugin-baseline")
        elif mode in ("plugin-auto", "plugin-resumed"):
            exercise_plugins(client, resumed=mode == "plugin-resumed")
        else:
            exercise(client, mode)
    finally:
        client.request("/cgi-bin/luci/admin/logout")
    print(f"LuCI {mode} passed")


if __name__ == "__main__":
    main()
