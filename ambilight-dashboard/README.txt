Ambilight Control v0.2 — read-only dashboard
============================================

Updates: distinct Engine / Hue Sync / Camera states, Standby 0 FPS,
process-safe journald telemetry, optional confirmed RGB preview.

No changes to Engine required to install v0.2. Does not connect to
Hue Box, camera, or Yeelight. Does not modify Engine files or service.

UPDATE ON MAC (after extracting zip):
  scp -r ~/Downloads/ambilight-dashboard pi@RASPBERRY_PI_IP:/home/pi/

ON RASPBERRY PI:
  python3 -m py_compile /home/pi/ambilight-dashboard/server.py
  sudo systemctl restart ambilight-dashboard
  systemctl is-active ambilight-dashboard tv-yeelight-sync
  curl -s http://RASPBERRY_PI_IP:8080/api/status

Open: http://RASPBERRY_PI_IP:8080 (refresh page, hard refresh if cached)

ABOUT LIVE RGB:
Default color preview is "no data" because Engine does not emit RGB
with LOG_COLOR_CHANGES=False. This is intentional, not a bug.
To enable accurate preview, OPTIONAL throttle-limited telemetry changes
are in the standalone file OPTIONAL-engine-rgb-patch.txt at ZIP root.
Do not apply them unless comfortable editing and testing Engine.

ROLLBACK:
  Restore the previous ambilight-dashboard/server.py and index.html
  or: sudo systemctl disable --now ambilight-dashboard
Main Ambilight Engine remains untouched by the Dashboard upgrade.

Security: local LAN only, no auth. Never port-forward 8080.
