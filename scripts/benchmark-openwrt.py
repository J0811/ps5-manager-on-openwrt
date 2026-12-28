"""Sample PS5 Manage on OpenWrt as root, without changing or starting services.

CPU percentages use one logical core as 100%. RSS sums may count shared
pages repeatedly. Total PSS is null if any process lacks kernel PSS data.
The CPU sample precedes the latency test. Latencies use nearest ranks.
"""
import argparse
import http.client
import json
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time


SERVICES = ('ps5-manage', 'ps5-manage-host', 'ps5-manage-repo')
SOCKET = '/var/run/ps5-manage/luci.sock'
ERRORS = (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError,
          TypeError, AttributeError, http.client.HTTPException)


def command(*args):
    return subprocess.check_output(args, timeout=5, stderr=subprocess.DEVNULL)


def package_version():
    try:
        data = command('opkg', 'list-installed', 'ps5-manage-full')
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.fullmatch(rb'ps5-manage-full - (\d+\.\d+\.\d+-r\d+)', data.strip())
    return match[1].decode('ascii') if match else None


def service_pids():
    result = {}
    for name in SERVICES:
        raw = command('ubus', 'call', 'service', 'list', json.dumps({'name': name}))
        instances = json.loads(raw)[name]['instances']
        live = [row['pid'] for key, row in instances.items()
                if key != 'network_check' and row.get('running') in (1, True)]
        if len(live) != 1 or type(live[0]) is not int or live[0] < 1:
            raise ValueError('Expected one live service instance')
        result[name] = live[0]
    if len(set(result.values())) != len(SERVICES):
        raise ValueError('Repeated PID')
    return result


def cpu(pid):
    # A comm name can contain spaces and parentheses. The next field is 3.
    fields = Path(f'/proc/{pid}/stat').read_bytes().rpartition(b') ')[2].split()
    return int(fields[19]), int(fields[11]) + int(fields[12])  # start, user + system ticks


def memory(pid):
    try:
        data = Path(f'/proc/{pid}/smaps_rollup').read_bytes()
    except OSError:  # OpenWrt kernels can omit CONFIG_PROC_PAGE_MONITOR.
        data = Path(f'/proc/{pid}/status').read_bytes()
    values = {k: int(v) for k, v in re.findall(rb'^(VmRSS|Rss|Pss):[ \t]+(\d+) kB$', data, re.M)}
    rss = values.get(b'Rss', values.get(b'VmRSS'))
    if rss is None:
        raise ValueError('Missing RSS')
    return rss, values.get(b'Pss')


def version_request(timeout=3):
    start = time.monotonic()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(SOCKET)
        sock.sendall(b'GET /api/version HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n')
        with http.client.HTTPResponse(sock) as response:
            response.begin()
            if response.status != 200 or not 0 < (response.length or 0) <= 8192:
                raise ValueError('Bad HTTP response')
            body = response.read()
            elapsed = time.monotonic() - start
            result = json.loads(body)
            if not result.get('version') or result.get('ready') is not True:
                raise ValueError('Backend unavailable')
    return elapsed * 1000


def wait_ready(seconds):
    """Measure from polling start to first ready response, without restarting anything."""
    start = time.monotonic()
    deadline = start + seconds
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            version_request(min(remaining, 3))
            return round((time.monotonic() - start) * 1000, 3)
        except ERRORS:
            time.sleep(min(remaining, 0.1))
    raise TimeoutError('Backend readiness deadline exceeded')


def sample(seconds, requests):
    pids = service_pids()
    hz = os.sysconf('SC_CLK_TCK')
    first = {name: cpu(pid) for name, pid in pids.items()}
    start = time.monotonic()
    time.sleep(seconds)
    last = {name: cpu(pid) for name, pid in pids.items()}
    elapsed = time.monotonic() - start
    services = {}
    for name, pid in pids.items():
        ticks = last[name][1] - first[name][1]
        if last[name][0] != first[name][0] or ticks < 0:
            raise ValueError('Process changed during sample')
        rss, pss = memory(pid)
        services[name] = dict(cpu_pct_one_core=round(100 * ticks / (hz * elapsed), 3),
                              rss_kib=rss, pss_kib=pss)
    total = {}
    for key in ('cpu_pct_one_core', 'rss_kib', 'pss_kib'):
        values = [row[key] for row in services.values()]
        total[key] = None if None in values else round(sum(values), 3)

    version_request()  # Exclude one warm-up request.
    samples = sorted(version_request() for _ in range(requests))
    if service_pids() != pids or any(cpu(pid)[0] != first[name][0] for name, pid in pids.items()):
        raise ValueError('Service restarted during measurement')
    latency = {'requests': requests}
    for rank in (50, 95):
        latency[f'p{rank}_ms'] = round(samples[math.ceil(requests * rank / 100) - 1], 3)
    return dict(package=package_version(), python='.'.join(map(str, sys.version_info[:3])),
                arch=os.uname().machine, cpu_window_s=round(elapsed, 3), ticks_per_s=hz,
                services=services, total=total, unix_version_http=latency)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=10, help='CPU sample duration (1–300, default 10)')
    parser.add_argument('--requests', type=int, default=30, help='Timed HTTP requests (1–200, default 30)')
    parser.add_argument('--wait-ready', type=int, default=0, metavar='SECONDS',
                        help='Poll until ready before sampling (0–300). Start the backend separately.')
    args = parser.parse_args()
    if not (1 <= args.seconds <= 300 and 1 <= args.requests <= 200 and 0 <= args.wait_ready <= 300):
        parser.error('Measurement parameters out of range')
    try:
        ready_ms = wait_ready(args.wait_ready) if args.wait_ready else None
        result = sample(args.seconds, args.requests)
        if ready_ms is not None:
            result['poll_to_ready_ms'] = ready_ms
    except ERRORS as exc:
        # ubus metadata and HTTP errors may contain user configuration.
        print(json.dumps({'error': type(exc).__name__, 'hint': 'Check root access, procd, procfs and the local API'}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
