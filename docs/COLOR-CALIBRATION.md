# Smart Color Calibration

Introduced in Pi Ambilight Engine v1.3.0.

## Camera Color Calibration

Optional per-channel RGB lookup table correction.

The included reference LUT was measured using an IMX219 NoIR
camera and an OLED television. Results may vary with other
cameras, displays, exposure and white balance settings.

Original camera brightness measurements remain unchanged.

## Yeelight Blue Protection

Optional correction for unwanted purple tones in blue scenes.

Saturated colors with hues between 192 and 235 degrees
are mapped to blue while preserving their HSV value.

This correction is hardware-specific and intentionally
disabled by default.

## Automatic measurement tool

Stop the Ambilight engine before measurement:

    sudo systemctl stop tv-yeelight-sync

Turn off ambient lighting and run the calibration tool
on the Raspberry Pi from the repository:

    python3 tools/ambilight-color-calibration.py --bind 0.0.0.0

Open http://<raspberry-pi-ip>:8095 on the television.

Press START and complete all 48 color measurements.

The tool prints the location of its private JSON report.

Stop the tool with Ctrl+C and restart the engine:

    sudo systemctl start tv-yeelight-sync

Use the tool only temporarily on a trusted local network.
Do not expose its HTTP port to the Internet.

The measurement tool does not automatically install or
generate a custom LUT. The included reference LUT is separate.

## Cinema and Gaming profiles

Cinema defaults prioritize smoother transitions:

- EMA: 0.25
- Fast alpha: 0.45
- Scene alpha: 0.55
- Transition: 220 ms
- Scene transition: 150 ms

Gaming defaults prioritize responsiveness:

- EMA: 0.98
- Fast alpha: 1.0
- Scene alpha: 1.0
- Transition: 30 ms
- Scene transition: 30 ms

Existing personalized profiles are preserved during upgrades.
