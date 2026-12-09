# Backup and Recovery

## Overview

The project includes encrypted backup and isolated
recovery utilities for the original Ambilight installation.

The public repository contains the application source,
documentation and example configuration.

Private production configuration is stored separately
in encrypted backups.

## Create a backup

Run on the installed Raspberry Pi as the application user:

```bash
bash scripts/backup.sh
```

The script requests sudo authorization and a backup
encryption passphrase.

Backups use GPG AES-256 encryption and are verified
before being published to the backup directory.

Default location:

```text
~/Backups/Pi-Ambilight-Engine/
```

Store a second copy on another physical device.

Keep the encryption passphrase separately.

## Verify an archive

```bash
bash scripts/restore.sh --check /path/to/backup.tar.gz.gpg
```

This validates the encrypted archive, expected file
structure, ownership metadata and supported permissions.

Compare the printed SHA-256 checksum against a separately
recorded trusted checksum.

## Preview recovery

```bash
bash scripts/restore.sh --dry-run /path/to/backup.tar.gz.gpg
```

This prints the planned file paths without replacing
the installed application.

## Isolated recovery

```bash
bash scripts/restore.sh --stage /path/to/backup.tar.gz.gpg
```

The script restores files into a private temporary
directory under /dev/shm.

The directory contains decrypted private information.

Keep it private and remove it after verification.

RAM-backed filesystems reduce persistent storage writes,
but swap and platform configuration must also be considered.

Isolated recovery does not activate services or restore
system ownership.

## Recovery preflight

```bash
bash scripts/restore-preflight.sh
```

The utility checks the operating system, dependencies,
group membership, storage and existing installation conflicts.

An existing installation is intentionally reported
as a recovery blocker.

## Reference permissions

| Component | Mode | Owner |
|---|---|---|
| Engine and Dashboard files | 0644 | Application user |
| MediaMTX executable | 0755 | Application user |
| MediaMTX configuration | 0644 | Application user |
| Restart token | 0600 | Application user |
| TLS certificate and private key | 0600 | Application user |
| Engine environment | 0600 | root:root |
| Systemd units | 0644 | root:root |
| Systemd drop-in files | 0644 | root:root |
| Sudoers configuration | 0440 | root:root |
| Dashboard directory | 0700 | Application user |
| Dashboard private directory | 0700 | Application user |
| MediaMTX directory | 0775 | Application user |

## Manual disaster recovery

If the original SD card fails:

1. Preserve the encrypted backup on a separate device.
2. Install a compatible 64-bit Raspberry Pi operating system.
3. Recreate the original application username and home directory.
4. Install the required Python, OpenCV, NumPy, FFmpeg,
   GPG, OpenSSL and system administration dependencies.
5. Verify camera availability and video/render group membership.
6. Run the recovery preflight.
7. Validate the trusted encrypted archive.
8. Extract it using isolated recovery mode.
9. Review and restore the application files into their
   original locations using the permissions documented above.
10. Restore private configuration and systemd unit files.
11. Review and validate any sudoers configuration using visudo.
12. Verify systemd units and device configuration.
13. Start MediaMTX, the engine and the Dashboard.
14. Confirm camera streaming, Hue synchronization and
    Yeelight operation.
15. Enable automatic service startup after successful tests.
16. Remove the isolated decrypted recovery directory.

Do not blindly extract an archive into the system root.
Do not overwrite an existing working installation.

Recovery onto a different username or home directory
requires manual adaptation of paths and configuration.

## Verification history

On December 9, 2026, the original Raspberry Pi installation
was backed up using AES-256 encryption.

All 16 backed-up files were recovered into an isolated
directory and compared byte-for-byte against the installed
originals.

Result:

- Identical: 16
- Different: 0

The test was repeated using RAM-backed staging with
the same successful result.

All three application services remained active.

Complete recovery onto a replacement operating system
has not yet been tested.

## Scope

This backup covers the Ambilight project and its associated
configuration. It is not a complete Raspberry Pi OS,
SD-card or smart-home system backup.

Other applications and services require their own backups.


## Dashboard settings (v1.2.0)

The backup utility additionally includes the dashboard
settings module and saved configuration when present:

- ~/ambilight-dashboard/ambilight_settings.py
- ~/.config/ambilight-dashboard/settings.json

The settings module must be installed alongside server.py.

The settings JSON must remain private, with mode 0600.
It contains both current and previous settings revisions.

Older archives without these files remain supported.
The settings JSON is created when settings are first saved.

Restore the settings module with mode 0644 and the
settings JSON with mode 0600, owned by the application user.
