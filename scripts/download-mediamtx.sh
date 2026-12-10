#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

VERSION="v1.21.3"
ASSET="mediamtx_${VERSION}_linux_arm64.tar.gz"
BASE_URL="https://github.com/bluenviron/mediamtx/releases/download/${VERSION}"

DEST="${1:-}"

if [[ -z "$DEST" ]]; then
    echo "Usage: $0 DESTINATION_DIRECTORY"
    exit 1
fi

if [[ -e "$DEST" || -L "$DEST" ]]; then
    echo "Destination already exists: $DEST"
    exit 1
fi

TEMP="$(mktemp -d)"
trap 'rm -rf "$TEMP"' EXIT

echo "[INFO] Downloading MediaMTX $VERSION"

curl --fail --location --retry 3 --connect-timeout 10 --max-time 120 --retry-max-time 180 \
    "$BASE_URL/$ASSET" \
    -o "$TEMP/$ASSET"

curl --fail --location --retry 3 --connect-timeout 10 --max-time 120 --retry-max-time 180 \
    "$BASE_URL/checksums.sha256" \
    -o "$TEMP/checksums.sha256"

echo "[INFO] Verifying SHA-256"

python3 - "$TEMP" "$ASSET" <<'PY'
import hashlib
import pathlib
import sys

folder = pathlib.Path(sys.argv[1])
asset = sys.argv[2]

expected = None

for line in (folder / "checksums.sha256").read_text().splitlines():
    parts = line.split()
    if len(parts) == 2 and parts[1].lstrip("*") == asset:
        expected = parts[0].lower()
        break

if expected is None:
    raise SystemExit("Checksum not found")

actual = hashlib.sha256(
    (folder / asset).read_bytes()
).hexdigest()

if actual != expected:
    raise SystemExit("SHA-256 mismatch")

print("[ OK ] SHA-256 verified")
PY

mkdir "$TEMP/extracted"

tar -xzf "$TEMP/$ASSET" \
    -C "$TEMP/extracted" \
    mediamtx mediamtx.yml LICENSE

test -f "$TEMP/extracted/mediamtx"
test -f "$TEMP/extracted/mediamtx.yml"

mkdir -m 700 "$DEST"

cp "$TEMP/extracted/mediamtx" "$DEST/"
cp "$TEMP/extracted/mediamtx.yml" "$DEST/"
cp "$TEMP/extracted/LICENSE" "$DEST/"

chmod 755 "$DEST/mediamtx"
chmod 600 "$DEST/mediamtx.yml"

echo "[ OK ] MediaMTX $VERSION downloaded"
echo "[ OK ] Files saved to $DEST"
