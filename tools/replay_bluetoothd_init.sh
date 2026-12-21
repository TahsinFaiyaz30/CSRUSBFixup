#!/bin/bash
# replay_bluetoothd_init.sh - CSRUSBFixup diagnostic (no root needed)
#
# Exercises a reconstruction of macOS 15.8.4 bluetoothd startup plus selected
# operating commands (representative parameters and order from disassembly, see
# docs/bluetoothd-analysis.md), using the spec-correct bmRequestType 0x20 that
# CSRUSBFixup enables. It stops at the first command the controller does not
# answer, because this clone then ignores everything until it is replugged.
#
# Left out on purpose:
#   * 0x0C2F Write Synchronous Flow Control Enable - never answered by this
#     clone (BTstack capture); gated by CSRUSBFixup, so bluetoothd does not send
#     it with the kext active. (0x0C2E, its Read counterpart, wedged the clone;
#     re-enumeration and suspend/resume did not recover it. bluetoothd never
#     sends 0x0C2E.)
#   * 0x0C31 Set Controller To Host Flow Control - never answered, and it wedges
#     this clone (test-results section 6). Gated by CSRUSBFixup site 5
#     (gate-0c31-init). Do not repeat the freeze experiment.
#   * 0x0C2A Write Num Broadcast Retransmissions - locked up the clone in
#     replay 3. Both the configuration and restoration paths are gated.
#   * 0x1009 Read BD_ADDR - proven working; avoids printing the address.
#   * commands that need a live connection handle.
# Suspects from Linux btusb's fake-CSR quirk list go LAST:
#   0x0C5B Write Default Erroneous Data Reporting, 0x0C0D Read Stored Link Key.
#
# usage: tools/replay_bluetoothd_init.sh
#
# Prerequisites: the dongle was unplugged and plugged back in since the last
# lock-up; bluetoothd is not using it (bluetoothHostControllerSwitchBehavior
# is "never", as now); BTstack is not running.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
probe="$here/build/csr_hci_probe"
if [ "$#" -gt 0 ] && { [ "$#" -ne 1 ] || [ "$1" != "--list" ]; }; then
  echo "usage: $0 [--list] (the standalone freeze test has been retired)" >&2
  exit 2
fi

steps=(
  # --- controller init (0x100143be5 .. 0x100145612) ---
  20:reset
  20:version
  20:op1002                       # Read Local Supported Commands      (proven)
  20:op1003                       # Read Local Supported Features      (proven)
  20:op1004-01                    # Read Local Extended Features p1
  20:op2003                       # LE Read Local Supported Features
  20:op0c01-ffffffffffffbf3d      # Set Event Mask                     (proven opcode)
  20:op2001-1f00000000000000      # LE Set Event Mask                  (proven)
  20:op0c56-01                    # Write Simple Pairing Mode          (proven)
  20:op0c6d-0100                  # Write LE Host Supported            (proven)
  20:op201c                       # LE Read Supported States
  20:op200f                       # LE Read Filter Accept List Size    (proven)
  20:op1005                       # Read Buffer Size                   (proven)
  20:op0c33-a7023008001000        # Host Buffer Size (679/48/8/16)
  #   (0x0C31 Set Controller To Host Flow Control: gated by CSRUSBFixup)
  # --- configuration chain (0x10013xxxx / 0x10015exxx) ---
  20:op0c24-0c0104                # Write Class of Device              (proven)
  20:op0c0a-00                    # Write PIN Type
  20:op0c16-401f                  # Write Connection Accept Timeout
  20:op0c18-0020                  # Write Page Timeout                 (proven)
  20:op0c1a-00                    # Write Scan Enable                  (proven)
  20:op0c1c-00081200              # Write Page Scan Activity
  20:op0c1e-00101200              # Write Inquiry Scan Activity
  20:op0c26-6000                  # Write Voice Setting
  # (0x0C2A gated, see analysis §3c)
  20:op0c2c-00                    # Write Hold Mode Activity
  #   (0x0C2F Write Synchronous Flow Control Enable: gated by CSRUSBFixup)
  20:op0c43-01                    # Write Inquiry Scan Type
  20:op0c45-02                    # Write Inquiry Mode                 (proven)
  20:op0c47-01                    # Write Page Scan Type
  20:op0c49-01                    # Write AFH Channel Assessment Mode
  20:op080f-0f00                  # Write Default Link Policy Settings (proven)
  20:op0c3f-ffffffffffffffffff7f  # Set AFH Host Channel Classification
  20:op0c59-00                    # Write Inquiry Response Tx Power Level
  20:op0c3a-01338b9e              # Write Current IAC LAP (GIAC)
  20:op0c19                       # Read Scan Enable
  # --- LE operation ---
  20:op2007                       # LE Read Advertising Channel Tx Power
  20:op2005-5544332211c0          # LE Set Random Address (static, test value)
  20:op2009-0000000000000000000000000000000000000000000000000000000000000000  # LE Set Scan Response Data
  20:op200b-01100010000000        # LE Set Scan Parameters             (proven)
  20:op200c-0100                  # LE Set Scan Enable (on)
  20:op200c-0000                  # LE Set Scan Enable (off)
  20:op2010                       # LE Clear Filter Accept List
  20:op200e                       # LE Create Connection Cancel (expect "Command Disallowed")
  # --- suspects (Linux btusb fake-CSR quirks), last ---
  20:op0c5b-00                    # Write Default Erroneous Data Reporting
  20:version
  20:op0c0d-00000000000001        # Read Stored Link Key (all) - contents redacted
  20:version
  20:reset
)

if [ "${1:-}" = --list ]; then printf '%s\n' "${steps[@]}"; exit 0; fi
umask 077
mkdir -p "$here/build" "$here/test-results/raw"
# Only one replay in this checkout. The probe also requires exclusive device
# and interface opens. Never seize a controller from another driver.
lock="$here/build/replay.lock"
mkdir "$lock" 2>/dev/null || { echo "Replay already locked ($lock)" >&2; exit 2; }
trap 'rmdir "$lock"' EXIT
if [ "$(nvram bluetoothHostControllerSwitchBehavior 2>/dev/null | cut -f2-)" != never ]; then
  echo "Refusing to probe without the external controller switch set to never." >&2
  exit 2
fi
if pgrep -x csr_hci_probe >/dev/null || pgrep -f '/btstack/port/libusb/' >/dev/null; then
  echo "Another Bluetooth probe may be running. Stopping." >&2
  exit 2
fi
if [ ! -x "$probe" ] || [ "$here/tools/csr_hci_probe.c" -nt "$probe" ]; then
  clang -Wall -O2 -o "$probe" "$here/tools/csr_hci_probe.c" -framework IOKit -framework CoreFoundation
fi
out="$here/test-results/raw/replay-$(date +%Y%m%d-%H%M%S)-$$.txt"
seq="$(IFS=,; echo "${steps[*]}")"
echo "Replaying ${#steps[@]} steps; log: $out"
if ! "$probe" --replay --seq "$seq" 2>&1 | tee "$out"; then
  echo "RESULT: incomplete. Inspect the last step or USB error before retrying." >&2
  exit 1
fi
count=${#steps[@]}
if ! grep -Fxq "SUMMARY: bmRequestType 0x21 succeeded 0/0, 0x20 succeeded $count/$count" "$out"; then
  echo "RESULT: incomplete or unexpected step count." >&2
  exit 1
fi
echo "RESULT: all $count replay steps returned the expected completions. Native boot still untested."
