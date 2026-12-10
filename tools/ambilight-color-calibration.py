import cv2
import numpy as np
import time
import json
import threading
import argparse
import tempfile
import sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

parser = argparse.ArgumentParser(
    description="Ambilight Smart Color Calibration"
)
parser.add_argument("--bind", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8095)
args = parser.parse_args()

PORT = args.port
RTSP = "rtsp://127.0.0.1:8554/cam"

# Use the configured engine crop.
dashboard_paths = [
    Path.home() / "ambilight-dashboard",
    Path(__file__).resolve().parents[1] / "ambilight-dashboard"
]

for dashboard_path in dashboard_paths:
    if (dashboard_path / "ambilight_settings.py").is_file():
        sys.path.insert(0, str(dashboard_path))
        break

import ambilight_settings

settings = ambilight_settings.load()["current"]

x = settings["CROP_X"]
y = settings["CROP_Y"]
width = settings["CROP_WIDTH"]
height = settings["CROP_HEIGHT"]

CROP = (
    slice(y, y + height),
    slice(x, x + width)
)
SETTLE_MS = 3000
SAMPLE_SECONDS = 2.0

COLORS = [
    "#000000", "#202020", "#404040", "#606060",
    "#808080", "#B0B0B0", "#E0E0E0", "#FFFFFF",

    "#FF0000", "#800000", "#00FF00", "#008000",
    "#0000FF", "#000080", "#FFFF00", "#808000",
    "#00FFFF", "#008080", "#FF00FF", "#800080",

    "#000040", "#0000C0", "#0020FF", "#0040FF",
    "#0060FF", "#0080FF", "#00A0FF", "#00BFFF",
    "#2000FF", "#4000FF", "#6000FF", "#8000FF",

    "#FF4000", "#FF8000", "#FFBF00", "#80FF00",
    "#40FF00", "#00FF80", "#00FFBF", "#4080FF",
    "#BF00FF", "#FF0080", "#C29682", "#627A9D",
    "#576C43", "#8580B1", "#E0B090", "#80C0E0"
]

results = {}
stop_event = threading.Event()
condition = threading.Condition()

latest_rgb = None
frame_id = 0


# ========================================
# CONTINUOUS CAMERA CAPTURE
# ========================================

def camera_worker():
    global latest_rgb, frame_id

    while not stop_event.is_set():
        cap = cv2.VideoCapture(
            RTSP,
            cv2.CAP_FFMPEG,
            [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000
            ]
        )

        if not cap.isOpened():
            print("Camera unavailable. Reconnecting...")
            cap.release()
            stop_event.wait(1)
            continue

        print("Camera connected", flush=True)

        try:
            while not stop_event.is_set():
                ok, frame = cap.read()

                if not ok:
                    break

                crop = frame[CROP]

                if crop.size == 0:
                    continue

                b, g, r, _ = cv2.mean(crop)

                with condition:
                    latest_rgb = (r, g, b)
                    frame_id += 1
                    condition.notify_all()

        finally:
            cap.release()

        stop_event.wait(0.5)


# ========================================
# COLOR MEASUREMENT
# ========================================

def measure_color(color):
    samples = []
    deadline = time.monotonic() + SAMPLE_SECONDS

    with condition:
        last_id = frame_id

    while time.monotonic() < deadline:
        with condition:
            remaining = deadline - time.monotonic()

            if remaining <= 0:
                break

            ready = condition.wait_for(
                lambda: frame_id != last_id,
                timeout=remaining
            )

            if ready and latest_rgb is not None:
                last_id = frame_id
                samples.append(latest_rgb)

    if len(samples) < 5:
        raise RuntimeError(
            "Not enough fresh camera frames"
        )

    data = np.asarray(samples, dtype=np.float64)

    mean = np.mean(data, axis=0)
    std = np.std(data, axis=0)

    reference = np.array([
        int(color[i:i+2], 16)
        for i in (1, 3, 5)
    ])

    measured = np.round(mean, 2).tolist()

    measured_hex = "#{:02X}{:02X}{:02X}".format(
        *np.clip(np.rint(mean), 0, 255).astype(int)
    )

    return {
        "reference": color,
        "reference_rgb": reference.tolist(),
        "camera": measured_hex,
        "camera_rgb": measured,
        "std_rgb": np.round(std, 2).tolist(),
        "error": np.round(mean - reference, 2).tolist(),
        "frames": len(samples)
    }


# ========================================
# TV CALIBRATION PAGE
# ========================================

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport"
      content="width=device-width, initial-scale=1">
<title>Smart Color Calibration</title>

<style>
* { box-sizing: border-box; }

html, body {
    margin: 0;
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: #111;
    color: white;
    font-family: Arial, sans-serif;
}

#panel {
    position: absolute;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    text-align: center;
    width: 90%;
}

h1 {
    font-size: 42px;
}

p {
    font-size: 24px;
    color: #aaa;
}

button {
    border: 0;
    border-radius: 14px;
    padding: 24px 70px;
    font-size: 30px;
    background: white;
    color: black;
    cursor: pointer;
}
</style>
</head>

<body>

