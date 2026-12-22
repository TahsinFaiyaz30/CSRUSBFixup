#!/bin/sh
# Start every LE auto-connection at Apple's slow connection scan timing
# (window 0x30, interval 0x1E0: 30 ms every 300 ms) instead of the fast
# 0x30/0x30 phase. With 0.3.2 the pending connection is no longer
# cancelled, and at 100% duty this clone starves Classic links (JBL
# supervision timeout, page timeouts; results section 44).
# Uses Apple's own debug keys (analysis section 23). Keeps HCITraces.
#   sudo tools/connscan_slow.sh          write the keys, restart bluetoothd
#   sudo tools/connscan_slow.sh --remove delete them, restart bluetoothd
set -eu
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
owner=${SUDO_USER:?run through sudo from the owner account}
project=$(cd "$(dirname "$0")/.." && pwd)
plist=/Library/Preferences/com.apple.MobileBluetooth.debug
umask 077
[ -d "$project/test-results/raw" ] || { echo "Create test-results/raw as your normal user first" >&2; exit 1; }
backup="$project/test-results/raw/debug-plist-$(date +%Y%m%d-%H%M%S).plist"
[ -f "$plist.plist" ] && cp -p "$plist.plist" "$backup" && chown "$owner" "$backup" && echo "backup $backup"
if [ "${1:-}" = "--remove" ]; then
    defaults delete "$plist" LE 2>/dev/null || true
else
    [ $# -eq 0 ] || { echo "usage: $0 [--remove]" >&2; exit 2; }
    defaults write "$plist" LE -dict IsConnectionScanOverriden -bool true \
        ConnectionScanInterval -int 480 ConnectionScanWindow -int 48
fi
defaults read "$plist"
echo "$(date +%T) restarting bluetoothd; move and click the MX now"
killall bluetoothd || true
sleep 8
echo "$(date +%T) bluetoothd pid $(pgrep -x bluetoothd || echo none)"
