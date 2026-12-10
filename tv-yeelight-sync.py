
import os
import cv2
import subprocess
import select
import json
import time
import socket
import ssl
import urllib.request
import urllib.parse
import threading
import numpy as np

# =========================
# CONFIGURATION
# =========================

SYNC_BOX_URL = os.environ.get("SYNC_BOX_URL")
SYNC_TOKEN = os.environ.get("SYNC_TOKEN")
KUMA_PUSH_URL = os.environ.get("KUMA_PUSH_URL")

CAMERA_URL = "rtsp://127.0.0.1:8554/cam"

YEELIGHT_IP = os.environ.get("YEELIGHT_IP")
YEELIGHT_PORT = 55443

# Yeelight Music Mode
MUSIC_PORT = 54321
MUSIC_RECONNECT_INTERVAL = 3.0

# Hue Sync network resilience
HUE_REQUEST_TIMEOUT = 3.0
HUE_RETRY_INITIAL = 30.0
HUE_RETRY_MAX = 60.0

# Camera crop
CROP = (slice(60, 155), slice(20, 428))

# Processing
POLL_INTERVAL = 15.0
FRAME_INTERVAL = 1.0 / 30.0
MAX_FRAME_AGE = 2.0

# Music Mode update interval
YEELIGHT_UPDATE_INTERVAL = 0.030

# Color smoothing
EMA_ALPHA = 0.80
CHANGE_THRESHOLD = 3

# Adaptive color smoothing: preserve fast scene changes, suppress camera noise.
# Set to False to restore the original per-profile fixed color EMA.
ADAPTIVE_COLOR_SMOOTHING = True
ADAPTIVE_COLOR_LOW_DELTA = 12.0   # RGB Euclidean distance: subtle changes
ADAPTIVE_COLOR_HIGH_DELTA = 85.0  # RGB Euclidean distance: scene changes
# Low-delta EMA as a fraction of each Hue profile's original EMA.
# (Video .65 -> .13, Game .90 -> .18, Music .55 -> .11)
ADAPTIVE_COLOR_SLOW_FACTOR = 0.20
# High-delta EMA is at least the original profile EMA, up to 0.98.
ADAPTIVE_COLOR_FAST_ALPHA = 0.98

# Scene cut detection based on spatial frame changes (not average RGB).
# Disable to restore the previous adaptive smoothing behavior.
SCENE_CHANGE_DETECTION = True
SCENE_CHANGE_SAMPLE_SIZE = (48, 12)  # width, height; lightweight for Pi 4
SCENE_CHANGE_PIXEL_DELTA = 42       # BGR max-channel change per pixel
SCENE_CHANGE_MIN_MEAN_DELTA = 25.0  # mean of max-channel pixel differences
SCENE_CHANGE_MIN_CHANGED_RATIO = 0.38
SCENE_CHANGE_COOLDOWN_SECONDS = 0.25
SCENE_CHANGE_MAX_FRAME_GAP = 0.25   # don't compare stale/restarted frames
SCENE_CHANGE_COLOR_ALPHA = 0.98
SCENE_CHANGE_TRANSITION_MS = 30
LOG_SCENE_CHANGES = False

# =========================
# ADAPTIVE BRIGHTNESS
# =========================

ADAPTIVE_BRIGHTNESS_ENABLED = True

# Yeelight brightness limits (%)
YEELIGHT_BRIGHTNESS_MIN = 1
YEELIGHT_BRIGHTNESS_MAX = 100

# Camera brightness input range (0-255)
SCREEN_BRIGHTNESS_INPUT_MIN = 12.0
SCREEN_BRIGHTNESS_INPUT_MAX = 150.0

# Gamma < 1 makes brightness react more noticeably
# to darker and medium-brightness scenes.
BRIGHTNESS_CURVE_GAMMA = 1.7

# Smoothing for brightness changes
BRIGHTNESS_EMA_ALPHA = 0.75
BRIGHTNESS_EMA_FALL = 0.35

# Brightness update frequency
BRIGHTNESS_UPDATE_INTERVAL = 0.030
BRIGHTNESS_CHANGE_THRESHOLD = 1
BRIGHTNESS_TRANSITION_MS = 30

# Screen darkness detection
DARK_BRIGHTNESS_THRESHOLD = 8
BRIGHTNESS_RESTORE_THRESHOLD = 12
DARK_HOLD_SECONDS = 0.6  # Legacy behavior if SMART_DARK_MODE = False

# Avoid unnecessary power cycling and Music Mode reconnects during brief dark scenes.
# Adaptive brightness still dims the strip normally; only physical power-off is delayed.
SMART_DARK_MODE = True
SMART_DARK_POWER_OFF_SECONDS = 0.3
SMART_DARK_RESTORE_SECONDS = 0.25

# Yeelight transitions
COLOR_TRANSITION_MS = 30
POWER_TRANSITION_MS = 300

# Color correction
SATURATION_BOOST = 1.10
HUE_SHIFT = 0

# Select "CINEMATIC" for vivid dominant-color blending, or "LEGACY" for
# the exact original frame-color calculation. No other processing is changed.
COLOR_ALGORITHM = "CINEMATIC"
CINEMATIC_DOMINANCE = 0.65  # 0.0 = weighted average; 1.0 = stronger dominant hue
CINEMATIC_SAMPLE_STEP = 2   # sample every 2nd pixel in each direction

# Hue Sync Box auto profiles. Set False to use the original static settings.
AUTO_HUE_PROFILES = True
# Unknown modes fall back to Cinema; inactive sync retains existing standby behavior.
HUE_COLOR_PROFILES = {
    "video": {"name": "Cinema", "algorithm": "CINEMATIC", "dominance": 0.55,
              "saturation": 1.10, "ema": 0.40, "max_brightness": 100,
              "transition_ms": 150, "fast_alpha": 0.70,
              "scene_alpha": 0.80, "scene_transition_ms": 80},
    "game":  {"name": "Gaming", "algorithm": "CINEMATIC", "dominance": 0.75,
              "saturation": 1.25, "ema": 0.95, "max_brightness": 100,
              "transition_ms": 30, "fast_alpha": 0.98,
              "scene_alpha": 0.98, "scene_transition_ms": 30},
    "music": {"name": "Music", "algorithm": "CINEMATIC", "dominance": 0.65,
              "saturation": 1.15, "ema": 0.55, "max_brightness": 100,
              "transition_ms": 120, "fast_alpha": 0.90,
              "scene_alpha": 0.90, "scene_transition_ms": 60},
}

def resolve_color_profile(mode):
    if not AUTO_HUE_PROFILES:
        return {"name": "Manual", "algorithm": COLOR_ALGORITHM,
                "dominance": CINEMATIC_DOMINANCE, "saturation": SATURATION_BOOST,
                "ema": EMA_ALPHA, "max_brightness": YEELIGHT_BRIGHTNESS_MAX,
                "transition_ms": COLOR_TRANSITION_MS}
    return HUE_COLOR_PROFILES.get(str(mode or "").lower(), HUE_COLOR_PROFILES["video"])

