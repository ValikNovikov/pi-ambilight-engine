#!/usr/bin/env python3
"""Ambilight LAN monitoring and authenticated settings. No direct device connections."""
import json
import hmac
import hashlib
import base64
import secrets
from http.cookies import SimpleCookie
import ipaddress
from collections import deque
from urllib.parse import urlsplit, parse_qs
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ambilight_settings
_SETTINGS_LOCK = threading.Lock()

HOST = os.environ.get('DASHBOARD_HOST', '127.0.0.1')
PORT = int(os.environ.get('DASHBOARD_PORT', '8080'))
SERVICE = 'tv-yeelight-sync.service'
RGB_PATH = Path('/dev/shm/ambilight-color.json')
HERE = Path(__file__).resolve().parent
_CACHE = {'at': 0.0, 'payload': None}
_LOCK = threading.Lock()
_HISTORY_LOCK = threading.Lock()
# 24 hours at 10-second intervals; RAM only, never written to disk.
_HISTORY = deque(maxlen=8640)
_INTERVAL = 10
# Actions are disabled until a per-device secret is installed outside the web directory.
RESTART_SECRET_PATH = Path(os.environ.get('DASHBOARD_SECRET_PATH', str(Path.home() / '.config/ambilight-dashboard/restart-token')))
RESTART_COMMANDS = {
    'engine': ['/usr/bin/sudo', '-n', '/usr/bin/systemctl', 'restart', 'tv-yeelight-sync.service'],
    'camera': ['/usr/bin/sudo', '-n', '/usr/bin/systemctl', 'restart', 'mediamtx.service'],
}
_RESTART_LOCK = threading.Lock()
_LAST_RESTART = 0.0
# Session is an HMAC-signed, HttpOnly, SameSite cookie; no raw admin token goes into it.
SESSION_DURATION = 30 * 24 * 3600
_LOGIN_LOCK = threading.Lock()
_LOGIN_ATTEMPTS = deque(maxlen=100)


def make_session(secret):
    expires = int(time.time()) + SESSION_DURATION
    nonce = secrets.token_urlsafe(16)
    body = f'{expires}.{nonce}'
    signature = hmac.new(secret.encode('utf-8'),
                         ('ambilight-session-v1:' + body).encode('ascii'), hashlib.sha256).hexdigest()
    return body + '.' + signature


def session_valid(headers):
    secret = restart_secret()
    if secret is None:
        return False
    try:
        cookie = SimpleCookie()
        cookie.load(headers.get('Cookie', ''))
        value = cookie['ambilight_session'].value
        expires_str, nonce, provided = value.split('.')
        expires = int(expires_str)
        if not (time.time() < expires <= time.time() + SESSION_DURATION):
            return False
        if len(nonce) > 64 or len(provided) != 64:
            return False
        body = expires_str + '.' + nonce
        signature = hmac.new(secret.encode('utf-8'),
                             ('ambilight-session-v1:' + body).encode('ascii'), hashlib.sha256).hexdigest()
        return hmac.compare_digest(provided, signature)
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def login_allowed():
    # Process-wide cap; each failed code (including unavailable secret) costs an attempt.
    with _LOGIN_LOCK:
        now = time.monotonic()
        while _LOGIN_ATTEMPTS and now - _LOGIN_ATTEMPTS[0] > 300:
            _LOGIN_ATTEMPTS.popleft()
        if len(_LOGIN_ATTEMPTS) >= 5:
            return False
        _LOGIN_ATTEMPTS.append(now)
        return True

def restart_secret():
    try:
        st = RESTART_SECRET_PATH.stat()
        if st.st_mode & 0o077 or not RESTART_SECRET_PATH.is_file():
            return None
        value = RESTART_SECRET_PATH.read_text(encoding='ascii').strip()
        return value if len(value) >= 32 else None
    except (OSError, UnicodeError):
        return None




