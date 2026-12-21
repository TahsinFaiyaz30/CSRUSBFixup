#!/usr/bin/env python3
"""24H326 single-advertiser trial. Preserve the exact §54 scan and trace settings."""
import argparse
import datetime
import os
from pathlib import Path
import plistlib
import subprocess
import sys

DOMAIN = "/Library/Preferences/com.apple.MobileBluetooth.debug"
RAW = Path(__file__).resolve().parents[1] / "test-results/raw"
SLOW = {"IsConnectionScanOverriden": True, "ConnectionScanInterval": 480,
        "ConnectionScanWindow": 48}
KEY = "SupportsMultipleAdvertising"


def require(ok, what):
    if not ok:
        raise ValueError(what)


def read(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, timeout=12).stdout


def expected(single):
    return {"HCITraces": {"HCIFileTraces": True}, "LE": {**SLOW, **({KEY: False} if single else {})}}


def verify(data, single):
    # plistlib distinguishes integer 1 from boolean True on serialization.
    require(plistlib.dumps(plistlib.loads(data)) == plistlib.dumps(expected(single)),
            "unexpected debug preferences or trial already in requested state")


def current(domain):
    return read("/usr/bin/defaults", "export", domain, "-")


def change(domain, single):
    verify(current(domain), not single)
    if single:
        args = ["-dict-add", KEY, "-bool", "NO"]
    else:
        # Only the exact dictionary from enable is accepted above.
        args = ["-dict", "IsConnectionScanOverriden", "-bool", "YES",
                "ConnectionScanInterval", "-int", "480", "ConnectionScanWindow", "-int", "48"]
    read("/usr/bin/defaults", "write", domain, "LE", *args)
    verify(current(domain), single)


def guard(pid):
    require(read("/usr/bin/sw_vers", "-buildVersion").strip() == b"24H326", "unexpected build")
    require(pid > 1 and read("/usr/bin/pgrep", "-x", "bluetoothd").split() == [str(pid).encode()],
            "daemon changed")
    flag = "bluetoothExternalDongleFailed"
    require(plistlib.loads(read("/usr/sbin/nvram", "-x", flag)) == {flag: b"\0"}, "failed flag")
    owners = read("/usr/sbin/ioreg", "-r", "-n", "BT DONGLE10", "-d", "4", "-l", "-a", "-w0")
    devices = [d for d in plistlib.loads(owners) if d.get("IOObjectClass") == "IOUSBHostDevice"]
    require(len(devices) == 1 and tuple(devices[0].get(k) for k in
            ("idVendor", "idProduct", "bcdDevice")) == (0xa12, 1, 0x8891), "unexpected USB device")
    clients = [(i.get("bInterfaceNumber"), c.get("IOUserClientCreator"))
               for i in devices[0].get("IORegistryEntryChildren", [])
               for c in i.get("IORegistryEntryChildren", [])
               if c.get("IOObjectClass") == "AppleUSBHostInterfaceUserClient"]
    require(len(clients) == 2 and set(clients) == {(i, f"pid {pid}, bluetoothd") for i in (0, 1)},
            "unexpected USB owners")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "enable", "restore"))
    parser.add_argument("pid", type=int)
    args = parser.parse_args()
    guard(args.pid)
    before = current(DOMAIN)
    verify(before, args.action == "restore")
    if args.action == "check":
        print("Baseline matches. No changes.")
        return
    require(os.geteuid() == 0 and int(os.environ.get("SUDO_UID", "0")) > 0, "run via sudo")
    os.umask(0o077)
    path = RAW / ("single-before-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + ".plist")
    with path.open("xb") as out:
        out.write(before)
        out.flush()
        os.fsync(out.fileno())
        os.fchown(out.fileno(), int(os.environ["SUDO_UID"]), -1)
    require(path.read_bytes() == before, "backup readback failed")
    print("Verified private backup", path.name, flush=True)
    guard(args.pid)
    change(DOMAIN, args.action == "enable")
    print("Preferences verified, 480/48 and tracing preserved.", flush=True)
    guard(args.pid)
    read("/bin/kill", "-TERM", str(args.pid))
    print("Requested one daemon restart. Move the MX now.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError, plistlib.InvalidFileException) as err:
        sys.exit(f"Stopped. Check settings and PID before further action. {err}")