def scene_change_sample(frame):
    """Tiny BGR spatial sample; keep color differences invisible to grayscale."""
    small = cv2.resize(frame, SCENE_CHANGE_SAMPLE_SIZE, interpolation=cv2.INTER_AREA)
    return small


def detect_scene_change(previous_sample, current_sample, elapsed, since_last_cut):
    """Require both widespread and strong visual change, with a cooldown."""
    if not SCENE_CHANGE_DETECTION or previous_sample is None:
        return False
    if elapsed <= 0 or elapsed > SCENE_CHANGE_MAX_FRAME_GAP:
        return False
    if since_last_cut < SCENE_CHANGE_COOLDOWN_SECONDS:
        return False
    # 48x12x3 int16 prevents wraparound for uint8 subtraction.
    delta = cv2.absdiff(current_sample, previous_sample)
    per_pixel = np.max(delta, axis=2)
    changed_ratio = float(np.mean(per_pixel >= SCENE_CHANGE_PIXEL_DELTA))
    mean_delta = float(np.mean(per_pixel))
    return (changed_ratio >= SCENE_CHANGE_MIN_CHANGED_RATIO and
            mean_delta >= SCENE_CHANGE_MIN_MEAN_DELTA)


def smooth_color_adaptive(previous, current, base_alpha, scene_cut=False, profile=None):
    """Return RGB EMA with alpha based on distance from the smoothed color.

    Small fluctuations are damped; large scene changes respond faster.
    Uses the currently selected Hue profile as the baseline for both ends.
    """
    if previous is None:
        return current.copy()

    if not ADAPTIVE_COLOR_SMOOTHING:
        return base_alpha * current + (1.0 - base_alpha) * previous

    profile = profile or {}
    if scene_cut and SCENE_CHANGE_DETECTION:
        alpha = max(base_alpha, profile.get("scene_alpha", SCENE_CHANGE_COLOR_ALPHA))
        return alpha * current + (1.0 - alpha) * previous

    delta = float(np.linalg.norm(current - previous))
    slow_alpha = base_alpha * ADAPTIVE_COLOR_SLOW_FACTOR
    fast_alpha = max(base_alpha, profile.get("fast_alpha", ADAPTIVE_COLOR_FAST_ALPHA))
    if delta <= ADAPTIVE_COLOR_LOW_DELTA:
        alpha = slow_alpha
    elif delta >= ADAPTIVE_COLOR_HIGH_DELTA:
        alpha = fast_alpha
    else:
        t = ((delta - ADAPTIVE_COLOR_LOW_DELTA) /
             (ADAPTIVE_COLOR_HIGH_DELTA - ADAPTIVE_COLOR_LOW_DELTA))
        # Smoothstep avoids abrupt changes in response near the thresholds.
        t = t * t * (3.0 - 2.0 * t)
        alpha = slow_alpha + t * (fast_alpha - slow_alpha)
    return alpha * current + (1.0 - alpha) * previous


# Dashboard RGB telemetry (RAM only, no extra Hue/Yeelight connections).
DASHBOARD_RGB_TELEMETRY = True
DASHBOARD_RGB_PATH = "/dev/shm/ambilight-color.json"
DASHBOARD_RGB_INTERVAL = 0.5  # at most 2 writes/sec while processing

# Diagnostics
LOG_COLOR_CHANGES = False
LOG_BRIGHTNESS_CHANGES = False


# Optional hardware-specific color corrections
CAMERA_COLOR_CALIBRATION = False
YEELIGHT_BLUE_PROTECTION = False

# Persistent Dashboard settings. Only explicitly allowlisted constants are loaded.
# The engine and dashboard run under the same application user.
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'ambilight-dashboard'))
import ambilight_settings

try:
    _settings_document = ambilight_settings.load()
except (OSError, ValueError, TypeError) as exc:
    print('Dashboard settings invalid; using built-in defaults.', flush=True)
    _settings_document = {'revision': None, 'current': ambilight_settings.DEFAULTS}
_settings = _settings_document['current']
for _key in ambilight_settings.SCHEMA:
    if _key in globals() and _key.isupper():
        globals()[_key] = _settings[_key]
CROP = (slice(_settings['CROP_Y'], _settings['CROP_Y'] + _settings['CROP_HEIGHT']),
        slice(_settings['CROP_X'], _settings['CROP_X'] + _settings['CROP_WIDTH']))
PROCESS_FPS = _settings['PROCESS_FPS']
FRAME_INTERVAL = 1.0 / PROCESS_FPS
for _mode, _profile in HUE_COLOR_PROFILES.items():
    for _key in tuple(_profile):
        if _mode + '.' + _key in _settings:
            _profile[_key] = _settings[_mode + '.' + _key]
print('Dashboard settings revision:', _settings_document['revision'], flush=True)

# =========================
# VALIDATION
# =========================

if not SYNC_TOKEN:
    raise SystemExit(
        "ERROR: SYNC_TOKEN is not set. "
        "Check /etc/default/tv-yeelight-sync"
    )

if not (
    0 <= DARK_BRIGHTNESS_THRESHOLD
    < BRIGHTNESS_RESTORE_THRESHOLD
    <= 255
):
    raise SystemExit("ERROR: Invalid brightness thresholds.")

if not (
    1 <= YEELIGHT_BRIGHTNESS_MIN
    <= YEELIGHT_BRIGHTNESS_MAX
    <= 100
):
    raise SystemExit("ERROR: Invalid Yeelight brightness range.")

if SCREEN_BRIGHTNESS_INPUT_MIN >= SCREEN_BRIGHTNESS_INPUT_MAX:
    raise SystemExit("ERROR: Invalid screen brightness input range.")

if not 0 < BRIGHTNESS_EMA_ALPHA <= 1:
    raise SystemExit("ERROR: Invalid brightness EMA alpha.")

if SMART_DARK_POWER_OFF_SECONDS <= 0 or SMART_DARK_RESTORE_SECONDS < 0:
    raise SystemExit("ERROR: Invalid Smart Dark Mode timing.")


# =========================
# SSL
# =========================

ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE


# =========================
# LATEST FRAME CAMERA
# =========================

