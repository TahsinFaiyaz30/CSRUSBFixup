#!/bin/sh
# Copy bluetoothd's HCI file traces into a private, Git-ignored folder.
# The traces live in root's own Library and can contain link keys,
# long-term keys, addresses and names. Never upload or commit them.
# Reads the trace directory only. Run as: sudo tools/copy_hci_trace.sh
set -eu
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
owner=${SUDO_USER:?run through sudo from the owner account}
project=$(cd "$(dirname "$0")/.." && pwd)
src=/var/root/Library/Logs/Bluetooth
umask 077
dest="$project/test-results/raw/hci-$(date +%Y%m%d-%H%M%S)"
mkdir "$dest"
ls -la "$src" > "$dest/listing.txt" 2>&1 || true
for f in "$src"/bluetoothd-hci-*.pklg; do
    [ -f "$f" ] && cp -p "$f" "$dest/"
done
chmod 600 "$dest"/*
chown -R "$owner" "$dest"
echo "$dest"
