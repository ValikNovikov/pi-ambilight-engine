#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

VERSION="1.1.0-alpha.3"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

MODE="install"
TARGET_USER="${SUDO_USER:-$(id -un)}"
MEDIAMTX_BIN=""
MEDIAMTX_CONFIG=""

log() {
    printf '\033[1;34m[INFO]\033[0m %s\n' "$*"
}

ok() {
    printf '\033[1;32m[ OK ]\033[0m %s\n' "$*"
}

warn() {
    printf '\033[1;33m[WARN]\033[0m %s\n' "$*"
}

die() {
    printf '\033[1;31m[ERROR]\033[0m %s\n' "$*" >&2
    exit 1
}

usage() {
    cat <<EOF
Pi Ambilight Engine Installer $VERSION

Usage:
  bash install.sh --check
  bash install.sh --dry-run
  sudo bash install.sh [options]

Options:
  --check                 Check compatibility
  --dry-run               Preview installation
  --user USER             Target Linux user
  --mediamtx-bin PATH      MediaMTX ARM64 binary
  --mediamtx-config PATH   MediaMTX configuration
  --help                  Show help

Existing files are never overwritten.
Services are not started automatically.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --check)
            MODE="check"
            shift
            ;;
        --dry-run)
            MODE="dry-run"
            shift
            ;;
        --user)
            [[ $# -ge 2 ]] || die "Missing user"
            TARGET_USER="$2"
            shift 2
            ;;
        --mediamtx-bin)
            [[ $# -ge 2 ]] || die "Missing binary path"
            MEDIAMTX_BIN="$2"
            shift 2
            ;;
        --mediamtx-config)
            [[ $# -ge 2 ]] || die "Missing config path"
            MEDIAMTX_CONFIG="$2"
            shift 2
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            die "Unknown option: $1"
            ;;
    esac
done

echo
echo "========================================"
echo "       PI AMBILIGHT ENGINE"
echo "       Installer $VERSION"
echo "========================================"
echo

log "Checking repository..."

REQUIRED_FILES=(
    "tv-yeelight-sync.py"
    "ambilight-dashboard/server.py"
    "ambilight-dashboard/ambilight_settings.py"
    "ambilight-dashboard/index.html"
    "config/.env.example"
    "config/mediamtx.example.yml"
    "scripts/download-mediamtx.sh"
    "systemd/tv-yeelight-sync.service"
    "systemd/ambilight-dashboard.service"
    "systemd/mediamtx.service"
)

for file in "${REQUIRED_FILES[@]}"; do
    [[ -f "$ROOT/$file" ]] || die "Missing: $file"
    ok "$file"
done

OS="$(uname -s)"
ARCH="$(uname -m)"

log "Operating system: $OS"
log "Architecture: $ARCH"
log "Mode: $MODE"

if [[ "$OS" != "Linux" ]]; then
    if [[ "$MODE" == "check" || "$MODE" == "dry-run" ]]; then
        warn "Development host detected."
        ok "Repository structure is valid."
        warn "Linux runtime checks were not performed."
        exit 0
    fi

    die "Installation requires Linux."
fi

[[ "$ARCH" == "aarch64" ]] || \
    die "This installer requires ARM64."

[[ -f /etc/os-release ]] || die "OS information unavailable"

source /etc/os-release

log "Distribution: ${PRETTY_NAME:-Unknown}"

[[ "${VERSION_CODENAME:-}" == "trixie" ]] || \
    die "This alpha targets Debian 13 Trixie."

command -v apt-get >/dev/null || die "APT unavailable"
command -v systemctl >/dev/null || die "systemd unavailable"
[[ -d /run/systemd/system ]] || die "systemd is not running"

[[ "$TARGET_USER" =~ ^[a-z_][a-z0-9_-]*$ ]] || \
    die "Unsupported username"

[[ "$TARGET_USER" != "root" ]] || \
    die "Select a non-root user with --user"

id "$TARGET_USER" >/dev/null 2>&1 || \
    die "User does not exist: $TARGET_USER"

TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
TARGET_GROUP="$(id -gn "$TARGET_USER")"

[[ "$TARGET_HOME" =~ ^/home/[a-zA-Z0-9_-]+$ ]] || \
    die "Unsupported home directory"

[[ "$TARGET_GROUP" =~ ^[a-zA-Z0-9_-]+$ ]] || \
    die "Unsupported group name"

[[ -d "$TARGET_HOME" ]] || die "Home directory missing"

ENGINE="$TARGET_HOME/tv-yeelight-sync.py"
DASHBOARD="$TARGET_HOME/ambilight-dashboard"
CAMERA="$TARGET_HOME/mediamtx"

ENGINE_ENV="/etc/default/tv-yeelight-sync"
DASHBOARD_ENV="/etc/default/ambilight-dashboard"

SECRET_DIR="$TARGET_HOME/.config/ambilight-dashboard"
SECRET_FILE="$SECRET_DIR/restart-token"

echo
log "Installation plan"
echo "User:          $TARGET_USER"
echo "Group:         $TARGET_GROUP"
echo "Home:          $TARGET_HOME"
echo "Engine:        $ENGINE"
echo "Dashboard:     $DASHBOARD"
echo "MediaMTX:      $CAMERA"
echo "Engine config: $ENGINE_ENV"
echo "Dashboard env: $DASHBOARD_ENV"
echo

PACKAGES=(
    python3
    python3-opencv
    python3-numpy
    ffmpeg
    ca-certificates
    openssl
    curl
    sudo
)

log "Required packages: ${PACKAGES[*]}"

CONFLICTS=()

for path in     "$ENGINE"     "$DASHBOARD"     "$CAMERA"     "$ENGINE_ENV"     "$DASHBOARD_ENV"     "$SECRET_FILE"
do
    if [[ -e "$path" || -L "$path" ]]; then
        CONFLICTS+=("$path")
    fi
done

for service in     mediamtx.service     tv-yeelight-sync.service     ambilight-dashboard.service
do
    for directory in         /etc/systemd/system         /usr/lib/systemd/system         /lib/systemd/system         /run/systemd/system
    do
        path="$directory/$service"

        if [[ -e "$path" || -L "$path" ]]; then
            CONFLICTS+=("$path")
        fi
    done

    state="$(systemctl show "$service"         -p LoadState --value 2>/dev/null || true)"

    if [[ -n "$state" && "$state" != "not-found" ]]; then
        CONFLICTS+=("systemd: $service ($state)")
    fi
done

if (( ${#CONFLICTS[@]} > 0 )); then
    warn "Existing installation or conflicting files detected"

    for conflict in "${CONFLICTS[@]}"; do
        warn "$conflict"
    done

    if [[ "$MODE" == "install" ]]; then
        die "Fresh installation blocked. Existing system preserved."
    else
        warn "Actual installation would be blocked."
    fi
else
    ok "No installation conflicts detected"
fi

if [[ "$MODE" == "check" ]]; then
    for package in "${PACKAGES[@]}"; do
        if dpkg-query -W -f='${Status}' "$package" \
            2>/dev/null | grep -q 'install ok installed'; then
            ok "$package installed"
        else
            warn "$package not installed"
        fi
    done

    ok "Compatibility check completed"
    exit 0
fi

if [[ "$MODE" == "dry-run" ]]; then
    log "Would install APT dependencies"
    log "Would download and verify MediaMTX v1.21.3 if missing"
    log "Would install default camera configuration if missing"
    log "Would install missing application files"
    log "Would generate missing private configuration"
    log "Would generate Dashboard restart token"
    log "Would render systemd service templates"
    log "Would reload systemd configuration"
    log "Would leave services stopped or unchanged"
    ok "Dry run completed. No changes made."
    exit 0
fi

[[ "$EUID" -eq 0 ]] || \
    die "Installation requires sudo"

if [[ -n "$MEDIAMTX_BIN" ]]; then
    [[ -f "$MEDIAMTX_BIN" ]] || die "MediaMTX binary not found"
fi

if [[ -z "$MEDIAMTX_CONFIG" ]]; then
    MEDIAMTX_CONFIG="$ROOT/config/mediamtx.example.yml"
fi

[[ -f "$MEDIAMTX_CONFIG" ]] || die "Camera config not found"

TEMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TEMP_DIR"' EXIT

install_missing() {
    local source="$1"
    local destination="$2"
    local owner="$3"
    local group="$4"
    local permissions="$5"

    if [[ -e "$destination" || -L "$destination" ]]; then
        warn "Preserving existing: $destination"
        return 0
    fi

    install -o "$owner" -g "$group" \
        -m "$permissions" \
        "$source" "$destination"

    ok "Installed: $destination"
}

ensure_directory() {
    local directory="$1"
    local permissions="$2"

    if [[ ! -d "$directory" ]]; then
        install -d \
            -o "$TARGET_USER" \
            -g "$TARGET_GROUP" \
            -m "$permissions" \
            "$directory"
    fi
}

log "Installing system dependencies..."

apt-get update
apt-get install -y "${PACKAGES[@]}"

/usr/bin/python3 -c \
    'import cv2, numpy; print("OpenCV:", cv2.__version__); print("NumPy:", numpy.__version__)'

ok "Python dependencies verified"

if [[ ! -f "$CAMERA/mediamtx" && -z "$MEDIAMTX_BIN" ]]; then
    log "Downloading verified MediaMTX v1.21.3"

    bash "$ROOT/scripts/download-mediamtx.sh" \
        "$TEMP_DIR/mediamtx-download"

    MEDIAMTX_BIN="$TEMP_DIR/mediamtx-download/mediamtx"
fi

ensure_directory "$DASHBOARD" 0755
ensure_directory "$CAMERA" 0750
ensure_directory "$TARGET_HOME/.config" 0700
ensure_directory "$SECRET_DIR" 0700

log "Installing application files..."

install_missing \
    "$ROOT/tv-yeelight-sync.py" \
    "$ENGINE" \
    "$TARGET_USER" "$TARGET_GROUP" 0644

for file in server.py index.html README.txt ambilight_settings.py; do
    if [[ -f "$ROOT/ambilight-dashboard/$file" ]]; then
        install_missing \
            "$ROOT/ambilight-dashboard/$file" \
            "$DASHBOARD/$file" \
            "$TARGET_USER" "$TARGET_GROUP" 0644
    fi
done

if [[ ! -f "$CAMERA/mediamtx" ]]; then
    install_missing \
        "$MEDIAMTX_BIN" "$CAMERA/mediamtx" \
        "$TARGET_USER" "$TARGET_GROUP" 0755
fi

if [[ ! -f "$CAMERA/mediamtx.yml" ]]; then
    install_missing \
        "$MEDIAMTX_CONFIG" "$CAMERA/mediamtx.yml" \
        "$TARGET_USER" "$TARGET_GROUP" 0600
fi

log "Preparing private configuration..."

if [[ ! -e "$ENGINE_ENV" && ! -L "$ENGINE_ENV" ]]; then
    install -o root -g root -m 0600 \
        "$ROOT/config/.env.example" \
        "$ENGINE_ENV"

    warn "Edit $ENGINE_ENV before starting engine"
else
    ok "Existing engine configuration preserved"
fi

if [[ ! -e "$DASHBOARD_ENV" && ! -L "$DASHBOARD_ENV" ]]; then
    printf '%s\n' \
        "DASHBOARD_HOST=127.0.0.1" \
        "DASHBOARD_PORT=8080" \
        "DASHBOARD_SECRET_PATH=$SECRET_FILE" \
        > "$DASHBOARD_ENV"

    chmod 0600 "$DASHBOARD_ENV"
    ok "Dashboard configuration created"
else
    ok "Existing Dashboard configuration preserved"
fi

if [[ ! -e "$SECRET_FILE" && ! -L "$SECRET_FILE" ]]; then
    openssl rand -base64 32 > "$SECRET_FILE"
    chown "$TARGET_USER:$TARGET_GROUP" "$SECRET_FILE"
    chmod 0600 "$SECRET_FILE"

    ok "Dashboard token generated"
else
    ok "Existing Dashboard token preserved"
fi

log "Preparing systemd services..."

for service in \
    mediamtx.service \
    tv-yeelight-sync.service \
    ambilight-dashboard.service
do
    sed \
        -e "s|/home/pi|$TARGET_HOME|g" \
        -e "s|^User=pi$|User=$TARGET_USER|" \
        -e "s|^Group=pi$|Group=$TARGET_GROUP|" \
        "$ROOT/systemd/$service" \
        > "$TEMP_DIR/$service"

    if [[ "$service" == "ambilight-dashboard.service" ]]; then
        sed -i \
            '/^\[Service\]$/a EnvironmentFile=/etc/default/ambilight-dashboard' \
            "$TEMP_DIR/$service"
    fi

    install_missing \
        "$TEMP_DIR/$service" \
        "/etc/systemd/system/$service" \
        root root 0644
done

systemctl daemon-reload

ok "Systemd configuration prepared"

echo
echo "========================================"
echo "       INSTALLATION PREPARED"
echo "========================================"
echo
echo "Next steps:"
echo "  1. Review $ENGINE_ENV"
echo "  2. Review $CAMERA/mediamtx.yml"
echo "  3. Verify camera compatibility"
echo "  4. Start services manually after validation"
echo
echo "Dashboard defaults to localhost."
echo "Dashboard privileged restart setup is deferred."
echo "Existing files were not intentionally overwritten."
echo "No services were enabled or started."
echo