def command(args, timeout=2.5):
    try:
        p = subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=False)
        return p.stdout if p.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def temperature():
    try:
        return round(int(Path('/sys/class/thermal/thermal_zone0/temp').read_text().strip()) / 1000, 1)
    except (OSError, ValueError):
        return None


def machine_stats():
    try:
        load = float(Path('/proc/loadavg').read_text().split()[0])
    except (OSError, ValueError, IndexError):
        load = None
    try:
        values = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, _, val = line.partition(':')
            if key in ('MemTotal', 'MemAvailable'):
                values[key] = int(val.strip().split()[0])
        mem_percent = round(100 * (1 - values['MemAvailable'] / values['MemTotal']), 1)
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        mem_percent = None
    return load, mem_percent


def take_last(items, predicate):
    return next((item for item in reversed(items) if predicate(item['message'])), None)


def parse_time(entry):
    if entry is None:
        return None
    try:
        return int(entry['__REALTIME_TIMESTAMP']) / 1_000_000
    except (KeyError, ValueError, TypeError):
        return None


def read_journal():
    output = command(['journalctl', '--unit', SERVICE, '--no-pager', '--output=json',
                      '--since=-10min', '--lines=500'], timeout=4)
    entries = []
    for line in output.splitlines():
        try:
            item = json.loads(line)
            message = str(item.get('MESSAGE', ''))
            entries.append({'message': message, 'ts': parse_time(item),
                            'pid': str(item.get('_PID', ''))})
        except (json.JSONDecodeError, ValueError):
            pass
    return entries


def extract(entry, pattern, cast=float):
    if not entry:
        return None
    match = re.search(pattern, entry['message'], re.I)
    if match:
        try:
            return cast(match.group(1))
        except (ValueError, TypeError):
            pass
    return None


def recent(entry, max_age):
    return bool(entry and entry['ts'] and (time.time() - entry['ts'] <= max_age))


def read_rgb_telemetry(expected_pid):
    """Read only fresh RGB reported by the current Engine process."""
    if not expected_pid:
        return None
    try:
        # 512 bytes is plenty; reject unexpectedly large/untrusted files.
        if RGB_PATH.stat().st_size > 512:
            return None
        data = json.loads(RGB_PATH.read_text(encoding='utf-8'))
        rgb = data.get('rgb')
        stamp = float(data['timestamp'])
        if data.get('pid') != expected_pid or not (0 <= time.time() - stamp < 5):
            return None
        if not isinstance(rgb, list) or len(rgb) != 3:
            return None
        if not all(type(v) is int and 0 <= v <= 255 for v in rgb):
            return None
        return rgb
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def engine_uptime(pid):
    """Seconds since the real Engine process started; no shell command."""
    if not pid:
        return None
    try:
        stat = Path(f'/proc/{pid}/stat').read_text()
        # comm can contain spaces; fields following right parenthesis start at index 3.
        fields = stat.rsplit(')', 1)[1].strip().split()
        start_ticks = int(fields[19])  # field 22 - field 3
        ticks = os.sysconf('SC_CLK_TCK')
        uptime = float(Path('/proc/uptime').read_text().split()[0])
        return max(0, int(uptime - start_ticks / ticks))
    except (OSError, ValueError, IndexError):
        return None


def cpu_ticks():
    try:
        fields = Path('/proc/stat').read_text().splitlines()[0].split()[1:]
        values = [int(x) for x in fields]
        idle = values[3] + values[4]
        return sum(values), idle
    except (OSError, ValueError, IndexError):
        return None