<div id="panel">
    <h1>Smart Color Calibration</h1>
    <p>Pi Ambilight Engine</p>
    <p>48 colors - Automatic measurement</p>
    <button onclick="startCalibration()">START</button>
</div>

<script>

var colors = __COLORS__;
var settle = __SETTLE__;

function wait(ms) {
    return new Promise(function(resolve) {
        setTimeout(resolve, ms);
    });
}

async function request(url) {
    var response = await fetch(url, {
        cache: "no-store"
    });

    var data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Request failed");
    }

    return data;
}

async function startCalibration() {
    var panel = document.getElementById("panel");
    panel.style.display = "none";

    try {
        var root = document.documentElement;

        if (root.requestFullscreen) {
            try {
                await root.requestFullscreen();
            } catch (e) {}
        }

        await request("/reset");

        for (var i = 0; i < colors.length; i++) {
            document.body.style.backgroundColor = colors[i];

            await wait(settle);

            await request("/measure?index=" + i);
        }

        await request("/finish");

        document.body.style.backgroundColor = "#111111";

        panel.innerHTML =
            "<h1>Calibration completed</h1>" +
            "<p>48 colors measured successfully</p>" +
            "<p>Results saved on Raspberry Pi</p>" +
            "<button onclick='location.reload()'>RESTART</button>";

        panel.style.display = "block";

    } catch (error) {
        document.body.style.backgroundColor = "#111111";

        panel.textContent = error.message;
        panel.style.display = "block";
    }
}

</script>
</body>
</html>
"""

HTML = HTML.replace(
    "__COLORS__", json.dumps(COLORS)
).replace(
    "__SETTLE__", str(SETTLE_MS)
)


# ========================================
# HTTP SERVER
# ========================================

class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def respond(self, data, status=200,
                content_type="application/json"):

        if isinstance(data, str):
            body = data.encode()
        else:
            body = json.dumps(data).encode()

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):

        if self.path == "/":
            self.respond(
                HTML,
                content_type="text/html; charset=utf-8"
            )

        elif self.path == "/reset":
            results.clear()

            print(
                "\n===== SMART CALIBRATION STARTED =====",
                flush=True
            )

            self.respond({"ok": True})

        elif self.path.startswith("/measure?index="):

            try:
                index = int(self.path.split("=")[1])

                if not 0 <= index < len(COLORS):
                    raise ValueError("Invalid index")

                color = COLORS[index]
                result = measure_color(color)

                results[index] = result

                print(
                    f"[{index+1:02d}/{len(COLORS)}] "
                    f"{color} -> {result['camera']} "
                    f"| RGB {result['camera_rgb']} "
                    f"| STD {result['std_rgb']} "
                    f"| {result['frames']} frames",
                    flush=True
                )

                self.respond(result)

            except Exception as error:
                print("ERROR:", error, flush=True)
                self.respond({"error": str(error)}, 500)

        elif self.path == "/finish":

            if len(results) != len(COLORS):
                self.respond(
                    {"error": "Incomplete calibration"},
                    400
                )
                return

            ordered = [
                results[i] for i in sorted(results)
            ]

            expected = np.array([
                r["reference_rgb"] for r in ordered
            ])

            measured = np.array([
                r["camera_rgb"] for r in ordered
            ])

            mae = float(
                np.mean(np.abs(measured - expected))
            )

            rmse = float(
                np.sqrt(
                    np.mean((measured - expected) ** 2)
                )
            )

            report = {
                "version": "smart-calibration-1.0",
                "colors": len(ordered),
                "crop": {
                    "y": [y, y + height],
                    "x": [x, x + width]
                },
                "mae": round(mae, 3),
                "rmse": round(rmse, 3),
                "measurements": ordered
            }

            with tempfile.NamedTemporaryFile(
                mode="w",
                prefix="ambilight-calibration-",
                suffix=".json",
                delete=False
            ) as f:
                path = f.name
                json.dump(report, f, indent=2)

            print("\n===== CALIBRATION RESULTS =====")

            for item in ordered:
                print(
                    f"TV {item['reference']} -> "
                    f"Camera {item['camera']} "
                    f"| RGB {item['camera_rgb']} "
                    f"| STD {item['std_rgb']}"
                )

            print("\n===== QUALITY REPORT =====")
            print("Colors:", len(ordered))
            print("Mean absolute RGB error:", round(mae, 2))
            print("RGB RMSE:", round(rmse, 2))
            print("Black level:", ordered[0]["camera_rgb"])
            print("Saved:", path, flush=True)

            self.respond({"ok": True})

        else:
            self.respond({"error": "Not found"}, 404)


# ========================================
# START
# ========================================

server = HTTPServer((args.bind, PORT), Handler)

thread = threading.Thread(
    target=camera_worker,
    daemon=True
)

thread.start()

print("========================================")
print("     AMBILIGHT SMART COLOR CALIBRATION")
print("========================================")
print("Colors:", len(COLORS))
print(f"Crop: {width} x {height}")
print("Continuous RTSP capture")
print(f"Listening: http://{args.bind}:{PORT}")
print("Press START on the TV")
print("========================================", flush=True)

try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    stop_event.set()
    server.server_close()
    thread.join(timeout=6)
