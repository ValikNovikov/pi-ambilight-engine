#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

if [[ "${1:-}" == "--help" ]]; then
    echo "Pi Ambilight Engine - Encrypted Backup"
    echo "Usage: bash scripts/backup.sh"
    echo "Run as the installed Linux user, not root."
    echo "Requires: sudo, tar, gzip, gpg, sha256sum"
    exit 0
fi

[[ "$(uname -s)" == "Linux" ]] || {
    echo "[ERROR] Backup requires Linux"
    exit 1
}

[[ "$EUID" -ne 0 ]] || {
    echo "[ERROR] Run without sudo"
    exit 1
}

for cmd in sudo tar gzip gpg sha256sum; do
    command -v "$cmd" >/dev/null || {
        echo "[ERROR] Missing dependency: $cmd"
        exit 1
    }
done

export GPG_TTY="$(tty)"

BACKUP_DIR="$HOME/Backups/Pi-Ambilight-Engine"
STAMP="$(date +%Y-%m-%d_%H-%M-%S)"
NAME="ambilight-backup-${STAMP}.tar.gz.gpg"
BACKUP="$BACKUP_DIR/$NAME"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

[[ ! -e "$BACKUP" ]] || {
    echo "[ERROR] Backup already exists"
    exit 1
}

TEMP_DIR="$(mktemp -d "$BACKUP_DIR/.backup-XXXXXX")"

trap 'rm -rf -- "$TEMP_DIR"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

PARTIAL="$TEMP_DIR/$NAME"

echo "========================================"
echo "       PI AMBILIGHT ENGINE BACKUP"
echo "========================================"

sudo -v

HOME_REL="${HOME#/}"

REQUIRED=(
    "$HOME_REL/tv-yeelight-sync.py"
    "$HOME_REL/ambilight-dashboard/server.py"
    "$HOME_REL/ambilight-dashboard/index.html"
    "$HOME_REL/.config/ambilight-dashboard/restart-token"
    "$HOME_REL/mediamtx/mediamtx"
    "$HOME_REL/mediamtx/mediamtx.yml"
    "etc/default/tv-yeelight-sync"
    "etc/systemd/system/tv-yeelight-sync.service"
    "etc/systemd/system/ambilight-dashboard.service"
    "etc/systemd/system/mediamtx.service"
)

OPTIONAL=(
    "$HOME_REL/ambilight-dashboard/README.txt"
    "$HOME_REL/ambilight-dashboard/ambilight_settings.py"
    "$HOME_REL/.config/ambilight-dashboard/settings.json"
    "$HOME_REL/mediamtx/LICENSE"
    "$HOME_REL/mediamtx/auto.crt"
    "$HOME_REL/mediamtx/auto.key"
    "etc/default/ambilight-dashboard"
    "etc/systemd/system/ambilight-dashboard.service.d"
    "etc/systemd/system/tv-yeelight-sync.service.d"
    "etc/systemd/system/mediamtx.service.d"
    "etc/sudoers.d/90-ambilight-dashboard-restarts"
)

FILES=()

echo "[INFO] Checking required files"

for path in "${REQUIRED[@]}"; do
    if sudo test -f "/$path"; then
        FILES+=("$path")
        echo "[ OK ] /$path"
    else
        echo "[ERROR] Missing required file: /$path"
        exit 1
    fi
done

for path in "${OPTIONAL[@]}"; do
    if sudo test -e "/$path"; then
        FILES+=("$path")
        echo "[ OK ] /$path"
    fi
done

echo
echo "[INFO] Creating AES-256 encrypted backup"
echo "[INFO] Enter a strong backup passphrase"

sudo tar -C / -czf - "${FILES[@]}" |
    gpg --pinentry-mode loopback \
        --no-symkey-cache \
        --symmetric \
        --cipher-algo AES256 \
        --output "$PARTIAL"

echo
echo "[INFO] Verifying encrypted backup"
echo "[INFO] Enter the same passphrase again"

gpg --pinentry-mode loopback \
    --no-symkey-cache \
    --decrypt "$PARTIAL" |
    tar -tzf - > /dev/null

# Publish only after successful verification.
# A hard link prevents overwriting an existing backup.
ln "$PARTIAL" "$BACKUP"

chmod 600 "$BACKUP"

echo
echo "[ OK ] BACKUP VERIFICATION PASSED"
echo "[ OK ] Backup created successfully"

ls -lh "$BACKUP"

echo
echo "===== SHA256 ====="

(
    cd "$BACKUP_DIR"
    sha256sum "$NAME"
)

echo
echo "Backup: $BACKUP"
echo "Copy this file to a separate storage device."
echo "Keep the passphrase separately."
echo "Do not commit private backups to Git."
