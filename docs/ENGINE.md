# Ambilight Engine — Technical Design

## 1. Video Processing Pipeline

MediaMTX provides the camera stream over RTSP.

FFmpeg uses the h264_v4l2m2m hardware decoder when available,
with automatic fallback to software H.264 decoding.

The camera region of interest is cropped before Python processing.
Only the latest decoded frame is retained to minimize buffering.

## 2. Cinematic Color Extraction

The engine converts camera frames from BGR to HSV.

Color extraction combines:

- Saturation-weighted pixel analysis
- Brightness-weighted pixel analysis
- Hue histogram clustering
- Circular hue averaging
- Dominant color and weighted RGB blending

This approach reduces the washed-out appearance associated
with simple average RGB extraction.

## 3. Adaptive Color Smoothing

The engine uses an exponential moving average:

Output = alpha * Current + (1 - alpha) * Previous

The smoothing coefficient adapts to the distance between
the previous smoothed color and the current target color.

Small changes receive stronger smoothing to reduce noise.
Large changes receive faster response.

## 4. Spatial Scene Change Detection

A lightweight 48 x 12 pixel spatial sample is generated
from the camera region.

The detector evaluates pixel differences, mean difference
and the proportion of changed pixels.

A cooldown prevents excessive scene change triggers.

## 5. Automatic Lighting Profiles

Cinema:
- Softer color transitions
- Reduced visual flicker
- Balanced dominant color extraction

Gaming:
- Faster color response
- Shorter transitions
- Stronger dominant colors

Music:
- Intermediate smoothing and color response

Profiles are selected automatically using Hue Sync Box mode.

## 6. Adaptive Brightness

Screen brightness is calculated from the HSV value channel.

A nonlinear contrast curve maps camera brightness to
the supported Yeelight brightness range.

Independent rise and fall smoothing coefficients reduce
abrupt brightness fluctuations.

## 7. Smart Dark Mode

Separate darkness and brightness thresholds provide hysteresis.

The engine can turn the strip off during sufficiently dark scenes
and restore lighting when the screen becomes bright again.

## 8. Hue Fault Tolerance

Hue status requests run in a dedicated background worker.

Normal polling interval: 15 seconds.
Request timeout: 3 seconds.
Failure retry interval: 30 to 60 seconds.

During communication failures, the last confirmed synchronization
state and lighting mode are retained.

Camera processing and Yeelight updates continue during an
established active session.

On startup, the engine requires an initial successful Hue response.

## 9. Yeelight Communication

Yeelight Music Mode provides a persistent TCP connection
for RGB and brightness commands.

Color and brightness thresholds suppress unnecessary updates.
Connection recovery is handled independently of Hue polling.

## 10. Dashboard Telemetry

The latest successfully sent RGB color is published through
an atomic JSON file in shared memory.

The dashboard does not require additional Hue, Yeelight
or camera connections.

Monitoring history is maintained in RAM.

## 11. Health Monitoring

Uptime Kuma receives service health information including:

- Engine state
- CPU temperature
- Active Hue mode
- Processing FPS
- Hue connection status
- Camera availability
- Yeelight availability

Hue communication failure alone does not mark the engine DOWN.

## 12. Current Limitations

- A single RGB strip represents one lighting zone.
- Camera positioning and color calibration affect accuracy.
- NoIR camera color reproduction may require correction.
- End-to-end lighting latency has not been measured.
- Cold startup requires a successful Hue API response.
- Hue mode changes are subject to the polling interval.
- Extended Hue outage behavior requires further hardware testing.
