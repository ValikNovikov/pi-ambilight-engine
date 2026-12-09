#!/usr/bin/env bash

set -Eeuo pipefail

VERSION="1.0.0-alpha.1"

ok() {
    echo "[ OK ] $*"
}

warn() {
    echo "[WARN] $*"
}

die() {
    echo "[ERROR] $*" >&2
    exit 1
}

if [[ "${1:-}" == "--help" ]]; then
    echo "Pi Ambilight Engine - Recovery Preflight"
    echo "Usage: bash scripts/restore-preflight.sh"
    echo "Read-only system readiness check."
    exit 0
fi

echo "========================================"
echo "    PI AMBILIGHT RECOVERY PREFLIGHT"
echo "    Version $VERSION"
echo "========================================"

[[ "$(uname -s)" == "Linux" ]] ||
    die "Linux required"

[[ "$(uname -m)" == "aarch64" ]] ||
    die "ARM64 architecture required"

[[ "$EUID" -ne 0 ]] ||
    die "Run as the target user without sudo"

source /etc/os-release

[[ "$ID" == "debian" && "$VERSION_CODENAME" == "trixie" ]] ||
    die "Debian 13 trixie required"

ok "Supported operating system and architecture"

TARGET_USER="$(id -un)"
TARGET_GROUP="$(id -gn)"

[[ "$HOME" == "/home/$TARGET_USER" ]] ||
    die "Unsupported home directory"

echo
echo "===== TARGET ====="
echo "User:  $TARGET_USER"
echo "Group: $TARGET_GROUP"
echo "Home:  $HOME"

BLOCKERS=0

echo
echo "===== DEPENDENCIES ====="

PACKAGES=(
    python3
    python3-opencv
    python3-numpy
    ffmpeg
    ca-certificates
    openssl
    curl
    sudo
    gpg
)

for package in "${PACKAGES[@]}"; do
    if [[ "$(dpkg-query -W -f='${Status}' "$package" 2>/dev/null || true)" == "install ok installed" ]]; then
        ok "$package"
    else
        warn "Missing package: $package"
        BLOCKERS=$((BLOCKERS + 1))
    fi
done

echo
echo "===== PYTHON RUNTIME ====="

if python3 -c 'import cv2, numpy; print("OpenCV:", cv2.__version__); print("NumPy:", numpy.__version__)'; then
    ok "Python dependencies available"
else
    warn "Python import test failed"
    BLOCKERS=$((BLOCKERS + 1))
fi

echo
echo "===== HARDWARE DECODER ====="

DECODERS="$(ffmpeg -hide_banner -decoders 2>/dev/null || true)"

if grep -q 'h264_v4l2m2m' <<< "$DECODERS"; then
    ok "H264 hardware decoder available in FFmpeg"
else
    warn "H264 hardware decoder not detected"
    BLOCKERS=$((BLOCKERS + 1))
fi

echo
echo "===== USER GROUPS ====="

USER_GROUPS="$(id -nG)"

for group in video render; do
    if grep -qw "$group" <<< "$USER_GROUPS"; then
        ok "User belongs to $group"
    else
        warn "Missing group membership: $group"
        BLOCKERS=$((BLOCKERS + 1))
    fi
done

echo
echo "===== AVAILABLE STORAGE ====="

DISK_KB="$(df -Pk "$HOME" | awk 'END {print $4}')"
RAM_KB="$(df -Pk /dev/shm | awk 'END {print $4}')"

echo "Home filesystem free: $((DISK_KB / 1024)) MiB"
echo "Temporary RAM free:   $((RAM_KB / 1024)) MiB"

if (( DISK_KB < 524288 )); then
    warn "Less than 512 MiB free storage"
    BLOCKERS=$((BLOCKERS + 1))
else
    ok "Sufficient free storage for current backup"
fi

if (( RAM_KB < 131072 )); then
    warn "Less than 128 MiB free temporary RAM"
    BLOCKERS=$((BLOCKERS + 1))
else
    ok "Sufficient temporary RAM for current backup"
fi

echo
echo "===== INSTALLATION CONFLICTS ====="

sudo -v

PATHS=(
    "$HOME/tv-yeelight-sync.py"
    "$HOME/ambilight-dashboard"
    "$HOME/mediamtx"
    "$HOME/.config/ambilight-dashboard"
    "/etc/default/tv-yeelight-sync"
    "/etc/default/ambilight-dashboard"
    "/etc/sudoers.d/90-ambilight-dashboard-restarts"
)

for service in mediamtx tv-yeelight-sync ambilight-dashboard; do
    for base in /etc/systemd/system /usr/lib/systemd/system /lib/systemd/system /run/systemd/system; do
        PATHS+=("$base/$service.service")
        PATHS+=("$base/$service.service.d")
    done
done

for path in "${PATHS[@]}"; do
    if sudo test -e "$path" || sudo test -L "$path"; then
        warn "Existing path: $path"
        BLOCKERS=$((BLOCKERS + 1))
    fi
done

echo
echo "===== SYSTEMD CONFLICTS ====="

for service in mediamtx tv-yeelight-sync ambilight-dashboard; do
    if STATE="$(systemctl show "$service.service" -p LoadState --value 2>/dev/null)"; then
        if [[ "$STATE" == "not-found" ]]; then
            ok "$service not installed"
        else
            warn "$service: $STATE"
            BLOCKERS=$((BLOCKERS + 1))
        fi
    else
        warn "Unable to verify $service"
        BLOCKERS=$((BLOCKERS + 1))
    fi
done

echo
echo "===== RECOVERY READINESS ====="

if (( BLOCKERS > 0 )); then
    warn "Blockers detected: $BLOCKERS"
    warn "RECOVERY BLOCKED"
    ok "Existing installation preserved"
    ok "No application or system configuration files modified"
    exit 2
fi

ok "No recovery blockers detected"
ok "SYSTEM PREFLIGHT PASSED"
ok "No application or system configuration files modified"