def history_sampler():
    previous = None
    while True:
        start = time.monotonic()
        try:
            d = cached_status()
            ticks = cpu_ticks()
            cpu = None
            if ticks is not None and previous is not None:
                total_delta = ticks[0] - previous[0]
                idle_delta = ticks[1] - previous[1]
                if total_delta > 0:
                    cpu = round(max(0, min(100, 100 * (1 - idle_delta / total_delta))), 1)
            if ticks is not None:
                previous = ticks
            point = {
                't': int(time.time()), 'fps': d['camera']['fps_processed'],
                'temp': d['system']['temperature_c'], 'cpu': cpu,
                'load': d['system']['load_1m'],
                'yeelight': d['yeelight']['commands_per_sec'],
                'active': d['hue']['sync'] == 'active',
                'engine': d['service']['active']
            }
            with _HISTORY_LOCK:
                _HISTORY.append(point)
        except Exception as exc:
            print('History sample failed:', type(exc).__name__, flush=True)
        time.sleep(max(1, _INTERVAL - (time.monotonic() - start)))


def get_history(minutes):
    minutes = minutes if minutes in (5, 60, 1440) else 5
    threshold = time.time() - minutes * 60
    with _HISTORY_LOCK:
        samples = [p.copy() for p in _HISTORY if p['t'] >= threshold]
    # Up to ~360 chart points, even over 24 hours.
    stride = max(1, (len(samples) + 359) // 360)
    reduced = samples[::stride]
    if samples and (not reduced or reduced[-1] is not samples[-1]):
        reduced.append(samples[-1])
    return {'points': reduced, 'interval_seconds': _INTERVAL,
            'range_minutes': minutes, 'in_memory_only': True}


def live_color():
    # Avoid fresh journal scans on every 500-ms poll.
    d = cached_status()
    pid = d['service']['pid']
    if not d['service']['active'] or d['hue']['sync'] != 'active':
        return {'available': False, 'rgb': None, 'state': d['hue']['sync']}
    rgb = read_rgb_telemetry(pid)
    return {'available': rgb is not None, 'rgb': rgb, 'state': 'active'}


def collect():
    info = command(['systemctl', 'show', SERVICE,
                    '--property=ActiveState,MainPID,SubState', '--no-pager'])
    state = dict(line.split('=', 1) for line in info.splitlines() if '=' in line)
    active = state.get('ActiveState') == 'active'
    pid = int(state.get('MainPID', '0') or 0)
    entries = read_journal()
    # Never reuse messages from older Engine processes after a restart.
    entries = [e for e in entries if active and pid > 0 and e['pid'] == str(pid)]
    # Telemetry is accepted only while fresh; historical entries are ignored.
    fps_log = take_last(entries, lambda m: 'FPS Monitor |' in m)
    health = take_last(entries, lambda m: 'Uptime Kuma [UP]' in m or 'Uptime Kuma [DOWN]' in m)
    profile_log = take_last(entries, lambda m: 'Ambilight profile:' in m)
    yeelight_log = take_last(entries, lambda m: 'Yeelight Monitor |' in m)
    # Journal can be unreadable to an unprivileged service user; represent as unknown.
    status_text = health['message'] if recent(health, 100) else ''
    mode = extract(health if recent(health, 100) else None, r'\bMode\s+(video|game|music|powersave|passthrough|-)\b', str)
    sync = ('active' if 'Sync active' in status_text or 'Dark scene' in status_text
            else 'standby' if 'Standby' in status_text else 'unknown')
    fps_recent = fps_log if (sync == 'active' and recent(fps_log, 25)) else None
    # Profile is only reported on change. Avoid displaying old profile during standby.
    profile = (extract(profile_log, r'Ambilight profile:\s*(Cinema|Gaming|Music|Manual)', str)
               if sync == 'active' and recent(profile_log, 600) else None)
    # Fall back to the Hue mode if the profile change happened before journal window.
    if sync == 'active' and not profile:
        profile = {'video': 'Cinema', 'game': 'Gaming', 'music': 'Music'}.get(mode)
    # Read from RAM telemetry; stale or wrong-PID values never appear as live.
    rgb = read_rgb_telemetry(pid) if sync == 'active' else None
    load, mem = machine_stats()
    return {
        'server_time': datetime.now(timezone.utc).isoformat(),
        'service': {'active': active, 'state': state.get('SubState', 'unknown'), 'pid': pid or None, 'uptime_seconds': engine_uptime(pid) if active else None},
        'hue': {'mode': mode, 'sync': sync, 'profile': profile},
        'camera': {
            'fps_received': 0.0 if sync == 'standby' else extract(fps_recent, r'Received:\s*([\d.]+)'),
            'fps_processed': 0.0 if sync == 'standby' else extract(fps_recent, r'Processed:\s*([\d.]+)'),
            'fps_skipped': 0.0 if sync == 'standby' else extract(fps_recent, r'Skipped:\s*([\d.]+)'),
            'frame_age_ms': extract(fps_recent, r'Frame age:\s*([\d.]+)')
        },
        'color': {'rgb': rgb, 'available': rgb is not None,
                  'source': 'engine_tmpfs' if rgb is not None else None},
        'yeelight': {'commands_per_sec': extract(yeelight_log if recent(yeelight_log, 25) and sync == 'active' else None,
                                                     r'Total:\s*([\d.]+)/s')},
        'system': {'temperature_c': temperature(), 'load_1m': load, 'memory_used_percent': mem},
        'telemetry_available': bool(recent(health, 100)),
        'read_only': False
    }


def cached_status():
    with _LOCK:
        if _CACHE['payload'] is not None and time.monotonic() - _CACHE['at'] < 4:
            return _CACHE['payload']
        payload = collect()
        _CACHE.update(payload=payload, at=time.monotonic())
        return payload


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = urlsplit(self.path)
        if route.path in ('/', '/index.html'):
            data = (HERE / 'index.html').read_bytes()
            content_type = 'text/html; charset=utf-8'
        elif route.path == '/api/status':
            data = json.dumps(cached_status(), ensure_ascii=False).encode('utf-8')
            content_type = 'application/json; charset=utf-8'
        elif route.path == '/api/color':
            data = json.dumps(live_color()).encode('utf-8')
            content_type = 'application/json; charset=utf-8'
        elif route.path == '/api/history':
            try:
                minutes = int(parse_qs(route.query).get('minutes', ['5'])[0])
            except (ValueError, TypeError):
                minutes = 5
            data = json.dumps(get_history(minutes)).encode('utf-8')
            content_type = 'application/json; charset=utf-8'
        elif route.path == '/api/maintenance/settings':
            if not session_valid(self.headers):
                self.reply_json(403, {'ok': False, 'error': 'Login required'})
                return
            try:
                with _SETTINGS_LOCK:
                    document = ambilight_settings.load()
                self.reply_json(200, {'ok': True, 'document': document,
                                     'schema': ambilight_settings.SCHEMA,
                                     'defaults': ambilight_settings.DEFAULTS})
            except (OSError, ValueError, TypeError):
                self.reply_json(409, {'ok': False, 'error': 'Settings file invalid or unavailable; inspect locally'})
            return
        elif route.path == '/api/maintenance/session':
            data = json.dumps({'authenticated': session_valid(self.headers),
                               'configured': restart_secret() is not None}).encode('utf-8')
            content_type = 'application/json; charset=utf-8'
        elif route.path == '/health':
            data = b'OK'
            content_type = 'text/plain; charset=utf-8'
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def reply_json(self, status, result, cookie=None):
        content = json.dumps(result, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        global _LAST_RESTART
        route = urlsplit(self.path)
        if route.path not in ('/api/maintenance/restart', '/api/maintenance/login',
                              '/api/maintenance/logout', '/api/maintenance/settings'):
            self.reply_json(404, {'ok': False, 'error': 'Unknown action'})
            return
        # All state-changing requests require same origin + non-simple header.
        host = self.headers.get('Host', '')
        allowed_hosts = {f'{HOST}:{PORT}', f'127.0.0.1:{PORT}'}
        if host not in allowed_hosts or self.headers.get('Origin') != 'http://' + host:
            self.reply_json(403, {'ok': False, 'error': 'Cross-origin action blocked'})
            return
        if self.headers.get('X-Ambilight-Action') != '1':
            self.reply_json(403, {'ok': False, 'error': 'Missing action header'})
            return
        if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            self.reply_json(415, {'ok': False, 'error': 'JSON required'})
            return
        length = self.headers.get('Content-Length', '')
        if not length.isdecimal() or not (1 <= int(length) <= (16384 if route.path == '/api/maintenance/settings' else 256)):
            self.reply_json(400, {'ok': False, 'error': 'Invalid content length'})
            return
        try:
            request = json.loads(self.rfile.read(int(length)))
        except (ValueError, UnicodeError):
            self.reply_json(400, {'ok': False, 'error': 'Invalid JSON'})
            return
        if not isinstance(request, dict):
            self.reply_json(400, {'ok': False, 'error': 'JSON object required'})
            return
        if route.path == '/api/maintenance/login':
            if not login_allowed():
                self.reply_json(429, {'ok': False, 'error': 'Too many attempts. Try later.'})
                return
            secret = restart_secret()
            if secret is None:
                self.reply_json(503, {'ok': False, 'error': 'Maintenance is not configured'})
                return
            supplied = request.get('token', '')
            if not isinstance(supplied, str) or not hmac.compare_digest(supplied, secret):
                self.reply_json(403, {'ok': False, 'error': 'Invalid maintenance token'})
                return
            # Session remains valid across Dashboard restarts, but only on this browser.
            cookie = (f'ambilight_session={make_session(secret)}; Path=/api/maintenance; '
                      f'Max-Age={SESSION_DURATION}; HttpOnly; SameSite=Strict')
            self.reply_json(200, {'ok': True, 'authenticated': True}, cookie=cookie)
            return
        if route.path == '/api/maintenance/logout':
            cookie = 'ambilight_session=; Path=/api/maintenance; Max-Age=0; HttpOnly; SameSite=Strict'
            self.reply_json(200, {'ok': True}, cookie=cookie)
            return
        if not session_valid(self.headers):
            self.reply_json(403, {'ok': False, 'error': 'Login required'})
            return
        if route.path == '/api/maintenance/settings':
            try:
                with _SETTINGS_LOCK:
                    document = ambilight_settings.save(request.get('action'), request.get('revision'), request.get('values'))
                self.reply_json(200, {'ok': True, 'document': document})
            except ValueError as exc:
                self.reply_json(400, {'ok': False, 'error': str(exc)})
            except (OSError, TypeError):
                self.reply_json(409, {'ok': False, 'error': 'Settings unavailable; inspect locally'})
            return
        target = request.get('service')
        if target not in RESTART_COMMANDS:
            self.reply_json(400, {'ok': False, 'error': 'Service not allowed'})
            return
        if not _RESTART_LOCK.acquire(blocking=False):
            self.reply_json(429, {'ok': False, 'error': 'Restart already in progress'})
            return
        try:
            now = time.monotonic()
            if now - _LAST_RESTART < 20:
                self.reply_json(429, {'ok': False, 'error': 'Wait before next restart'})
                return
            _LAST_RESTART = now
            try:
                result = subprocess.run(RESTART_COMMANDS[target], capture_output=True,
                                        text=True, timeout=25, check=False)
                ok = result.returncode == 0
                print(f'Maintenance restart {target}: {"OK" if ok else "FAILED"}', flush=True)
                self.reply_json(200 if ok else 503, {'ok': ok, 'service': target,
                               'message': 'Restart command completed' if ok else 'Systemd restart failed; check journal'})
            except (OSError, subprocess.TimeoutExpired):
                print(f'Maintenance restart {target}: timeout/unavailable', flush=True)
                self.reply_json(503, {'ok': False, 'error': 'Restart timed out or unavailable'})
        finally:
            _RESTART_LOCK.release()

    def log_message(self, fmt, *args):
        pass


if __name__ == '__main__':
    threading.Thread(target=history_sampler, name='dashboard-history', daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f'Ambilight dashboard v1.3.0 session at http://{HOST}:{PORT}', flush=True)
    server.serve_forever()