class LatestFrameCamera:

    def __init__(self, camera_url):
        self.camera_url = camera_url

        self.latest_frame = None
        self.latest_frame_time = None

        self.lock = threading.Lock()
        self.stop_event = threading.Event()

        self.running = False
        self.thread = None
        self.process = None

        self.width = CROP[1].stop - CROP[1].start
        self.height = CROP[0].stop - CROP[0].start
        self.frame_size = self.width * self.height * 3

        self.decoder = "h264_v4l2m2m"

        self.received_frames = 0
        self.processed_frames = 0
        self.frame_age_sum = 0.0
        self.stats_time = time.monotonic()

    def start(self):

        if self.running:
            return

        if self.thread is not None and self.thread.is_alive():
            return

        with self.lock:
            self.latest_frame = None
            self.latest_frame_time = None

        with self.lock:
            self.received_frames = 0
            self.processed_frames = 0
            self.frame_age_sum = 0.0
            self.stats_time = time.monotonic()

        self.stop_event.clear()
        self.running = True

        self.thread = threading.Thread(
            target=self._update,
            name="FFmpegCamera",
            daemon=True
        )

        self.thread.start()

        print("Camera reader started.")

    def _open_ffmpeg(self):

        crop_filter = (
            f"crop={self.width}:{self.height}:"
            f"{CROP[1].start}:{CROP[0].start}:exact=1,"
            "format=bgr24"
        )

        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel", "error",
            "-nostdin",
            "-rtsp_transport", "tcp",
            "-fflags", "nobuffer",
            "-flags", "low_delay",
            "-analyzeduration", "100000",
            "-probesize", "32768",
            "-c:v", self.decoder,
            "-i", self.camera_url,
            "-an",
            "-vf", crop_filter,
            "-c:v", "rawvideo",
            "-threads:v", "1",
            "-fps_mode", "passthrough",
            "-f", "rawvideo",
            "pipe:1"
        ]

        print("Starting FFmpeg decoder:", self.decoder)

        self.process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=None,
            bufsize=0
        )

    def _close_ffmpeg(self):

        process = self.process
        self.process = None

        if process is None:
            return

        if process.poll() is None:
            process.terminate()

            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

        if process.stdout is not None:
            process.stdout.close()

        print("FFmpeg decoder stopped.")

    def _read_frame(self, timeout):

        data = bytearray()
        deadline = time.monotonic() + timeout

        fd = self.process.stdout.fileno()

        while len(data) < self.frame_size:

            if self.stop_event.is_set():
                return None

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                raise TimeoutError("FFmpeg frame timeout")

            ready, _, _ = select.select(
                [fd], [], [], min(0.2, remaining)
            )

            if not ready:
                continue

            chunk = os.read(
                fd,
                self.frame_size - len(data)
            )

            if not chunk:
                raise ConnectionError("FFmpeg stream closed")

            data.extend(chunk)

        return np.frombuffer(
            data,
            dtype=np.uint8
        ).reshape(
            self.height,
            self.width,
            3
        )

    def _update(self):

        hardware_failures = 0

        try:
            while not self.stop_event.is_set():

                try:
                    self._open_ffmpeg()

                    first_frame = True

                    while not self.stop_event.is_set():

                        frame = self._read_frame(
                            timeout=15 if first_frame else 5
                        )

                        if frame is None:
                            break

                        with self.lock:
                            if not self.stop_event.is_set():
                                self.latest_frame = frame
                                self.latest_frame_time = time.monotonic()
                                self.received_frames += 1

                        if first_frame:
                            print(
                                "Camera connected:",
                                self.decoder,
                                frame.shape
                            )
                            first_frame = False

                except Exception as error:

                    if not self.stop_event.is_set():

                        print("FFmpeg camera error:", error)

                        if self.decoder == "h264_v4l2m2m":

                            hardware_failures += 1

                            if hardware_failures >= 2:

                                self.decoder = "h264"

                                print(
                                    "Switching to software decoder."
                                )

                finally:

                    self._close_ffmpeg()

                    with self.lock:
                        self.latest_frame = None
                        self.latest_frame_time = None

                if self.stop_event.wait(1):
                    break

        finally:
            self.running = False

    def record_processed_frame(self, frame_age):

        with self.lock:
            self.processed_frames += 1
            self.frame_age_sum += frame_age

            now = time.monotonic()
            elapsed = now - self.stats_time

            if elapsed < 10.0:
                return

            received = self.received_frames
            processed = self.processed_frames

            received_fps = received / elapsed
            processed_fps = processed / elapsed
            skipped_fps = max(0, received - processed) / elapsed

            average_age = (
                self.frame_age_sum / max(processed, 1)
            ) * 1000

            self.received_frames = 0
            self.processed_frames = 0
            self.frame_age_sum = 0.0
            self.stats_time = now

        print(
            f"FPS Monitor | "
            f"Received: {received_fps:.2f} | "
            f"Processed: {processed_fps:.2f} | "
            f"Skipped: {skipped_fps:.2f} | "
            f"Frame age: {average_age:.2f} ms"
        )

    def get_frame(self, last_frame_time=None):

        with self.lock:

            if (
                self.latest_frame is None
                or self.latest_frame_time is None
                or self.latest_frame_time == last_frame_time
            ):
                return None, None, last_frame_time

            return (
                self.latest_frame,
                time.monotonic() - self.latest_frame_time,
                self.latest_frame_time
            )

    def stop(self, wait=True):

        self.stop_event.set()
        self.running = False

        with self.lock:
            self.latest_frame = None
            self.latest_frame_time = None

        if wait and self.thread is not None:
            self.thread.join(timeout=5)

        print("Camera reader stop requested.")


# =========================
# HUE SYNC STATUS
# =========================

def get_sync_status():

    request = urllib.request.Request(
        SYNC_BOX_URL,
        headers={
            "Authorization": f"Bearer {SYNC_TOKEN}"
        }
    )

    with urllib.request.urlopen(
        request,
        context=ssl_context,
        timeout=HUE_REQUEST_TIMEOUT
    ) as response:

        data = json.loads(response.read())

    execution = data["execution"]

    active = execution["syncActive"]
    if not isinstance(active, bool):
        raise ValueError("Invalid Hue syncActive value")
    mode = execution.get("mode")
    if mode is not None and not isinstance(mode, str):
        raise ValueError("Invalid Hue mode")
    return active, mode


# =========================
# YEELIGHT CLIENT
# =========================

