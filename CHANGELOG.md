# Changelog

## 1.3.0

### Added

- Optional IMX219 NoIR RGB LUT color correction.
- Optional Yeelight Blue Protection.
- Interactive 48-color camera measurement tool.
- Dashboard controls for hardware-specific color correction.
- Backward-compatible migration of v1.2.0 settings.
- Color correction and configuration integration tests.

### Improved

- Smoother Cinema color transitions.
- Faster Gaming color response.
- Preservation of original screen brightness measurements.
- Private calibration reports and explicit network binding.

### Compatibility

- Existing user settings are preserved.
- Hardware-specific corrections are disabled by default.
- Music profile defaults remain unchanged.


## 1.2.0

Dashboard Control release.

### Added

- Authenticated web-based settings.
- Color, brightness and smoothing configuration.
- Cinema, Gaming and Music profile controls.
- Camera processing FPS and crop configuration.
- Persistent settings with validation and revision tracking.
- Reset to defaults and configuration rollback.
- Settings API regression tests.
- Backup and installer support for dashboard settings.

### Notes

Settings are applied through an engine restart.
Camera processing FPS does not change sensor FPS.
The original video processing algorithms remain unchanged.

Automated clean installation remains experimental.
Full system recovery requires manual steps.

## 1.1.0

Documentation and maintenance release.

### Added

- Experimental automated installation utility.
- MediaMTX download and checksum verification.
- Existing-installation conflict detection.
- Encrypted AES-256 backup utility.
- Backup integrity verification.
- Isolated restore utility.
- Recovery readiness checks.
- RAM-backed restore staging.
- Strict archive ownership and permission validation.
- Installation and recovery documentation.

### Verified

- Installer compatibility and dry-run checks on Raspberry Pi 4.
- Encrypted production backup creation.
- SHA-256 verification after transfer to a separate computer.
- Isolated recovery of all 16 backed-up files.
- Byte-for-byte comparison with the original installation.
- Recovery conflict detection on an existing installation.

### Limitations

- Clean automated installation has not been fully tested.
- Live-system automated recovery is not implemented.
- Full screen-to-light latency has not been measured.

The original lighting engine and dashboard behavior
remain unchanged.

## 1.0.0

- Initial working Ambilight Engine baseline.
- Camera-based ambient lighting.
- Hardware-accelerated video decoding.
- Adaptive color and brightness processing.
- Hue Sync Box and Yeelight integration.
- Local monitoring dashboard.
