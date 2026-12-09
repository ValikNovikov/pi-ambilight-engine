# Dashboard Control v1.2.0 — candidate

The existing monitoring UI, color algorithms, hardware decoder, Hue worker and Yeelight transport are retained. Settings are accessible after the existing maintenance login. The UI provides grouped controls for color, brightness, Dark & Scene, camera crop/processing FPS, and Cinema/Gaming/Music profiles. Settings are saved separately from Python code. Save does not restart or change the running engine; Apply requests the existing authorized engine restart. Reset and Rollback update the saved configuration only; apply them separately. The previous saved revision is retained, not a history of every revision. Revision numbers detect stale concurrent edits.

The crop diagram is schematic, not live video. The source stream must remain 1280×720. The FPS control limits processing below 30 FPS; 30 preserves the existing unthrottled processing path. It does not change MediaMTX sensor FPS, exposure, or white balance. Device addresses and tokens remain in private environment configuration and are not exposed by this API. Global brightness bounds apply when adaptive brightness is enabled; profile maximums further limit that adaptive output. Manual controls apply when automatic Hue profiles are disabled. Existing Hue standby behavior is unchanged.

## Files

- `tv-yeelight-sync.py`
- `ambilight-dashboard/server.py`
- `ambilight-dashboard/index.html`
- `ambilight-dashboard/ambilight_settings.py`
- `tests/test_settings.py`

The new shared module must be placed alongside the dashboard server, in the `ambilight-dashboard` directory next to the engine file's parent directory. Both services must run as the same user. The private settings file is `~/.config/ambilight-dashboard/settings.json` (0600). A missing file uses the original defaults; an invalid file logs a warning and uses original defaults. If invalid, inspect it locally before repairing or moving it. No new systemd or sudoers privileges are needed. Existing maintenance authentication and HTTP same-origin restrictions remain; use only on a trusted LAN, not on the public internet.

## Tests

`python3 tests/test_settings.py` requires Python, NumPy and OpenCV. It tests defaults, validation, persistence, rollback, stale revisions, unsafe file types, loading settings in the engine without calling main, and HTTP authorization using synthetic fixtures. It does not access physical lighting equipment. Browser and Raspberry Pi acceptance still required.

## Backup

The v1.1 backup utility predates the new module and JSON. Until its allowlist is updated, retain the v1.2 source from Git and separately encrypt the settings JSON after making changes:

```sh
umask 077
mkdir -p "$HOME/Backups/Pi-Ambilight-Engine"
gpg --symmetric --cipher-algo AES256 --output "$HOME/Backups/Pi-Ambilight-Engine/dashboard-settings-$(date +%Y%m%d-%H%M%S).json.gpg" "$HOME/.config/ambilight-dashboard/settings.json"
```

Copy the encrypted file to a second device. Do not commit runtime settings or decrypted backup files. Restore the settings file only after verifying the backup and use mode 0600 with the application user's ownership. The source module is not secret.