class YeelightClient:

    def __init__(self, ip, port):

        self.ip = ip
        self.port = port

        self.control_sock = None
        self.control_reader = None

        self.music_server = None
        self.music_sock = None

        self.command_id = 0
        self.last_music_attempt = 0.0

    # -------------------------
    # CONTROL CONNECTION
    # -------------------------

    def _connect_control(self):

        self._close_control()

        try:

            self.control_sock = socket.create_connection(
                (self.ip, self.port),
                timeout=3
            )

            self.control_sock.setsockopt(
                socket.IPPROTO_TCP,
                socket.TCP_NODELAY,
                1
            )
            self.control_sock.settimeout(3)

            self.control_reader = self.control_sock.makefile(
                "r",
                encoding="utf-8"
            )

            print("Yeelight control connection established.")

            return True

        except Exception as error:

            print("Yeelight control connection error:", error)

            self._close_control()

            return False

    def _close_control(self):

        if self.control_reader is not None:

            try:
                self.control_reader.close()
            except Exception:
                pass

        if self.control_sock is not None:

            try:
                self.control_sock.close()
            except Exception:
                pass

        self.control_reader = None
        self.control_sock = None

    def _control_command(self, method, params):

        if self.control_sock is None:

            if not self._connect_control():
                return None

        self.command_id += 1
        command_id = self.command_id

        payload = {
            "id": command_id,
            "method": method,
            "params": params
        }

        message = json.dumps(payload) + "\r\n"

        try:

            self.control_sock.sendall(
                message.encode("utf-8")
            )

            while True:

                response_line = self.control_reader.readline()

                if not response_line:
                    raise ConnectionError(
                        "Yeelight control connection closed."
                    )

                response = json.loads(response_line)

                if response.get("id") != command_id:
                    continue

                if "error" in response:

                    print(
                        f"Yeelight {method} error:",
                        response
                    )

                    return None

                return response.get("result")

        except Exception as error:

            print(
                f"Yeelight control command {method} failed:",
                error
            )

            self._close_control()

            return None

    # -------------------------
    # POWER STATE
    # -------------------------

    def get_power(self):

        result = self._control_command(
            "get_prop",
            ["power"]
        )

        if not result or not isinstance(result, list):
            return None

        if result[0] == "on":
            return True

        if result[0] == "off":
            return False

        return None

    def set_power(self, on):

        # Close Music Mode before changing power.
        self._close_music_socket()

        result = self._control_command(
            "set_power",
            [
                "on" if on else "off",
                "smooth",
                POWER_TRANSITION_MS
            ]
        )

        if not result:
            print("Yeelight power command failed.")
            return False

        if on:

            time.sleep(0.15)

            if not self.start_music_mode():

                print(
                    "Warning: Power ON, but Music Mode "
                    "will be retried."
                )

        else:

            print("Yeelight powered OFF.")

        return True

    # -------------------------
    # MUSIC MODE
    # -------------------------

    def _get_local_ip(self):

        probe = socket.socket(
            socket.AF_INET,
            socket.SOCK_DGRAM
        )

        try:
            probe.connect((self.ip, self.port))
            return probe.getsockname()[0]

        finally:
            probe.close()

    def _close_music_socket(self):

        if self.music_sock is not None:

            try:
                self.music_sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass

            try:
                self.music_sock.close()
            except Exception:
                pass

        self.music_sock = None

        if self.music_server is not None:

            try:
                self.music_server.close()
            except Exception:
                pass

        self.music_server = None

    def start_music_mode(self):

        if self.music_sock is not None:
            return True

        now = time.monotonic()

        if (
            now - self.last_music_attempt
            < MUSIC_RECONNECT_INTERVAL
        ):
            return False

        self.last_music_attempt = now

        self._close_music_socket()

        if self.control_sock is None:

            if not self._connect_control():
                return False

        server = None

        try:

            local_ip = self._get_local_ip()

            server = socket.socket(
                socket.AF_INET,
                socket.SOCK_STREAM
            )

            server.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_REUSEADDR,
                1
            )

            server.bind(("0.0.0.0", MUSIC_PORT))
            server.listen(1)
            server.settimeout(5)

            self.music_server = server

            print(
                f"Starting Yeelight Music Mode "
                f"on {local_ip}:{MUSIC_PORT}..."
            )

            result = self._control_command(
                "set_music",
                [1, local_ip, MUSIC_PORT]
            )

            if not result:
                raise ConnectionError(
                    "Yeelight did not accept Music Mode."
                )

            music_sock, address = server.accept()
            music_sock.setsockopt(
                socket.IPPROTO_TCP,
                socket.TCP_NODELAY,
                1
            )
            music_sock.settimeout(1.0)

            self.music_sock = music_sock

            print(
                "Yeelight Music Mode connected:",
                address
            )

            return True

        except Exception as error:

            print("Music Mode connection failed:", error)

            self._close_music_socket()

            return False

        finally:

            if server is not None:

                try:
                    server.close()
                except Exception:
                    pass

                self.music_server = None

    # -------------------------
    # MUSIC COMMANDS
    # -------------------------

    def _record_music_command(self, method, duration):

        now = time.monotonic()

        if not hasattr(self, "_command_stats"):
            self._command_stats = {
                "start": now,
                "rgb": 0,
                "brightness": 0,
                "other": 0,
                "duration": 0.0,
                "max_duration": 0.0
            }

        stats = self._command_stats

        if method == "set_rgb":
            stats["rgb"] += 1
        elif method == "set_bright":
            stats["brightness"] += 1
        else:
            stats["other"] += 1

        stats["duration"] += duration
        stats["max_duration"] = max(
            stats["max_duration"], duration
        )

        elapsed = now - stats["start"]

        if elapsed < 10.0:
            return

        total = (
            stats["rgb"]
            + stats["brightness"]
            + stats["other"]
        )

        avg_send = (
            stats["duration"] / max(total, 1)
        ) * 1000

        max_send = stats["max_duration"] * 1000

        print(
            f"Yeelight Monitor | "
            f"RGB: {stats['rgb'] / elapsed:.2f}/s | "
            f"Brightness: {stats['brightness'] / elapsed:.2f}/s | "
            f"Total: {total / elapsed:.2f}/s | "
            f"Avg send: {avg_send:.3f} ms | "
            f"Max send: {max_send:.3f} ms"
        )

        self._command_stats = {
            "start": now,
            "rgb": 0,
            "brightness": 0,
            "other": 0,
            "duration": 0.0,
            "max_duration": 0.0
        }

    def _send_music_command(self, method, params):

        if self.music_sock is None:

            if not self.start_music_mode():
                return False

        self.command_id += 1

        payload = {
            "id": self.command_id,
            "method": method,
            "params": params
        }

        message = json.dumps(payload) + "\r\n"

        try:

            send_started = time.monotonic()

            self.music_sock.sendall(
                message.encode("utf-8")
            )

            self._record_music_command(
                method,
                time.monotonic() - send_started
            )

            # Music Mode does not return command responses.
            return True

        except Exception as error:

            print(
                f"Yeelight Music Mode {method} error:",
                error
            )

            self._close_music_socket()

            return False

    def set_color(self, rgb, transition_ms=None):

        r, g, b = [
            int(max(0, min(255, value)))
            for value in rgb
        ]

        # YEELIGHT BLUE PROTECTION
        if YEELIGHT_BLUE_PROTECTION:
            import colorsys

            h, s, v = colorsys.rgb_to_hsv(
                r / 255.0,
                g / 255.0,
                b / 255.0
            )

            hue = h * 360.0

            if 192.0 <= hue <= 235.0 and s >= 0.15:
                r = 0
                g = 0
                b = int(round(v * 255))

        packed_rgb = (r << 16) | (g << 8) | b

        return self._send_music_command(
            "set_rgb",
            [
                packed_rgb,
                "smooth",
                COLOR_TRANSITION_MS if transition_ms is None else int(transition_ms)
            ]
        )

    def set_brightness(self, brightness):

        value = int(
            max(1, min(100, round(brightness)))
        )

        return self._send_music_command(
            "set_bright",
            [
                value,
                "smooth",
                BRIGHTNESS_TRANSITION_MS
            ]
        )

    def stop_music_mode(self):
        self._close_music_socket()

        if hasattr(self, "_command_stats"):
            del self._command_stats

    def close(self):

        self.stop_music_mode()
        self._close_control()


