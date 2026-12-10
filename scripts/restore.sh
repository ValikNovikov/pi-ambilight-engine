#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

VERSION="1.3.0"

usage() {
    echo "Pi Ambilight Engine - Restore Utility"
    echo "Version: $VERSION"
    echo
    echo "Usage:"
    echo "  bash scripts/restore.sh --check ARCHIVE"
    echo "  bash scripts/restore.sh --dry-run ARCHIVE"
    echo "  bash scripts/restore.sh --stage ARCHIVE"
    echo
    echo "No live system files are modified."
}

die() {
    echo "[ERROR] $*" >&2
    exit 1
}

if [[ "${1:-}" == "--help" ]]; then
    usage
    exit 0
fi

[[ $# -eq 2 ]] || {
    usage
    exit 1
}

MODE="$1"
ARCHIVE="$2"

case "$MODE" in
    --check|--dry-run|--stage) ;;
    *) die "Unknown mode: $MODE" ;;
esac

[[ "$(uname -s)" == "Linux" ]] ||
    die "Restore requires Linux"

[[ "$EUID" -ne 0 ]] ||
    die "Run without sudo"

[[ -f "$ARCHIVE" && -r "$ARCHIVE" ]] ||
    die "Archive not found or unreadable"

for cmd in gpg python3 sha256sum mktemp; do
    command -v "$cmd" >/dev/null ||
        die "Missing dependency: $cmd"
done

export GPG_TTY="$(tty)"

[[ -d /dev/shm && -w /dev/shm ]] ||
    die "Temporary RAM filesystem unavailable"

WORK_DIR="$(mktemp -d /dev/shm/ambilight-restore-XXXXXX)"
STAGE_DIR=""
SUCCESS=0

