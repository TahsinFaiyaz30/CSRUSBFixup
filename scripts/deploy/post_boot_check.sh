#!/bin/bash
# post_boot_check.sh - collect what is needed to judge a test boot (no root needed).
# Writes test-results/raw/post-boot-<timestamp>.txt (git-ignored). Bluetooth
# addresses are masked to their first 3 bytes.
source "$(dirname "$0")/lib.sh"
out="$PROJECT/test-results/raw/post-boot-$(date +%Y%m%d-%H%M%S).txt"
mkdir -p "$(dirname "$out")"
mask() { sed -E 's/(([0-9A-Fa-f]{2}[:-]){3})([0-9A-Fa-f]{2}[:-]){2}[0-9A-Fa-f]{2}/\1xx:xx:xx/g'; }
{
  echo "## macOS"; sw_vers; echo "kernel $(uname -r)"
  echo; echo "## Bluetooth-related NVRAM"; nvram_snapshot
  echo; echo "## loaded kexts"; kmutil showloaded --list-only 2>/dev/null | grep -E "Lilu|BlueToolFixup|CSRUSBFixup|RestrictEvents" || true
  echo; echo "## CSRUSBFixup status (IORegistry)"
  ioreg -r -c CSRUSBFixup -l -w0 | grep -E '"csrusb-|"VersionInfo"' || echo "CSRUSBFixup not in IORegistry (not loaded?)"
  echo; echo "## kernel log: csrusb (this boot)"
  log show --last boot --style compact --predicate 'eventMessage CONTAINS[c] "csrusb"' 2>/dev/null | tail -80
  echo; echo "## bluetoothd log (this boot, filtered)"
  log show --last boot --style compact --predicate 'process == "bluetoothd"' 2>/dev/null | \
    grep -E -i "dongle|bm3_usb|timedout|timed out|Write_Sco|HCI expected|initCmd|HostFlowControl|InterruptPipeReadCB|Command chain|failed initialization|Configuring bluetooth device|THIRD_PARTY|ScoFlow|ignoring error|restart|HCI event timeout|Bluetooth error" | tail -250
  echo; echo "## bluetoothd restarts this boot"
  log show --last boot --style compact --predicate 'process == "launchd" AND eventMessage CONTAINS "com.apple.bluetoothd"' 2>/dev/null | tail -20
  echo; echo "## system_profiler SPBluetoothDataType"
  system_profiler SPBluetoothDataType 2>/dev/null
  echo; echo "## USB dongle"
  ioreg -p IOUSB -l -w0 | grep -E -A0 '"USB Product Name" = "BT DONGLE10"|"bcdDevice"|"locationID"' | head -6
} 2>&1 | mask > "$out"
echo "wrote $out"
grep -E '"csrusb-(enabled|routed|[a-z0-9-]+-patched)"' "$out" || true
grep -E -m5 "Address:|State:|Transport:|Chipset:" "$out" || true
