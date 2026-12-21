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

set -u
here="$(cd "$(dirname "$0")/.." && pwd)"
timeout=1800
if [ "${1:-}" = "--timeout" ]; then timeout="$2"; shift 2; fi
[ $# -gt 0 ] || set -- "$here/tools/replay_bluetoothd_init.sh"

# Prints the IORegistry entry ID of the first USB device with VID 0x0A12 and
# PID 0x0001, or nothing. ioreg lists idProduct before idVendor.
dongle_id() {
  ioreg -p IOUSB -w0 -l | awk '
    /^[ |]*\+-o /       { match($0, /id 0x[0-9a-f]+/); id = substr($0, RSTART + 3, RLENGTH - 3); v = ""; p = ""; done = 0 }
    /"idVendor" = /     { v = $NF }
    /"idProduct" = /    { p = $NF }
    (v == "2578" && p == "1" && !done) { print id; done = 1; exit }'
}

before="$(dongle_id)"
echo "$(date '+%H:%M:%S') dongle entry ID now: ${before:-<not present>}. Waiting up to ${timeout}s for a replug..."
deadline=$(( $(date +%s) + timeout ))
seen_gone=0
while :; do
  now="$(dongle_id)"
  [ -z "$now" ] && seen_gone=1
  if [ -n "$now" ] && { [ "$now" != "$before" ] || [ "$seen_gone" = 1 ]; }; then
    echo "$(date '+%H:%M:%S') dongle back as entry ID $now (was ${before:-<not present>}). Settling 5 s."
    sleep 5
    break
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "$(date '+%H:%M:%S') timed out: no replug seen."
    exit 2
  fi
  sleep 1
done
echo "$(date '+%H:%M:%S') running: $*"
exec "$@"
