#!/bin/bash
# Read-only collection for the native trial. No raw USB/HCI access or sudo.
set -euo pipefail
umask 077
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != --snapshot ) ]]; then
  echo "Usage: $0 [--snapshot]" >&2
  exit 2
fi
snapshot="${1:-}"
project="$(cd "$(dirname "$0")/../.." && pwd)"
out="$project/test-results/raw/post-boot-$(date +%Y%m%d-%H%M%S)-$$.txt"
mkdir -p "$(dirname "$out")"
mask() {
  LC_ALL=C sed -E 's/([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}/[address]/g; s/(^|[^0-9A-Fa-f])[0-9A-Fa-f]{12}([^0-9A-Fa-f]|$)/\1[address]\2/g'
}
start="$(sysctl -n kern.boottime | sed -nE 's/^.*sec = ([0-9]+), usec = .*/\1/p')"
if [[ ! "$start" =~ ^[0-9]+$ ]]; then echo 'Cannot determine boot time' >&2; exit 1; fi
boot_logs() {
  /usr/bin/log show --start "@$start" --style compact --predicate "$1" --info --no-pager 2>/dev/null ||
    echo "WARNING log unavailable"
}
usb_ownership() {
  # A stale device client can outlive both interface clients after USB loss.
  # Report counts only. Do not open the controller or collect device addresses.
  ioreg -r -n 'BT DONGLE10' -w0 -d 4 | LC_ALL=C awk '
    /[+]\-o BT DONGLE10@.*<class IOUSBHostDevice,/ { devices++ }
    /[+]\-o bluetoothd .*<class AppleUSBHostInterfaceUserClient,/ { interfaces++ }
    END { printf "USB host devices %d, bluetoothd interface clients %d\n", devices, interfaces }
  ' || echo "USB ownership unavailable"
}
{
  echo "## macOS"; sw_vers; uname -r; echo "Boot time $(date -r "$start")"
  echo "Boot epoch $start"
  echo "Capture epoch $(date +%s)"
  echo "## Bluetooth boot options"
  args="$(nvram boot-args 2>/dev/null | cut -f2- || true)"
  for arg in -btlfxcsrusb -csrusboff -csrusbnogate -csrusbnolekeep -csrusbnoscanidle -csrusbnostart -liluoff -btlfxoff; do
    case " $args " in *" $arg "*) echo "$arg present" ;; *) echo "$arg absent" ;; esac
  done
  for var in bluetoothHostControllerSwitchBehavior bluetoothExternalDongleFailed; do
    nvram "$var" 2>/dev/null || echo "$var unset or unreadable"
  done
  echo "## Loaded kexts"
  kmutil showloaded --list-only 2>/dev/null | awk '/Lilu|BlueToolFixup|CSRUSBFixup|RestrictEvents/ {print $6,$7}' || echo "kext list unavailable"
  echo "## Plugin registry"
  ioreg -r -c CSRUSBFixup -l -w0 | grep -E '"csrusb-|"VersionInfo"' || echo "CSRUSBFixup absent from IORegistry"
  echo "## USB attachment"
  ioreg -p IOUSB -r -n 'BT DONGLE10' -l -w0 | grep -E 'BT DONGLE10@|"(bcdDevice|locationID|idVendor|idProduct)"' || echo "BT DONGLE10 absent"
  echo "bluetoothd PID $(pgrep -x bluetoothd || echo unavailable)"
  usb_ownership
  echo "## Controller reported by macOS"
  system_profiler SPBluetoothDataType -json -timeout 10 2>/dev/null | /usr/bin/python3 -I -c '
import json, re, sys
groups = json.load(sys.stdin).get("SPBluetoothDataType", [])
for group in groups:
    if "controller_properties" not in group:
        continue
    c = group["controller_properties"]
    for k in ("state", "transport", "vendorID", "chipset", "firmwareVersion"):
        print(k, c.get("controller_" + k, "unavailable"))
    addr = str(c.get("controller_address") or "").replace(":", "").replace("-", "")
    valid = re.fullmatch(r"[0-9A-Fa-f]{12}", addr) and addr.upper() not in ("000000000000", "FFFFFFFFFFFF")
    print("address", "present" if valid else "missing or invalid")
if any("controller_properties" in g for g in groups):
    connected = [item for g in groups for item in (g.get("device_connected") or [])]
    print("connected devices", len(connected))
    for label, name in (("speaker", "JBL Charge 5"), ("mouse", "MX Master 4")):
        print("trial", label, "listed" if any(name in item for item in connected) else "unlisted")
else:
    print("controller properties unavailable")
' || echo "Profiler unavailable"
  if [[ "$snapshot" == --snapshot ]]; then
    echo "Snapshot only, skipped unified logs"
    exit 0
  fi
  echo "## Kernel log"
  boot_logs 'process == "kernel" AND (eventMessage CONTAINS[c] "csrusb" OR eventMessage CONTAINS "BT DONGLE10")' | tail -100
  echo "## bluetoothd initialization and transport"
  # Retain the start of initialization as well as the most recent failures.
  boot_logs 'process == "bluetoothd"' |
    LC_ALL=C awk '{
      if (tolower($0) ~ /warning log|seteventmask|supported mask|extended features|local supported features|oi_hcicmd|0x0c63|hci initialization|dongle|bm3_usb|timed ?out|write_sco|hci expected|initcmd|hostflowcontrol|interruptpipereadcb|command chain|failed initialization|configuring bluetooth device|third_party|scoflow|ignoring error|restart|hci event timeout|bluetooth error|random.?addr|rotat.*addr|addr.*rotat|bulk.*(read|stall|timeout)|acl.*(stall|timeout|read error)|0x0c2a|0x0c2c|0x0c2f|0x0c31|0x2005|stack initialization complete|le_initmultipleadvertising|lebroadcaster.mm::stackdidstart|already initializing|advertising state change/) {
        if (++n <= 150) print; else recent[n%200]=$0
      }
    } END {
      if (n>350) print "Earlier matching lines omitted",n-350
      for(i=(n>350?n-199:151);i<=n;i++) print recent[i%200]
    }'
  echo "## bluetoothd launch events"
  boot_logs 'process == "launchd" AND eventMessage CONTAINS "com.apple.bluetoothd"' | tail -20
} 2>&1 | mask > "$out"
echo "Wrote $out"
sed '/^## Kernel log/,$d' "$out" | grep -E 'CSRUSBFixup|^(Boot|Capture) epoch |^trial (mouse|speaker) |^-btlfxcsrusb|^bluetooth|^BT DONGLE10|^\+-o BT|^address |^state |^transport |^chipset |^USB host devices|^connected devices|unavailable$|^Snapshot only|"csrusb-(kernel-match|enabled|gates-enabled|routed|[a-z0-9-]+-(patched|refused|already))"' || true
grep '^WARNING log' "$out" || true
