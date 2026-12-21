#!/bin/bash
# wait_for_replug.sh - CSRUSBFixup diagnostic helper (no root needed)
#
# Waits until the CSR dongle (USB 0A12:0001) has been unplugged and plugged
# back in, i.e. it is present again under a new IORegistry entry ID. Then it
# waits for the device to settle and runs a command, by default the start-up
# replay. A wedged clone only recovers from a physical replug, so this lets the
# next test start as soon as the user has replugged it.
#
# usage: tools/wait_for_replug.sh [--timeout SECONDS] [command [args...]]
#        default command: tools/replay_bluetoothd_init.sh
# Exit status: the command's, or 2 on timeout.

set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
timeout=1800
if [ "${1:-}" = "--timeout" ]; then timeout="$2"; shift 2; fi
[ $# -gt 0 ] || set -- "$here/tools/replay_bluetoothd_init.sh"

mkdir -p "$here/build"
lock="$here/build/watcher.lock"
mkdir "$lock" 2>/dev/null || { echo "Watcher already locked ($lock)" >&2; exit 2; }
trap 'rmdir "$lock"' EXIT
trap 'exit 2' HUP INT TERM

# Require one matching controller with the tested USB revision. A transient
# ioreg failure must never look like a fresh replug of the same entry.
dongle_id() {
  ioreg -p IOUSB -w0 -l | awk '
    /^[ |]*\+-o /       { match($0, /id 0x[0-9a-f]+/); id = substr($0, RSTART + 3, RLENGTH - 3); v = ""; p = ""; b = ""; done = 0 }
    /"bcdDevice" = /    { b = $NF }
    /"idVendor" = /     { v = $NF }
    /"idProduct" = /    { p = $NF }
    (v == "2578" && p == "1" && b && !done) { seen++; if (b == "34961") match_id = id; done = 1 }
    END { if (seen > 1) exit 2; if (match_id) print match_id }'
}

before="$(dongle_id)" || { echo "Ambiguous USB devices"; exit 2; }
echo "$(date '+%H:%M:%S') dongle entry ID now: ${before:-<not present>}. Waiting up to ${timeout}s for a replug..."
deadline=$(( $(date +%s) + timeout ))
while :; do
  now="$(dongle_id)"
  if [ -n "$now" ] && [ "$now" != "$before" ]; then
    echo "$(date '+%H:%M:%S') dongle back as entry ID $now (was ${before:-<not present>}). Settling 5 s."
    sleep 5
    [ "$(dongle_id)" = "$now" ] || continue
    export CSRUSB_ENTRY_ID="$now"
    break
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "$(date '+%H:%M:%S') timed out: no replug seen."
    exit 2
  fi
  sleep 1
done
echo "$(date '+%H:%M:%S') running: $*"
"$@"
