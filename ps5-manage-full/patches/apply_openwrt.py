#!/usr/bin/env python3
"""Small, checked integration points for the upstream server shipped by OpenWrt."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
path = root / 'server/server.py'
source = path.read_text(encoding='utf-8')


def replace(old, new):
    global source
    if source.count(old) != 1:
        raise SystemExit(f'Incompatible upstream {path.name}, expected one {old!r}')
    source = source.replace(old, new, 1)


def replace_function(start, following, replacement):
    if source.count(start) != 1 or source.count(following) != 1:
        raise SystemExit(f'Cannot locate {start!r} in upstream server.py')
    replace(source[source.index(start):source.index(following, source.index(start))], replacement)


replace('from policy import ConfigStore, Firewall, LOCAL_DOMAINS',
        'from policy import ConfigStore, LOCAL_DOMAINS\n'
        'import openwrt_runtime\nfrom openwrt_runtime import RouterFirewall as Firewall')
replace('        name = static_name(self.path)',
        '        name = static_name(self.path)\n'
        '        if name in ("index.html", "index.en.html", "index.ja.html"):\n'
        '            name = openwrt_runtime.web_index(self.headers)')
vary = "self.send_header('Vary', 'Accept-Encoding')"
if source.count(vary) != 2:
    raise SystemExit("Expected cache variation for static files and 304 replies")
source = source.replace(vary, "self.send_header('Vary', 'Accept-Encoding, Accept-Language')")
replace("def _read_conntrack():\n    result = subprocess.run(['conntrack', '-L'],",
        "def _read_conntrack(console):\n"
        "    if not console:\n"
        "        return ''\n"
        "    result = subprocess.run(['conntrack', '-L', '-s', console],")
replace('conntrack=_read_conntrack,', 'conntrack=lambda: _read_conntrack(engine.firewall.console),')
replace('dns_events=lambda: list(engine.logs),',
        "dns_events=lambda: [row for row in list(engine.logs) if row.get('client') == engine.firewall.console],")
replace_function('def set_forwarding(enabled):', 'def initialize_engine(',
                 'def set_forwarding(enabled):\n'
                 '    # Router-wide forwarding belongs to OpenWrt, including on errors.\n'
                 '    pass\n\n\n')
replace_function('    def units(self):', '    def service_info(self):',
                 '    units = openwrt_runtime.units\n\n')
replace("            'subnet': get('subnet', ''),",
        "            'subnet': get('subnet', ''),\n"
        "            'network_mode': self.engine.firewall.mode,\n"
        "            'gateway_dns': self.engine.firewall.gateway_dns,\n"
        "            'gateway_manual': self.engine.firewall.gateway_manual,\n"
        "            'gateway_filter': self.engine.firewall.gateway_filter,\n"
        "            'observe_ip': self.engine.firewall.observe_ip,\n"
        "            'observed_connections': self.engine.firewall.observed_connections(),\n"
        "            'ps5_ip': self.engine.firewall.console,")
replace("gateway = 'error' if self.engine.gateway_error else 'active'",
        "gateway = 'error' if self.engine.gateway_error else "
        "('active' if self.engine.firewall.console else 'disabled')")
replace("'dns': 'running', 'gateway': gateway",
        "'dns': self.engine.firewall.dns_state, 'gateway': gateway")
replace("autoscan=True)", "autoscan=engine.firewall.mode != 'observe')")
replace("json.loads((data / 'credentials.json').read_text())",
        "openwrt_runtime.credentials(data, AuthManager.make_credentials)")
replace("        return credentials\n", "        (Path(credentials_path).parent / 'initial-password').unlink(missing_ok=True)\n"
                                    "        return credentials\n")
replace("HostUpdates(data, unit=host_unit, program_dir=program_dir)",
        "HostUpdates(data, unit=host_unit, host_path=program_dir.parent / 'host.py')")
replace("        document.setdefault('payloads', [])\n        return document",
        "        document.setdefault('payloads', [])\n"
        "        from openwrt_catalog import local_urls\n"
        "        return local_urls(document, self.payloads, self.base_url)")
replace("        route = _lookup(POST_ROUTES, POST_PREFIXES, self.path)",
        "        if path in ('/api/updates/apply', '/api/host/updates/apply'):\n"
        "            self.send_body(409, {'error': '请通过 OpenWrt 软件包管理器升级'})\n"
        "            return\n"
        "        route = _lookup(POST_ROUTES, POST_PREFIXES, self.path)")
# Enforce the same access-policy restriction on the direct API and LuCI.
# The raw backup handler normally checks its own session before reading the upload.
auth = "        if route.auth and not self.require_session(write=route.auth == 'write'):\n            return\n"
replace(auth, auth +
        "        if (path in ('/api/config', '/api/rollback', '/api/allow', '/api/backup/restore')\n"
        "                and self.server.app.engine.firewall.mode == 'observe'):\n"
        "            if route.auth or self.require_session(write=True):\n"
        "                self.send_body(409, {'error': '只读检查模式禁止修改或恢复访问策略'})\n"
        "            return\n")
replace("    initialize_engine(engine)\n", "")
replace("    dns_servers = start_dns(engine, '0.0.0.0', dns_port)",
        "    dns_servers = openwrt_runtime.start_gateway(engine, start_dns, initialize_engine)\n"
        "    bridge = openwrt_runtime.start_bridge(admin, AdminHandler)")
replace('    for server in [admin] + dns_servers:', '    for server in [bridge, admin] + dns_servers:')
replace("logging.info('DNS and gateway active; admin https://%s:%d', host_ip, admin_port)",
        "logging.info('Network mode %s, admin https://%s:%d', engine.firewall.mode, host_ip, admin_port)")
path.write_text(source, encoding='utf-8')

# A LuCI hostname may differ from the router's LAN address. Also check here
# before the manual add operation records a host or initiates a connection.
path = root / 'server/ps5.py'
source = path.read_text(encoding='utf-8')
replace("        if address not in ipaddress.ip_network(self.config.subnet, strict=False):",
        "        lan = ipaddress.ip_network(self.config.subnet, strict=False)\n"
        "        if (address in (lan.network_address, lan.broadcast_address) or address.is_loopback\n"
        "                or address.is_multicast or address.is_reserved or address.packed[0] == 0\n"
        "                or str(address) == self.config.host_ip):\n"
        "            raise ValueError('请输入可用的 PS5 地址，不能使用路由器或保留地址')\n"
        "        if address not in lan:")
path.write_text(source, encoding='utf-8')

# Rebase local links on the actual listener, never on the request Host header.
path = root / 'server/payload_repo.py'
source = path.read_text(encoding='utf-8')
replace("                data = target.read_bytes()\n            except OSError:",
        "                from openwrt_catalog import local_urls\n"
        "                host, port = self.server.server_address\n"
        "                document = local_urls(json.loads(target.read_bytes()), target.parent / 'payloads',\n"
        "                                      f'http://{host}:{port}/payloads/')\n"
        "                data = json.dumps(document, ensure_ascii=False).encode()\n"
        "            except (OSError, ValueError):")
path.write_text(source, encoding='utf-8')

# Accept policy DNS only from the selected console and the router's self-check.
path = root / 'server/dns_service.py'
source = path.read_text(encoding='utf-8')
# Do not share a UDP socket with another responder (especially an mDNS service).
replace("class UDPServer(LimitedThreads, socketserver.UDPServer):\n    allow_reuse_address = True",
        "class UDPServer(LimitedThreads, socketserver.UDPServer):\n    allow_reuse_address = False")
replace('            server.engine = engine\n',
        '            server.engine = engine\n'
        '            server.verify_request = lambda request, address: address[0] in (ip, engine.firewall.console)\n')
path.write_text(source, encoding='utf-8')

# Keep diagnostics actionable on OpenWrt. Gateway policy is opt-in.
path = root / 'server/selfcheck.py'
source = path.read_text(encoding='utf-8')
replace('from policy import LOCAL_DOMAINS', 'from policy import LOCAL_DOMAINS\nimport openwrt_runtime')
for name in ('dns', 'upstream'):
    header = f'def check_{name}(ctx):\n'
    replace(header, header +
            "    if not ctx.engine.firewall.gateway_dns:\n"
            "        return result('skip', '当前未启用策略 DNS')\n"
            "    if ctx.engine.firewall.dns_state != 'running':\n"
            "        return result('fail', '策略 DNS 未启动，请检查 TCP 和 UDP 端口占用')\n")
replace("    wrong = []\n    for name in LOCAL_DOMAINS:",
        "    wrong = []\n"
        "    try:\n"
        "        openwrt_runtime.dns_check(host, port)\n"
        "    except Exception:\n"
        "        return result('fail', '策略 DNS 的 TCP 或 UDP 本地应答异常')\n"
        "    for name in LOCAL_DOMAINS:")
replace('def check_gateway(ctx):\n',
        "def check_gateway(ctx):\n"
        "    if ctx.engine.firewall.console_error:\n"
        "        return result('fail', ctx.engine.firewall.console_error)\n"
        "    if not ctx.engine.firewall.console:\n"
        "        return result('skip', '当前未启用网关控制')\n")
replace_function("    try:\n        if probes.read_text('/proc/sys/net/ipv6/conf/all/forwarding')",
                 "    if problems:\n        return result('fail', '；'.join(problems)", "")
replace_function("def check_ipv6(ctx):", "def check_components(ctx):",
                 "def check_ipv6(ctx):\n    return openwrt_runtime.ipv6_risk(ctx)\n\n\n")
replace("    hosts = _known_ps5(ctx)\n",
        "    hosts = [ctx.engine.firewall.console] if ctx.engine.firewall.console else []\n")
replace("return result('skip', '还没有发现过 PS5')", "return result('skip', '当前未启用网关控制')")
replace("    asked = {str(row.get('client'))",
        "    if not ctx.engine.firewall.gateway_dns:\n"
        "        return result('skip', '策略 DNS 未启用，请在网络诊断中核对本机转发计数')\n"
        "    asked = {str(row.get('client'))")
replace('DNS 与网关都指向本机', '本机见到 DNS 和连接记录，其他出口未验证')
replace('PS5 网络指向', 'PS5 本机流量线索')
replace('sudo apt install conntrack', 'opkg install conntrack')
replace('sudo apt install python3-smbc', '需要适用于本机的 Python smbc 模块')
replace("'install.sh --with-extract'", "'需要 libarchive'")
replace('install.sh --with-extract（另需 libunrar5、rclone、fuse3）', '需要 libunrar、rclone 和 fuse3')
replace('systemctl status <服务名> 与 journalctl -u <服务名>', '/etc/init.d/<服务名> status 与 logread')
replace('在 config.toml 的 [network] interface 指定后重启服务', '在「网络与端口」指定 LAN 设备后应用')
replace('systemd-resolved、dnsmasq', 'dnsmasq、mDNS')
for cert, service in [('manuals', 'ps5-manage-host'), ('admin', 'ps5-manage')]:
    replace('删除 {certs}/' + cert + '.crt 与 ' + cert + '.key 后运行 sudo ./install.sh upgrade 重新签发',
            '备份并移走 {certs}/' + cert + '.crt 与 ' + cert + '.key 后运行 /etc/init.d/' + service + ' restart 重新签发')
path.write_text(source, encoding='utf-8')

# The guide's --ip option alone does not constrain the HTTPS listener.
path = root / 'host.py'
source = path.read_text(encoding='utf-8')
replace('httpsd = build_server("0.0.0.0", args.https_port,',
        'httpsd = build_server(ip, args.https_port,')
path.write_text(source, encoding='utf-8')