# =========================
# UPTIME KUMA
# =========================

def send_kuma_heartbeat(status, message):

    if not KUMA_PUSH_URL:
        return False

    url = urllib.parse.urlsplit(KUMA_PUSH_URL)
    params = dict(urllib.parse.parse_qsl(url.query))

    params.update({
        "status": status,
        "msg": message,
        "ping": ""
    })

    heartbeat_url = urllib.parse.urlunsplit((
        url.scheme,
        url.netloc,
        url.path,
        urllib.parse.urlencode(params),
        url.fragment
    ))

    try:
        with urllib.request.urlopen(
            heartbeat_url,
            timeout=5
        ) as response:
            response.read()

        print(f"Uptime Kuma [{status.upper()}] {message}")
        return True

    except Exception as error:
        print("Uptime Kuma heartbeat error:", type(error).__name__)
        return False


# =========================
# FRAME COLOR PROCESSING
# =========================

# IMX219 NoIR reference calibration profile
_CALIBRATION_TARGET = np.array(
    [0, 0, 32, 64, 96, 128, 176, 224, 255, 255],
    dtype=np.float32
)

_CALIBRATION_R = np.array(
    [0, 21.04, 27.02, 49.66, 85.73,
     129.29, 187.57, 224.56, 240.91, 255],
    dtype=np.float32
)

_CALIBRATION_G = np.array(
    [0, 7.79, 15.28, 42.08, 78.57,
     120.64, 184.31, 222.98, 240.16, 255],
    dtype=np.float32
)

_CALIBRATION_B = np.array(
    [0, 8.29, 15.30, 42.27, 79.74,
     123.21, 185.28, 224.06, 240.81, 255],
    dtype=np.float32
)

CAMERA_COLOR_LUT = np.stack([
    np.interp(
        np.arange(256),
        channel,
        _CALIBRATION_TARGET
    )
    for channel in (
        _CALIBRATION_B,
        _CALIBRATION_G,
        _CALIBRATION_R
    )
], axis=1)

CAMERA_COLOR_LUT = np.clip(
    np.rint(CAMERA_COLOR_LUT), 0, 255
).astype(np.uint8).reshape(256, 1, 3)



def get_frame_color(frame, profile=None):
    """Return display RGB (float64) and the ORIGINAL average HSV V brightness."""
    if frame.size == 0:
        raise ValueError("Camera crop is empty.")

    algorithm = profile["algorithm"] if profile else COLOR_ALGORITHM
    saturation_boost = profile["saturation"] if profile else SATURATION_BOOST
    dominance = profile["dominance"] if profile else CINEMATIC_DOMINANCE

    # Keep legacy brightness, darkness detection, and adaptive power behavior.
    hsv_full = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    brightness = float(cv2.mean(hsv_full)[2])

    if CAMERA_COLOR_CALIBRATION:
        calibrated_frame = cv2.LUT(
            frame, CAMERA_COLOR_LUT
        )
        hsv_full = cv2.cvtColor(
            calibrated_frame, cv2.COLOR_BGR2HSV
        )


    if algorithm == "LEGACY":
        hsv = hsv_full
    elif algorithm == "CINEMATIC":
        step = max(1, int(CINEMATIC_SAMPLE_STEP))
        hsv = hsv_full[::step, ::step].copy()
    else:
        raise ValueError(f"Unknown COLOR_ALGORITHM: {algorithm}")

    if saturation_boost != 1.0:
        hsv[:, :, 1] = np.clip(
            hsv[:, :, 1].astype(np.float32) * saturation_boost,
            0, 255
        ).astype(np.uint8)

    if HUE_SHIFT:
        hsv[:, :, 0] = (
            (hsv[:, :, 0].astype(np.float32) + HUE_SHIFT) % 180
        ).astype(np.uint8)

    corrected_rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)

    if algorithm == "LEGACY":
        # Exactly the original average RGB behavior.
        return np.array(cv2.mean(corrected_rgb)[:3], dtype=np.float64), brightness

    # Only the color calculation changes in CINEMATIC mode.
    hue = hsv[:, :, 0].astype(np.float32)
    sat = hsv[:, :, 1].astype(np.float32) / 255.0
    val = hsv[:, :, 2].astype(np.float32)

    # Dim / gray pixels contribute less to chromatic color, but we preserve
    # original full-frame brightness above (including dark bars and subtitles).
    chroma = np.clip((sat - 0.12) / 0.70, 0.0, 1.0)
    visible = np.clip(val / 65.0, 0.0, 1.0)
    weights = (0.12 + 0.88 * chroma) * (0.12 + 0.88 * visible)

    # Mild preference for the lower part of the actual camera crop.
    # Avoid aggressive spatial bias: this is one-color bottom illumination.
    vertical = np.linspace(0.95, 1.15, hue.shape[0], dtype=np.float32)
    weights *= vertical[:, None]

    weighted_rgb = (
        np.sum(corrected_rgb.astype(np.float32) * weights[:, :, None], axis=(0, 1))
        / max(float(np.sum(weights)), 1e-6)
    )

    # Group hue into 18 sectors (10 OpenCV hue units / 20 degrees each).
    # Only sufficiently colorful pixels participate in selecting a hue.
    colorful = (sat > 0.22) & (val > 24.0)
    color_weights = weights * chroma * colorful
    total_chroma = float(color_weights.sum())

    # No stable dominant hue in black/white imagery: use the weighted average.
    if total_chroma < max(1.0, hue.size * 0.015):
        return weighted_rgb.astype(np.float64), brightness

    bins = np.minimum((hue / 10).astype(np.int32), 17)
    histogram = np.bincount(
        bins.ravel(), weights=color_weights.ravel(), minlength=18
    ).astype(np.float64)
    # Circular smoothing to avoid boundary artifacts between hue sectors.
    histogram = (np.roll(histogram, -1) + 2 * histogram + np.roll(histogram, 1)) / 4.0
    peak = int(np.argmax(histogram))
    peak_hue = (peak + 0.5) * 10.0
    circular_distance = np.abs((hue - peak_hue + 90.0) % 180.0 - 90.0)
    cluster_mask = (circular_distance <= 17.5) & colorful
    cluster_weights = color_weights * cluster_mask
    cluster_total = float(cluster_weights.sum())
    if cluster_total < 1e-6:
        return weighted_rgb.astype(np.float64), brightness

    # Circular mean handles red hue near the HSV wrap-around (0 / 179).
    angles = hue * (2.0 * np.pi / 180.0)
    sin_mean = float(np.sum(np.sin(angles) * cluster_weights))
    cos_mean = float(np.sum(np.cos(angles) * cluster_weights))
    dominant_hue = (np.arctan2(sin_mean, cos_mean) * 180.0 / (2.0 * np.pi)) % 180.0
    dominant_sat = float(np.sum(sat * cluster_weights) / cluster_total)
    dominant_val = float(np.sum(val * cluster_weights) / cluster_total)

    dominant_hsv = np.uint8([[[
        int(round(dominant_hue)) % 180,
        int(np.clip(round(dominant_sat * 255), 0, 255)),
        int(np.clip(round(dominant_val), 0, 255)),
    ]]])
    dominant_rgb = cv2.cvtColor(dominant_hsv, cv2.COLOR_HSV2RGB)[0, 0].astype(np.float32)

    # Dominance is based on actual cluster coverage, not only peak bin height.
    coverage = np.clip(cluster_total / total_chroma, 0.0, 1.0)
    strength = float(np.clip(dominance, 0.0, 1.0))
    blend = strength * (0.30 + 0.70 * coverage)
    result = (1.0 - blend) * weighted_rgb + blend * dominant_rgb
    return np.clip(result, 0.0, 255.0).astype(np.float64), brightness


