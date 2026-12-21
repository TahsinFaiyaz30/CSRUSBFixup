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
#   * 0x200E cancel: bluetoothd requires an initiation in progress (§3f).
#   * commands that need a live connection handle.
#   * 0x0C5B and 0x0C0D: the observed third-party USB chipset and disabled
#     controller key loading bypass these Apple startup steps (analysis §4).
#     Neither command has a kext patch. Do not force these risky tests.
#
# usage: tools/replay_bluetoothd_init.sh
#
# Prerequisites: the dongle was unplugged and plugged back in since the last
# lock-up; bluetoothd is not using it (bluetoothHostControllerSwitchBehavior
# is "never", as now); BTstack is not running.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
probe="$here/build/csr_hci_probe"
mode=replay
opts=(--replay)
case "${1:-}" in
  --radio|--discover) mode="${1#--}"; opts+=(--radio); shift ;;
esac
if [ "$#" -gt 0 ] && { [ "$#" -ne 1 ] || [ "$1" != "--list" ]; }; then
  echo "usage: $0 [--discover|--radio] [--list] (the standalone freeze test has been retired)" >&2
  exit 2
fi

steps=(
  # --- controller init (0x100143be5 .. 0x100145612) ---
  20:reset
  20:version
  20:op1002                       # Read Local Supported Commands      (proven)
  20:op1009                       # Read BD_ADDR, result redacted
  20:op1003                       # Read Local Supported Features      (proven)
  20:op1004-01                    # Read Local Extended Features p1
  20:op2003                       # LE Read Local Supported Features
  20:op0c01-ffffffffffffff3f      # Set Event Mask                     (proven opcode)
  20:op2001-1f00000000000000      # LE Set Event Mask                  (proven)
  20:op0c56-01                    # Write Simple Pairing Mode          (proven)
  20:op0c6d-0101                  # Write LE Host Supported            (proven)
  20:op201c                       # LE Read Supported States
  20:op200f                       # LE Read Filter Accept List Size    (proven)
  20:op1005                       # Read Buffer Size                   (proven)
  20:op0c33-ab02ff01000100        # Host Buffer Size (683/255/1/1), §4
  #   (0x0C31 Set Controller To Host Flow Control: gated by CSRUSBFixup)
  # --- configuration chain (0x10013xxxx / 0x10015exxx) ---
  20:op0c24-0c0104                # Write Class of Device              (proven)
  20:op0c0a-00                    # Write PIN Type
  20:op080f-0500                  # Write Default Link Policy Settings
  20:op0c16-401f                  # Write Connection Accept Timeout
  20:op0c18-0020                  # Write Page Timeout                 (proven)
  20:op0c1a-00                    # Write Scan Enable                  (proven)
  20:op0c1c-00081200              # Write Page Scan Activity
  20:op0c1e-00081200              # Write Inquiry Scan Activity
  20:op0c26-6000                  # Write Voice Setting
  # (0x0C2A gated, see analysis §3c)
  20:op0c2c-00                    # Write Hold Mode Activity
  #   (0x0C2F Write Synchronous Flow Control Enable: gated by CSRUSBFixup)
  20:op0c43-01                    # Write Inquiry Scan Type
  20:op0c45-02                    # Write Inquiry Mode                 (proven)
  20:op0c47-01                    # Write Page Scan Type
  20:op0c49-01                    # Write AFH Channel Assessment Mode
  20:op0c3f-ffffffffffffffffff7f  # Set AFH Host Channel Classification
  20:op0c59-00                    # Write Inquiry Response Tx Power Level
  20:op0c3a-01338b9e              # Write Current IAC LAP (GIAC)
  20:op0c19                       # Read Scan Enable
  # --- LE operation ---
  20:op2007                       # LE Read Advertising Channel Tx Power
  20:op2005-554433221120          # LE Set Random Address (NRPA test vector, see §3e)
  20:op2009-0000000000000000000000000000000000000000000000000000000000000000  # LE Set Scan Response Data
  20:op200b-00100010000100        # LE Set Scan Parameters (passive, random address)
  20:op200c-0100                  # LE Set Scan Enable (on)
  20:op200c-0000                  # LE Set Scan Enable (off)
  20:op2010                       # LE Clear Filter Accept List
  # A single health check replaces the two checks surrounding the two
  # conditional steps that the observed third-party USB path does not take.
  20:version
  20:reset
)

if [ "$mode" != replay ]; then
  # Sequential, connectionless tests. No scan requests, peer logging or pairing.
  steps=(
    20:reset 20:version 20:op0c01-ffffffffffffff3f 20:op0c6d-0101 20:op2001-1f00000000000000
    20:private 20:op200b-00100010000100 20:op200c-0100 20:op200c-0000  # 10 s passive scan
    20:op0c45-02 20:op0401-338b9e0500                                # 6.4 s GIAC
  )
  if [ "$mode" = radio ]; then
    steps+=(
    20:op2006-a000a0000301000000000000000700                        # 100 ms, ADV_NONCONN_IND
    20:op2008-0000000000000000000000000000000000000000000000000000000000000000
    20:op200a-01 20:op200a-00                                       # 2 s, empty data
    )
  fi
  steps+=(20:version 20:reset)
fi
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
out="$here/test-results/raw/$mode-$(date +%Y%m%d-%H%M%S)-$$.txt"
seq="$(IFS=,; echo "${steps[*]}")"
echo "Replaying ${#steps[@]} steps; log: $out"
if ! "$probe" "${opts[@]}" --seq "$seq" 2>&1 | tee "$out"; then
  echo "RESULT: incomplete. Inspect the last step or USB error before retrying." >&2
  exit 1
fi
count=${#steps[@]}
if ! grep -Fxq "SUMMARY: replay completions accepted $count/$count" "$out"; then
  echo "RESULT: incomplete or unexpected step count." >&2
  exit 1
fi
echo "RESULT: $count/$count accepted completions, including any explicitly tolerated status below."
grep 'expected nonzero status' "$out" || true
echo "Native boot and over-the-air transmission require independent verification."
