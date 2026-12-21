#!/bin/sh
# post_cancel_trial.sh - what does the clone need after LE Create Connection
# Cancel before it accepts a new LE Create Connection? (analysis §23)
#
# Run as: sudo tools/post_cancel_trial.sh [round1|round2]
# round1 (default): delays and first candidates. round2: lighter clears.
#
# 1. Records the two Bluetooth NVRAM values and refuses unless they are
#    switch "always%00" and failed flag "%00".
# 2. Sets the switch to "never" and restarts bluetoothd so it releases
#    the dongle. Waits until no process owns the HCI interfaces.
# 3. Runs csr_hci_probe as the owner (not root) with standard LE commands
#    only: Reset, event masks, LE host support, filter list with one fresh
#    random static address of no real device, Create Connection, Cancel and
#    the candidate commands below. No pairing and no peer data. The probe
#    echoes each command, including that random address of no device.
# 4. Always restores the switch to its recorded value and restarts
#    bluetoothd, even when a step fails, then waits for it to own the
#    dongle again and prints both NVRAM values.
# Never clears the failed flag. If it reads %01 afterwards, stop and
# report: a reboot with the pendrive EFI deletes it (install.md).
set -u
[ "$(id -u)" = 0 ] || { echo "run with sudo" >&2; exit 1; }
owner=${SUDO_USER:?run through sudo from the owner account}
round=${1:-round1}
case "$round" in round1|round2) ;; *) echo "usage: $0 [round1|round2]" >&2; exit 2 ;; esac
here=$(cd "$(dirname "$0")/.." && pwd)
probe="$here/build/csr_hci_probe"
umask 077
stamp=$(date +%Y%m%d-%H%M%S)
out="$here/test-results/raw/post-cancel-$round-$stamp.txt"
: > "$out"; chown "$owner" "$out"
log() { echo "$(date +%T) $*" | tee -a "$out"; }

switch=$(nvram bluetoothHostControllerSwitchBehavior 2>/dev/null | cut -f2-)
failed=$(nvram bluetoothExternalDongleFailed 2>/dev/null | cut -f2-)
log "before: switch=$switch failed=$failed"
[ "$switch" = "always%00" ] && [ "$failed" = "%00" ] || { log "unexpected NVRAM state, nothing changed"; exit 1; }
if pgrep -x csr_hci_probe >/dev/null || pgrep -f '/btstack/port/libusb/' >/dev/null; then
    log "another probe is running, nothing changed"; exit 1
fi
if [ ! -x "$probe" ] || [ "$here/tools/csr_hci_probe.c" -nt "$probe" ]; then
    sudo -u "$owner" clang -Wall -Wextra -O2 -o "$probe" "$here/tools/csr_hci_probe.c" \
        -framework IOKit -framework CoreFoundation || { log "build failed, nothing changed"; exit 1; }
fi

owners() {  # every process holding an interface of the 0A12:0001 dongle (read-only)
    /usr/sbin/ioreg -r -c IOUSBHostDevice -d 3 -l -a -w0 | /usr/bin/python3 -I -c '
import plistlib, sys
data = sys.stdin.buffer.read()
held = set()
for d in (plistlib.loads(data) if data.strip() else []):
    if (d.get("idVendor"), d.get("idProduct")) != (0x0A12, 1):
        continue
    for i in d.get("IORegistryEntryChildren", []):
        for c in i.get("IORegistryEntryChildren", []):
            if c.get("IOObjectClass") == "AppleUSBHostInterfaceUserClient":
                held.add(c.get("IOUserClientCreator", "?").replace(" ", ""))
print(" ".join(sorted(held)))'
}