cleanup() {
    rm -rf -- "$WORK_DIR"

    if [[ "$SUCCESS" -ne 1 && -n "$STAGE_DIR" ]]; then
        rm -rf -- "$STAGE_DIR"
    fi
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

PLAIN="$WORK_DIR/backup.tar.gz"

echo "========================================"
echo "       PI AMBILIGHT ENGINE RESTORE"
echo "       Version $VERSION"
echo "========================================"
echo
echo "[INFO] Mode: $MODE"
echo "[INFO] Archive: $ARCHIVE"

echo
echo "===== SHA256 ====="
sha256sum "$ARCHIVE"

echo
echo "[INFO] Decrypting backup into temporary RAM storage"
echo "[INFO] Enter your backup passphrase"

gpg --pinentry-mode loopback \
    --no-symkey-cache \
    --output "$PLAIN" \
    --decrypt "$ARCHIVE"

echo "[ OK ] Decryption completed"

if [[ "$MODE" == "--stage" ]]; then
    STAGE_DIR="$(mktemp -d /dev/shm/ambilight-restore-test-XXXXXX)"
fi

python3 - "$PLAIN" "$MODE" "$STAGE_DIR" "$HOME" <<'PY'
import sys
import tarfile
import shutil
from pathlib import Path, PurePosixPath

archive, mode, stage, home = sys.argv[1:]
home = home.lstrip("/")

required = {
    f"{home}/tv-yeelight-sync.py",
    f"{home}/ambilight-dashboard/server.py",
    f"{home}/ambilight-dashboard/index.html",
    f"{home}/.config/ambilight-dashboard/restart-token",
    f"{home}/mediamtx/mediamtx",
    f"{home}/mediamtx/mediamtx.yml",
    "etc/default/tv-yeelight-sync",
    "etc/systemd/system/tv-yeelight-sync.service",
    "etc/systemd/system/ambilight-dashboard.service",
    "etc/systemd/system/mediamtx.service",
}

optional = {
    f"{home}/ambilight-dashboard/README.txt",
    f"{home}/ambilight-dashboard/ambilight_settings.py",
    f"{home}/.config/ambilight-dashboard/settings.json",
    f"{home}/mediamtx/LICENSE",
    f"{home}/mediamtx/auto.crt",
    f"{home}/mediamtx/auto.key",
    "etc/default/ambilight-dashboard",
    "etc/sudoers.d/90-ambilight-dashboard-restarts",
}

override_dirs = {
    "etc/systemd/system/ambilight-dashboard.service.d",
    "etc/systemd/system/tv-yeelight-sync.service.d",
    "etc/systemd/system/mediamtx.service.d",
}

seen = set()
files = set()
validated = []
total_size = 0

MAX_SIZE = 512 * 1024 * 1024
MAX_FILES = 256

def fail(message):
    raise SystemExit(f"[ERROR] {message}")

print()
print("[INFO] Validating archive structure")

with tarfile.open(archive, "r:gz") as tar:
    for member in tar:
        name = member.name.rstrip("/")
        path = PurePosixPath(name)

        if (
            not name
            or path.is_absolute()
            or ".." in path.parts
            or str(path) != name
        ):
            fail(f"Unsafe archive path: {name}")

        if name in seen:
            fail(f"Duplicate archive entry: {name}")

        seen.add(name)

        if len(seen) > MAX_FILES:
            fail("Too many archive entries")

        if member.isdir():
            if name not in override_dirs:
                fail(f"Unexpected directory: {name}")

            validated.append((member, name))
            continue

        if not member.isfile():
            fail(f"Unsupported file type: {name}")

        allowed_override = (
            str(path.parent) in override_dirs
            and path.suffix == ".conf"
        )

        if (
            name not in required
            and name not in optional
            and not allowed_override
        ):
            fail(f"Unexpected file: {name}")

        total_size += member.size

        if total_size > MAX_SIZE:
            fail("Archive exceeds allowed size")

        files.add(name)
        validated.append((member, name))

    missing = required - files

    if missing:
        for name in sorted(missing):
            print(f"[ERROR] Missing required file: {name}")
        sys.exit(1)

    print()
    print("===== ARCHIVE METADATA VALIDATION =====")

    target_user = Path("/" + home).name

    private_files = {
        f"{home}/.config/ambilight-dashboard/restart-token",
        f"{home}/.config/ambilight-dashboard/settings.json",
        f"{home}/mediamtx/auto.crt",
        f"{home}/mediamtx/auto.key",
        "etc/default/tv-yeelight-sync",
        "etc/default/ambilight-dashboard",
    }

    for member, name in validated:
        mode_bits = member.mode & 0o7777

        if name.startswith("etc/"):
            owner = "root"
            group = "root"

            if member.uid != 0 or member.gid != 0:
                fail(f"Invalid system ownership: {name}")
        else:
            owner = target_user
            group = target_user

        if member.uname != owner or member.gname != group:
            fail(f"Unexpected archive owner or group: {name}")

        if member.isdir():
            expected_mode = 0o755
        elif name in private_files:
            expected_mode = 0o600
        elif name == f"{home}/mediamtx/mediamtx":
            expected_mode = 0o755
        elif name == "etc/sudoers.d/90-ambilight-dashboard-restarts":
            expected_mode = 0o440
        else:
            expected_mode = 0o644

        if mode_bits != expected_mode:
            fail(
                f"Unexpected permissions: {name}: "
                f"{mode_bits:04o}, expected {expected_mode:04o}"
            )

        print(
            f"[ OK ] {mode_bits:04o} "
            f"{owner}:{group} /{name}"
        )

    print("[ OK ] Archive metadata validated")

    print("[ OK ] Required files present")
    print("[ OK ] Archive paths validated")
    print("[ OK ] No unsupported file types")
    print(f"[INFO] Files: {len(files)}")
    print(f"[INFO] Uncompressed size: {total_size / 1048576:.2f} MB")

    if mode in ("--dry-run", "--stage"):
        print()
        print("===== RESTORE PLAN =====")

        for member, name in validated:
            print(f"[PLAN] /{name}")

    if mode == "--stage":
        root = Path(stage).resolve()

        print()
        print("[INFO] Extracting into isolated directory")

        for member, name in validated:
            destination = root / name

            if member.isdir():
                destination.mkdir(
                    parents=True,
                    exist_ok=True,
                    mode=0o700
                )
                continue

            destination.parent.mkdir(
                parents=True,
                exist_ok=True,
                mode=0o700
            )

            source = tar.extractfile(member)

            if source is None:
                fail(f"Cannot read file: {name}")

            with source, destination.open("xb") as target:
                shutil.copyfileobj(source, target)

            if destination.stat().st_size != member.size:
                fail(f"Extracted file size mismatch: {name}")

            permission = 0o700 if member.mode & 0o100 else 0o600
            destination.chmod(permission)

        print("[ OK ] Isolated extraction completed")

print()
print("[ OK ] RESTORE VALIDATION PASSED")
PY

SUCCESS=1

echo

if [[ "$MODE" == "--stage" ]]; then
    echo "[ OK ] Test restore completed"
    echo "Stage directory: $STAGE_DIR"
    echo
    echo "WARNING: Stage contains decrypted private files."
    echo "Keep this directory private."
elif [[ "$MODE" == "--dry-run" ]]; then
    echo "[ OK ] Dry run completed"
else
    echo "[ OK ] Backup check completed"
fi

echo "[ OK ] No live system files modified"