# =========================
# ADAPTIVE BRIGHTNESS
# =========================

def screen_to_yeelight_brightness(screen_brightness):

    normalized = (
        screen_brightness - SCREEN_BRIGHTNESS_INPUT_MIN
    ) / (
        SCREEN_BRIGHTNESS_INPUT_MAX
        - SCREEN_BRIGHTNESS_INPUT_MIN
    )

    normalized = float(
        np.clip(normalized, 0.0, 1.0)
    )

    contrast = 2.5

    low = normalized ** contrast
    high = (1.0 - normalized) ** contrast

    curved = low / (low + high)

    output_range = (
        YEELIGHT_BRIGHTNESS_MAX
        - YEELIGHT_BRIGHTNESS_MIN
    )

    return (
        YEELIGHT_BRIGHTNESS_MIN
        + curved * output_range
    )


# =========================
# DASHBOARD RGB TELEMETRY (NON-CRITICAL)
# =========================

class DashboardRGBTelemetry:
    """Publish latest successfully sent color to tmpfs; never affect Ambilight."""

    def __init__(self):
        self.last_write = -1e9
        self.last_payload = None
        self.failed_notice = False

    def publish(self, rgb, *, force=False):
        if not DASHBOARD_RGB_TELEMETRY:
            return
        now = time.monotonic()
        new_rgb = tuple(int(c) for c in rgb) if rgb is not None else None
        # Idle state is recorded only on transition; active color receives a
        # periodic heartbeat so a static scene doesn't look stale.
        if not force:
            if new_rgb is None and self.last_payload is None:
                return
            if now - self.last_write < DASHBOARD_RGB_INTERVAL:
                return
        payload = {
            "pid": os.getpid(),
            "timestamp": time.time(),
            "rgb": list(new_rgb) if new_rgb is not None else None,
        }
        path = DASHBOARD_RGB_PATH
        tmp = f"{path}.{os.getpid()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, separators=(",", ":"))
            os.replace(tmp, path)
            self.last_write = now
            self.last_payload = new_rgb
            self.failed_notice = False
        except OSError as error:
            # Telemetry is strictly best-effort: never stop color processing.
            if not self.failed_notice:
                print("Dashboard RGB telemetry unavailable:", error)
                self.failed_notice = True
            try:
                os.unlink(tmp)
            except OSError:
                pass


# =========================
# MAIN
# =========================

