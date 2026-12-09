# Installation and Configuration

## Reference hardware

- Raspberry Pi 4 Model B, 4 GB RAM
- Raspberry Pi Camera Module v2 NoIR (IMX219)
- Philips Hue Play HDMI Sync Box 8K
- Philips Hue Play Gradient Lightstrip
- Yeelight Aurora Lightstrip Plus

## Reference software environment

- Debian 13 trixie, ARM64
- Python 3.13.5
- OpenCV 4.10.0
- NumPy 2.2.4
- FFmpeg 7.1.5
- MediaMTX v1.21.3
- systemd

These versions describe the tested installation.
They are not a guarantee of compatibility with every
Raspberry Pi operating system or camera.

## Repository

Clone the repository and enter its directory.

```bash
git clone https://github.com/ValikNovikov/pi-ambilight-engine.git
cd pi-ambilight-engine
```

## Installation utility

The installation utility is experimental and intended
for a fresh target system.

Inspect the available options:

```bash
bash install.sh --help
```

Run the compatibility check:

```bash
bash install.sh --check
```

Review the installation plan:

```bash
bash install.sh --dry-run
```

The installer detects existing installation files and
service conflicts. Do not bypass these checks.

A complete clean installation has not been verified.
Review the installer before executing its installation mode.

## Standard installation layout

Application files are stored in the target user's home
directory:

- ~/tv-yeelight-sync.py
- ~/ambilight-dashboard/
- ~/mediamtx/

Private engine configuration:

- /etc/default/tv-yeelight-sync

Systemd service definitions:

- /etc/systemd/system/mediamtx.service
- /etc/systemd/system/tv-yeelight-sync.service
- /etc/systemd/system/ambilight-dashboard.service

## Private configuration

Use config/.env.example as a reference.

Configure the actual local device addresses and credentials
outside the Git repository.

Never commit Hue credentials, restart tokens, TLS private
keys or complete production configuration files.

## Reference camera configuration

The original hardware installation uses:

| Parameter | Value |
|---|---|
| Sensor | IMX219 NoIR |
| Resolution | 1280 x 720 |
| Frame rate | 30 FPS |
| H.264 IDR period | 15 |
| Bitrate | 5000000 |
| White balance | Custom |
| AWB gains | 1.7, 1.17 |
| Shutter | 20000 |
| Analogue gain | 3.0 |
| Metering | Centre |
| Denoise | Off |

Reference tuning file:

```text
/usr/share/libcamera/ipa/rpi/vc4/imx219_noir.json
```

The original engine uses the following camera crop:

```python
CROP = (slice(60, 155), slice(20, 428))
```

Camera placement, exposure, white balance and crop
must be calibrated for each physical installation.

The example MediaMTX configuration is a starting point,
not a replacement for a working production configuration.

## Service activation

After reviewing all private configuration, service paths,
permissions and camera settings:

```bash
sudo systemctl daemon-reload
sudo systemctl start mediamtx
sudo systemctl start tv-yeelight-sync
sudo systemctl start ambilight-dashboard
```

Check all service states:

```bash
systemctl is-active mediamtx tv-yeelight-sync ambilight-dashboard
```

Enable automatic startup only after successful testing:

```bash
sudo systemctl enable mediamtx tv-yeelight-sync ambilight-dashboard
```

## Basic diagnostics

```bash
vcgencmd measure_temp
vcgencmd get_throttled
free -h
df -h
cat /proc/swaps
```

Service diagnostics:

```bash
sudo journalctl -u mediamtx -n 30 --no-pager
sudo journalctl -u tv-yeelight-sync -n 30 --no-pager
sudo journalctl -u ambilight-dashboard -n 30 --no-pager
```

Review diagnostic output for private information before
sharing it publicly.

## Network security

The dashboard is designed for a trusted local network.
Do not expose administrative controls directly to the
internet.

The Hue connection currently uses unverified local TLS.

See BACKUP-RESTORE.md before replacing or reinstalling
an existing working installation.


## Dashboard configuration (v1.2.0)

Open the dashboard and authenticate in the maintenance
section to access Settings.

Configuration is saved locally and applied by restarting
the Ambilight Engine.

See [Dashboard Settings](../DASHBOARD-SETTINGS.md).
