# Pi Ambilight Engine

A low-latency, camera-based ambient lighting engine for Raspberry Pi.

Designed to extend Philips Hue Sync Box lighting with a synchronized
Yeelight LED strip, without requiring an additional HDMI capture device.

## Features

- Real-time camera-based color analysis
- Up to 30 FPS frame processing
- Hardware-accelerated H.264 decoding via FFmpeg
- Automatic software decoder fallback
- Latest-frame processing without frame queue accumulation
- Cinematic dominant color extraction
- Adaptive EMA color smoothing
- Spatial scene change detection
- Automatic Cinema, Gaming and Music profiles
- Adaptive brightness control
- Smart Dark Mode
- Philips Hue Sync Box state integration
- Automatic Hue connection recovery
- Yeelight LAN Music Mode
- Real-time web monitoring dashboard
- Authenticated service restart controls
- Uptime Kuma integration
- Systemd service management

## Architecture

```mermaid
flowchart TD
    TV[TV Screen] --> CAM[Raspberry Pi Camera]
    CAM --> MTX[MediaMTX RTSP Server]
    MTX --> FF[FFmpeg H264 Decoder]
    FF --> LF[Latest Frame Pipeline]
    LF --> CE[Adaptive Color Engine]
    CE --> BP[Brightness and Power Control]
    BP --> YL[Yeelight Music Mode]
    HUE[Philips Hue Sync Box] --> CE
    CE --> RGB[RAM RGB Telemetry]
    RGB --> WEB[Web Dashboard]
    CE --> KUMA[Uptime Kuma]
```

The Hue Sync Box provides synchronization state and mode information.
Video processing is performed independently using the camera stream.

Temporary Hue API failures do not interrupt an already active
lighting session. The last known synchronization state is retained
until communication is restored.

## Hardware

Development and testing platform:

- Raspberry Pi 4 Model B, 4 GB RAM
- Raspberry Pi Camera v2 NoIR
- Philips Hue Play HDMI Sync Box 8K
- Philips Hue Play Gradient Lightstrip
- Yeelight Aurora Lightstrip Plus
- LG OLED television

## Performance

Measured on physical hardware during the December 8, 2026 test:

| Metric | Observed result |
| --- | --- |
| Camera stream | 1280 x 720 |
| Processing region | 408 x 95 pixels |
| Processing rate | Approximately 30 FPS |
| Frame age at processing | Approximately 2.5 ms |
| Skipped frames after stabilization | 0 in sampled intervals |
| CPU temperature during active sync | 52.6 C |
| Decoder | h264_v4l2m2m |

Frame age represents the age of the decoded frame when consumed
by the engine. It is not an end-to-end lighting latency measurement.

## Project structure

- tv-yeelight-sync.py - Main lighting engine
- ambilight-dashboard/ - Web monitoring application
- systemd/ - Service definitions
- config/ - Configuration examples
- docs/ - Technical documentation

## Security

Device credentials must be stored outside the repository.

The dashboard is intended for trusted local networks.
Administrative restart actions use a separate local secret.

Do not expose the dashboard directly to the public internet.

## Project status

Experimental personal smart-home project tested on real hardware.

Not affiliated with Philips Hue, Signify or Yeelight.