def main():

    camera = LatestFrameCamera(CAMERA_URL)

    yeelight = YeelightClient(
        YEELIGHT_IP,
        YEELIGHT_PORT
    )

    smoothed = None
    last_sent = None
    dashboard_rgb = DashboardRGBTelemetry()
    dashboard_rgb.publish(None, force=True)

    smoothed_brightness = None
    last_sent_brightness = None
    last_brightness_update = 0.0

    was_active = False
    active = False
    mode = None
    profile = resolve_color_profile(None)
    last_profile_mode = None

    last_frame_process = 0.0
    last_frame_time = None
    last_scene_sample = None
    last_scene_sample_time = None
    last_scene_cut_time = -1e9
    last_yeelight_update = 0.0

    dark_since = None
    bright_since = None
    light_is_on = None

    last_stale_warning = 0.0

    # Background network workers
    stop_event = threading.Event()
    status_lock = threading.Lock()
    sync_state = (False, None)

    hue_connection = "pending"
    health_last_frame = 0.0
    health_frames = 0
    health_loop = time.monotonic()
    health_yeelight_failed = None

    def hue_worker():
        nonlocal sync_state, hue_connection

        failures = 0
        while not stop_event.is_set():
            try:
                current_active, current_mode = get_sync_status()
            except Exception as error:
                failures += 1
                delay = min(HUE_RETRY_MAX, HUE_RETRY_INITIAL * (2 if failures > 1 else 1))
                with status_lock:
                    hue_connection = "disconnected"
                    retained_active, retained_mode = sync_state
                # Never overwrite the last confirmed state on network errors.
                if failures == 1:
                    print(f"Hue disconnected: {type(error).__name__}: {error} | "
                          f"Keeping sync={retained_active}, mode={retained_mode} | "
                          f"Retry in {delay:.0f}s")
                elif failures == 2 or failures % 10 == 0:
                    print(f"Hue still disconnected ({failures} failures) | "
                          f"Retry in {delay:.0f}s")
            else:
                with status_lock:
                    sync_state = (current_active, current_mode)
                    hue_connection = "connected"
                if failures:
                    print(f"Hue connection restored after {failures} failures | "
                          f"Sync={current_active}, mode={current_mode}")
                failures = 0
                delay = POLL_INTERVAL

            stop_event.wait(delay)

    def kuma_worker():

        last_push = 0.0
        last_status = None
        previous_frames = 0
        previous_sample = time.monotonic()
        active_since = None
        camera_bad_since = None
        yeelight_bad_since = None

        while not stop_event.is_set():

            now = time.monotonic()
            issues = []

            with status_lock:
                sync_active, sync_mode = sync_state
                hue_status = hue_connection

            elapsed = max(now - previous_sample, 0.001)
            frame_count = health_frames
            fps = (frame_count - previous_frames) / elapsed
            previous_frames = frame_count
            previous_sample = now

            try:
                with open("/sys/class/thermal/thermal_zone0/temp") as f:
                    temp = f"{int(f.read().strip()) / 1000:.1f}C"
            except Exception:
                temp = "unknown"

            if now - health_loop >= 60:
                issues.append("Main loop stalled")

            if sync_active:

                if active_since is None:
                    active_since = now

                if now - health_last_frame > MAX_FRAME_AGE:
                    if camera_bad_since is None:
                        camera_bad_since = now
                else:
                    camera_bad_since = None

                if (
                    camera_bad_since is not None
                    and now - camera_bad_since >= 60
                ):
                    issues.append("Camera unavailable")

                music_socket = yeelight.music_sock
                socket_bad = music_socket is None

                if music_socket is not None:
                    try:
                        poller = select.poll()
                        mask = (
                            select.POLLERR
                            | select.POLLHUP
                            | select.POLLNVAL
                            | getattr(select, "POLLRDHUP", 0)
                        )
                        poller.register(music_socket, mask)
                        socket_bad = any(
                            event & mask
                            for _, event in poller.poll(0)
                        )
                    except (OSError, ValueError):
                        socket_bad = True

                yeelight_bad = (
                    health_yeelight_failed is not None
                    or (light_is_on is True and socket_bad)
                )

                if yeelight_bad:
                    if yeelight_bad_since is None:
                        yeelight_bad_since = now
                else:
                    yeelight_bad_since = None

                if (
                    yeelight_bad_since is not None
                    and now - yeelight_bad_since >= 60
                ):
                    issues.append("Yeelight unavailable")

                state = (
                    "Dark scene / light off"
                    if light_is_on is False
                    else "Sync active"
                )

            else:
                active_since = None
                camera_bad_since = None
                yeelight_bad_since = None
                state = "Standby"

            status = "down" if issues else "up"

            message = (
                f"{state} | "
                f"CPU {temp} | "
                f"Mode {sync_mode or '-'} | "
                f"FPS {fps:.1f} | "
                f"Hue {hue_status}"
            )

            if issues:
                message += " | " + ", ".join(issues)

            if (
                now - last_push >= 30
                or status != last_status
            ):
                if send_kuma_heartbeat(status, message):
                    last_push = now
                    last_status = status

            stop_event.wait(5)

    hue_thread = threading.Thread(
        target=hue_worker,
        name="HueStatus",
        daemon=True
    )

    kuma_thread = threading.Thread(
        target=kuma_worker,
        name="UptimeKuma",
        daemon=True
    )

    print("TV → Yeelight sync started.")
    print("Camera:", CAMERA_URL)
    print("Yeelight:", YEELIGHT_IP)
    print("Yeelight mode: Music Mode")
    print("Yeelight update interval:", YEELIGHT_UPDATE_INTERVAL)
    print("Frame processing interval:", FRAME_INTERVAL)
    print("Maximum frame age:", MAX_FRAME_AGE)
    print("Color EMA alpha:", EMA_ALPHA)
    print("Adaptive brightness:", ADAPTIVE_BRIGHTNESS_ENABLED)
    print(
        "Yeelight brightness range:",
        f"{YEELIGHT_BRIGHTNESS_MIN}-{YEELIGHT_BRIGHTNESS_MAX}%"
    )
    print("Brightness EMA alpha:", BRIGHTNESS_EMA_ALPHA)
    print("Smart Dark Mode:", SMART_DARK_MODE)
    print("Dark power-off delay:", SMART_DARK_POWER_OFF_SECONDS if SMART_DARK_MODE else DARK_HOLD_SECONDS)
    print("Dark restore hold:", SMART_DARK_RESTORE_SECONDS if SMART_DARK_MODE else 0.0)
    print("Color transition:", COLOR_TRANSITION_MS)
    print("Press Ctrl+C to stop.")

    hue_thread.start()
    print(f"Hue status worker started: poll {POLL_INTERVAL:.0f}s, "
          f"timeout {HUE_REQUEST_TIMEOUT:.0f}s, "
          f"retry {HUE_RETRY_INITIAL:.0f}-{HUE_RETRY_MAX:.0f}s.")

    if KUMA_PUSH_URL:
        kuma_thread.start()
        print("Uptime Kuma worker started.")

    try:

        while True:

            now = time.monotonic()

            health_loop = time.monotonic()

            # Read latest Hue status without network blocking
            with status_lock:
                active, mode = sync_state

            # Refresh only the last successfully sent RGB; don't estimate it
            # from the current camera frame and don't advertise stale frames.
            rgb_for_dashboard = (
                last_sent if active and was_active and light_is_on
                and health_last_frame and now - health_last_frame < 3.0
                else None
            )
            dashboard_rgb.publish(rgb_for_dashboard)

            # -------------------------
            # INACTIVE STATE
            # -------------------------

            if not active:

                if was_active:

                    print(
                        "Hue Sync inactive — "
                        "Yeelight control paused."
                    )

                    yeelight.stop_music_mode()
                    camera.stop(wait=False)
                    print("Camera sleeping — Hue Sync inactive.")

                    smoothed = None
                    last_sent = None
                    last_scene_sample = None
                    last_scene_sample_time = None

                    smoothed_brightness = None
                    last_sent_brightness = None
                    last_brightness_update = 0.0

                    dark_since = None
                    bright_since = None
                    light_is_on = None

                was_active = False

                time.sleep(0.05)
                continue

            # -------------------------
            # ACTIVE STATE
            # -------------------------

            # Switch profiles on Hue mode changes, without restarting camera or
            # making additional API requests. Unknown mode uses video profile.
            selected_mode = str(mode or "").lower()
            if selected_mode != last_profile_mode:
                new_profile = resolve_color_profile(selected_mode)
                if new_profile != profile or last_profile_mode is None:
                    profile = new_profile
                    smoothed = None
                    last_sent = None
                    last_scene_sample = None
                    last_scene_sample_time = None
                    smoothed_brightness = None
                    last_sent_brightness = None
                    last_brightness_update = 0.0
                    print(f"Hue mode: {selected_mode or '-'} -> "
                          f"Ambilight profile: {profile['name']}")
                last_profile_mode = selected_mode

            if not camera.running:
                camera.start()

            if not was_active:

                print(
                    f"Hue Sync active — mode: {mode}"
                )

                was_active = True

                smoothed = None
                last_sent = None
                last_scene_sample = None
                last_scene_sample_time = None

                smoothed_brightness = None
                last_sent_brightness = None
                last_brightness_update = 0.0

                dark_since = None
                bright_since = None

                light_is_on = yeelight.get_power()

                if light_is_on is None:

                    light_is_on = True

                    print(
                        "Could not read Yeelight power state; "
                        "assuming ON."
                    )

                if light_is_on:

                    yeelight.start_music_mode()

                else:

                    print(
                        "Yeelight is OFF; waiting for "
                        "a bright screen to turn it ON."
                    )

            # -------------------------
            # FRAME PROCESSING
            # -------------------------

            now = time.monotonic()

            # Process each new unique camera frame immediately.

            # Default 30 FPS retains the original unthrottled latest-frame path.
            if PROCESS_FPS < 30 and now - last_frame_process < FRAME_INTERVAL:
                time.sleep(0.005)
                continue

            frame, frame_age, frame_time = camera.get_frame(
                last_frame_time
            )

            if frame is None:

                time.sleep(0.005)
                continue

            last_frame_time = frame_time
            last_frame_process = now

            # -------------------------
            # STALE FRAME DETECTION
            # -------------------------

            if frame_age > MAX_FRAME_AGE:

                if now - last_stale_warning >= 5.0:

                    print(
                        f"Camera frame is stale "
                        f"({frame_age:.1f}s). "
                        "Waiting for a fresh frame."
                    )

                    last_stale_warning = now

                time.sleep(0.1)
                continue

            # -------------------------
            # COLOR PROCESSING
            # -------------------------

            try:

                current, brightness = get_frame_color(frame, profile)
                scene_cut = False
                if SCENE_CHANGE_DETECTION:
                    scene_sample = scene_change_sample(frame)
                    scene_cut = detect_scene_change(
                        last_scene_sample,
                        scene_sample,
                        (frame_time - last_scene_sample_time)
                        if last_scene_sample_time is not None else 0.0,
                        (frame_time - last_scene_cut_time),
                    )
                    last_scene_sample = scene_sample
                    last_scene_sample_time = frame_time
                    if scene_cut:
                        last_scene_cut_time = frame_time
                        if LOG_SCENE_CHANGES:
                            print(f"Scene change detected | Hue mode: {mode}")
                camera.record_processed_frame(frame_age)
                health_last_frame = time.monotonic()
                health_frames += 1

            except Exception as error:

                print("Frame processing error:", error)

                time.sleep(0.1)
                continue

            # -------------------------
            # SCREEN DARKNESS
            # -------------------------

            if light_is_on:
                bright_since = None

                if brightness < DARK_BRIGHTNESS_THRESHOLD:
                    if dark_since is None:
                        dark_since = time.monotonic()

                    power_off_delay = (
                        SMART_DARK_POWER_OFF_SECONDS
                        if SMART_DARK_MODE else DARK_HOLD_SECONDS
                    )

                    if time.monotonic() - dark_since >= power_off_delay:
                        power_ok = yeelight.set_power(False)
                        if power_ok:
                            health_yeelight_failed = None
                        elif health_yeelight_failed is None:
                            health_yeelight_failed = time.monotonic()

                        if power_ok:
                            light_is_on = False
                            last_sent = None
                            smoothed = None
                            smoothed_brightness = None
                            last_sent_brightness = None
                            bright_since = None
                            print(
                                f"Screen dark ({brightness:.1f}) — "
                                "Yeelight turned off."
                            )

                        # A failed power command can retry after another full
                        # dark interval, avoiding a tight network retry loop.
                        dark_since = None
                        continue
                else:
                    dark_since = None

            else:
                dark_since = None

                if brightness >= BRIGHTNESS_RESTORE_THRESHOLD:
                    if bright_since is None:
                        bright_since = time.monotonic()

                    restore_hold = (
                        SMART_DARK_RESTORE_SECONDS if SMART_DARK_MODE else 0.0
                    )
                    if time.monotonic() - bright_since < restore_hold:
                        continue

                    power_ok = yeelight.set_power(True)
                    if power_ok:
                        health_yeelight_failed = None
                    elif health_yeelight_failed is None:
                        health_yeelight_failed = time.monotonic()

                    if power_ok:
                        light_is_on = True
                        bright_since = None
                        dark_since = None
                        last_sent = None
                        smoothed = None
                        smoothed_brightness = None
                        last_sent_brightness = None
                        last_yeelight_update = 0.0
                        last_brightness_update = 0.0
                        print(
                            f"Screen active ({brightness:.1f}) — "
                            "Yeelight turned on."
                        )
                    else:
                        # Do not retry a failing control command at 30 FPS.
                        bright_since = None
                        time.sleep(0.05)
                        continue
                else:
                    bright_since = None
                    continue

            # -------------------------
            # ADAPTIVE BRIGHTNESS
            # -------------------------

            if ADAPTIVE_BRIGHTNESS_ENABLED and light_is_on:

                target_brightness = min(
                    screen_to_yeelight_brightness(brightness),
                    profile["max_brightness"]
                )

                if smoothed_brightness is None:

                    smoothed_brightness = target_brightness

                else:

                    brightness_alpha = (
                        BRIGHTNESS_EMA_ALPHA
                        if target_brightness > smoothed_brightness
                        else BRIGHTNESS_EMA_FALL
                    )

                    smoothed_brightness = (
                        brightness_alpha * target_brightness
                        + (1.0 - brightness_alpha)
                        * smoothed_brightness
                    )

                now = time.monotonic()

                brightness_changed = (
                    last_sent_brightness is None
                    or abs(
                        smoothed_brightness - last_sent_brightness
                    ) >= BRIGHTNESS_CHANGE_THRESHOLD
                )

                brightness_update_allowed = (
                    now - last_brightness_update
                    >= BRIGHTNESS_UPDATE_INTERVAL
                )

                if (
                    brightness_changed
                    and brightness_update_allowed
                ):

                    success = yeelight.set_brightness(
                        smoothed_brightness
                    )
                    if success:
                        health_yeelight_failed = None
                    elif health_yeelight_failed is None:
                        health_yeelight_failed = time.monotonic()

                    last_brightness_update = time.monotonic()

                    if success:

                        last_sent_brightness = smoothed_brightness

                        if LOG_BRIGHTNESS_CHANGES:

                            print(
                                "Yeelight brightness:",
                                f"{round(smoothed_brightness)}%"
                            )

            # -------------------------
            # EMA COLOR SMOOTHING
            # -------------------------

            smoothed = smooth_color_adaptive(
                smoothed, current, profile["ema"], scene_cut=scene_cut, profile=profile
            )

            color = tuple(
                int(round(value))
                for value in smoothed
            )

            # -------------------------
            # YEELIGHT COLOR UPDATE
            # -------------------------

            color_changed = (
                last_sent is None
                or np.linalg.norm(
                    smoothed - np.array(last_sent)
                ) >= CHANGE_THRESHOLD
            )

            now = time.monotonic()

            update_allowed = (
                now - last_yeelight_update
                >= YEELIGHT_UPDATE_INTERVAL
            )

            if color_changed and update_allowed:

                transition_ms = (
                    min(profile["transition_ms"], profile.get("scene_transition_ms", SCENE_CHANGE_TRANSITION_MS))
                    if scene_cut and ADAPTIVE_COLOR_SMOOTHING and SCENE_CHANGE_DETECTION
                    else profile["transition_ms"]
                )
                success = yeelight.set_color(color, transition_ms=transition_ms)
                if success:
                    health_yeelight_failed = None
                elif health_yeelight_failed is None:
                    health_yeelight_failed = time.monotonic()

                last_yeelight_update = time.monotonic()

                if success:

                    last_sent = color

                    if LOG_COLOR_CHANGES:

                        print(
                            f"Yeelight RGB: {color}"
                        )

    except KeyboardInterrupt:

        print("\nStopped.")

    finally:

        dashboard_rgb.publish(None, force=True)
        stop_event.set()

        hue_thread.join(timeout=4)

        if kuma_thread.is_alive():
            kuma_thread.join(timeout=4)

        camera.stop()
        yeelight.close()

        print("All connections closed.")


# =========================
# ENTRY POINT
# =========================

if __name__ == "__main__":
    main()
