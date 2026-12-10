<div align="center">
  <img src="docs/images/banner.png" alt="Pi Ambilight Engine" width="100%">
</div>

<div align="center">

# Pi Ambilight Engine

### Real-time camera-based ambient lighting for Raspberry Pi

![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![Raspberry Pi](https://img.shields.io/badge/Raspberry_Pi-4-A22846?logo=raspberrypi&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-Computer_Vision-5C3EE8?logo=opencv&logoColor=white)
![FFmpeg](https://img.shields.io/badge/FFmpeg-Hardware_Acceleration-007808?logo=ffmpeg&logoColor=white)
![Performance](https://img.shields.io/badge/Performance-30_FPS-2EA043)
![Version](https://img.shields.io/badge/Version-1.0.0-blue)
![Platform](https://img.shields.io/badge/Platform-Linux-FCC624?logo=linux&logoColor=black)

**Hardware accelerated. Adaptive. Local-first.**

</div>

---

## Overview

Pi Ambilight Engine is a low-latency ambient lighting system
designed to extend Philips Hue Sync Box lighting using a
camera-driven Yeelight LED strip.

Instead of capturing the HDMI signal, the engine analyzes
the actual television image through a Raspberry Pi camera.

This architecture does not require an additional HDMI
capture device and remains independent of the HDMI signal path.

The engine combines real-time computer vision, adaptive
color processing, hardware video decoding and local
network communication.

## Performance

| Metric | Observed result |
| :--- | :--- |
| Frame processing | ~30 FPS |
| Decoded frame age | ~2.5 ms |
| Skipped frames | 0 in stabilized test intervals |
| Camera resolution | 1280 x 720 |
| Processing region | 408 x 95 pixels |
| CPU temperature | 52.6 C |
| Video decoder | H.264 V4L2M2M |
| Hardware | Raspberry Pi 4, 4 GB |

Measured on physical hardware on December 8, 2026.

Frame age measures the time between decoded frame
availability and engine consumption. It does not
represent full screen-to-light latency.

## Core Features

### Real-Time Video Pipeline

- Hardware-accelerated H.264 decoding
- FFmpeg software decoder fallback
- Latest-frame processing architecture
- Region-of-interest cropping
- Frame freshness monitoring
- Automatic camera reconnection

### Cinematic Color Engine

- HSV-based color analysis
- Saturation and brightness weighting
- Dominant hue histogram clustering
- Circular hue averaging
- Adaptive dominant color blending
- Configurable color saturation
- Legacy RGB processing mode

### Adaptive Color Smoothing

The engine dynamically adjusts its exponential moving
average according to the magnitude of color changes.

Small changes receive stronger smoothing.
Large visual transitions receive faster response.

Spatial scene change detection enables rapid adaptation
when the entire scene changes.

### Automatic Lighting Profiles

| Profile | Behavior |
| :--- | :--- |
| Cinema | Smooth and cinematic color transitions |
| Gaming | Fast and responsive color changes |
| Music | Balanced intermediate response |

Profiles are selected automatically according to the
Philips Hue Sync Box operating mode.

### Adaptive Brightness

- Nonlinear brightness mapping
- Independent rise and fall smoothing
- Configurable brightness limits
- Smart Dark Mode
- Separate darkness and restoration thresholds

### Fault-Tolerant Hue Integration

Hue status monitoring runs in a dedicated background
worker, independently of the video processing pipeline.

- Normal polling interval: 15 seconds
- Request timeout: 3 seconds
- Adaptive retry interval: 30-60 seconds
- Automatic connection recovery
- Last known synchronization state retention
- Last active lighting profile retention

During an established active session, temporary Hue
communication failures do not stop camera processing
or Yeelight color synchronization.

### Yeelight Music Mode

The engine uses Yeelight LAN Music Mode to maintain
a persistent TCP connection for RGB and brightness
updates.

Change thresholds suppress redundant commands and
reduce unnecessary network traffic.

## System Architecture

```mermaid
flowchart TD
    TV[Television] --> CAM[Raspberry Pi Camera]
    CAM --> RTSP[MediaMTX RTSP]
    RTSP --> FF[FFmpeg Hardware Decoder]
    FF --> FRAME[Latest Frame Pipeline]
    FRAME --> COLOR[Adaptive Color Engine]
    COLOR --> BRIGHT[Brightness and Power Control]
    BRIGHT --> LED[Yeelight Music Mode]

    HUE[Philips Hue Sync Box] --> WORKER[Hue Status Worker]
    WORKER --> COLOR

    COLOR --> TELEMETRY[Shared Memory Telemetry]
    TELEMETRY --> DASH[Web Dashboard]

    COLOR --> HEALTH[Health Monitoring]
    HEALTH --> KUMA[Uptime Kuma]
```

## Web Dashboard

<!-- DASHBOARD-SCREENSHOTS-START -->

![Dashboard screenshot 1](docs/images/dashboard-01.png)

![Dashboard screenshot 2](docs/images/dashboard-02.png)

![Dashboard screenshot 3](docs/images/dashboard-03.png)

![Dashboard screenshot 4](docs/images/dashboard-04.png)

<!-- DASHBOARD-SCREENSHOTS-END -->

A lightweight local monitoring application with
a Python backend and browser-based frontend.

Designed to provide system visibility without adding
extra requests to the Hue Sync Box, Yeelight strip
or camera stream.

Features include:

- Real-time system status
- FPS monitoring
- CPU temperature monitoring
- RGB color telemetry
- RAM-based monitoring history
- Service status monitoring
- Authenticated service restart controls
- Responsive browser interface

## Technology Stack

| Component | Technology |
| :--- | :--- |
| Engine | Python |
| Computer vision | OpenCV |
| Numerical processing | NumPy |
| Video decoding | FFmpeg |
| Camera streaming | MediaMTX |
| Lighting communication | Yeelight LAN TCP |
| Dashboard backend | Python HTTP Server |
| Dashboard frontend | HTML, CSS, JavaScript |
| Service management | systemd |
| Health monitoring | Uptime Kuma |
| Version control | Git |

## Hardware Configuration

Development and testing platform:

- Raspberry Pi 4 Model B, 4 GB RAM
- Raspberry Pi Camera v2 NoIR
- Philips Hue Play HDMI Sync Box 8K
- Philips Hue Play Gradient Lightstrip
- Yeelight Aurora Lightstrip Plus
- OLED television

The project is designed as a single-zone lighting
extension for the lower part of a television.

## Project Structure

```
pi-ambilight-engine/
├── tv-yeelight-sync.py
├── ambilight-dashboard/
│   ├── server.py
│   ├── index.html
│   └── README.txt
├── config/
│   └── .env.example
├── systemd/
│   ├── tv-yeelight-sync.service
│   ├── ambilight-dashboard.service
│   └── mediamtx.service
├── docs/
│   └── ENGINE.md
└── README.md
```

## Technical Documentation

- [Engine algorithms and technical design](docs/ENGINE.md)
- [Dashboard documentation](ambilight-dashboard/README.txt)
- [Configuration example](config/.env.example)

## Security and Privacy

Device credentials and private configurations must
remain outside the Git repository.

The dashboard is intended for trusted local networks.
Administrative controls require a separate local secret.

Do not expose the dashboard directly to the internet.

The Hue integration currently uses an unverified local
TLS connection. Use it only within a trusted network.

## Project Status

Version 1.0.0 represents the initial project baseline.

The lighting engine has been tested on physical hardware.
The portable repository configuration and installation
process require additional validation.

Full screen-to-light latency measurements are planned.

## Roadmap

- [ ] Dashboard screenshots
- [ ] Automated installation
- [ ] Portable device configuration
- [ ] Automated engine tests
- [ ] End-to-end latency benchmarks
- [ ] Extended connection recovery testing
- [ ] Additional lighting zones

---

<div align="center">

**Pi Ambilight Engine**

A personal engineering project focused on real-time
ambient lighting, performance and reliability.

Not affiliated with Philips Hue, Signify or Yeelight.

</div>