restore() {
    trap - EXIT INT TERM
    log "restoring switch to always%00"
    nvram bluetoothHostControllerSwitchBehavior=always%00
    p=$(pgrep -x bluetoothd) && kill -TERM "$p"
    i=0
    while [ $i -lt 30 ]; do
        sleep 2; i=$((i + 1))
        o=$(owners)
        [ -n "$o" ] && break
    done
    log "after: switch=$(nvram bluetoothHostControllerSwitchBehavior | cut -f2-) failed=$(nvram bluetoothExternalDongleFailed | cut -f2-) owners=${o:-none}"
}
trap restore EXIT INT TERM

log "releasing the dongle: switch never, restarting bluetoothd"
nvram bluetoothHostControllerSwitchBehavior=never
p=$(pgrep -x bluetoothd) && kill -TERM "$p"
i=0
while [ $i -lt 15 ]; do
    sleep 2; i=$((i + 1))
    o=$(owners)
    [ -z "$o" ] && [ $i -ge 3 ] && break
done
if [ -n "$o" ]; then log "dongle still owned by $o, probe not run"; exit 1; fi
log "dongle free"

# Fresh random static address (top bits 11) of no real device.
dummy=$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')
last=$(printf '%02x' $(( 0x${dummy#??????????} | 0xC0 )))
dummy=${dummy%??}$last
setup="20:reset@3,20:op0c01-ffffffffffffff3f,20:op2001-1f00000000000000,20:op0c6d-0101,20:op2010,20:op2011-01$dummy"
cc="20:op200d-30003000010000000000000000080018000000480002000c00@2"
direct="20:op200d-3000300000 01${dummy}00080018000000480002000c00@2"
direct=$(echo "$direct" | tr -d ' ')
cancel="20:op200e@2"

run() {  # name, sequence
    log "block $1"
    sudo -u "$owner" "$probe" --gap-ms 5 --seq "$2" 2>&1 | tee -a "$out"
}
if [ "$round" = round2 ]; then
    # Does anything lighter than Reset clear the refusal? Each block starts
    # from Reset, reproduces it, sends candidates, retries, and cleans up.
    scanp="20:op200b-00300030000000"
    run D1-le-host-toggle "$setup,$cc,pause1000,$cancel,$cc,20:op0c6d-0000,20:op0c6d-0101,$cc,$cancel"
    run D2-scan-cycle "$setup,$cc,pause1000,$cancel,$cc,$scanp,20:op200c-0100,pause500,20:op200c-0000,$cc,$cancel"
    run D3-adv-off "$setup,$cc,pause1000,$cancel,$cc,20:op200a-00,$cc,$cancel"
    run D4-masks "$setup,$cc,pause1000,$cancel,$cc,20:op0c01-ffffffffffffff3f,20:op2001-1f00000000000000,$cc,$cancel"
    run D5-reads "$setup,$cc,pause1000,$cancel,$cc,20:op201c,20:op2002,20:op2003,20:op200f,$cc,$cancel"
    run E-reset "$setup,$cc,pause1000,$cancel,20:reset@3,20:reset@3"
    log "probe finished"
    exit 0
fi
# A: reproduce, then the same command after growing idle times.
run A "$setup,$cc,pause1000,$cancel,$cc,pause100,$cc,pause250,$cc,pause500,$cc,pause1000,$cc,pause2000,$cc,pause5000,$cc,$cancel"
# B: one candidate command between the cancel and the next attempt.
run B1-scan-off "$setup,$cc,pause1000,$cancel,20:op200c-0000,$cc,$cancel"
run B2-list-readd "$setup,$cc,pause1000,$cancel,20:op2010,20:op2011-01$dummy,$cc,$cancel"
run B3-second-cancel "$setup,$cc,pause1000,$cancel,$cancel,$cc,$cancel"
run B4-direct "$setup,$cc,pause1000,$cancel,$direct,$cancel"
run C-reset "$setup,$cc,pause1000,$cancel,20:reset@3,20:op0c01-ffffffffffffff3f,20:op2001-1f00000000000000,20:op0c6d-0101,20:op2010,20:op2011-01$dummy,$cc,$cancel,20:reset@3"
log "probe finished"
exit 0
