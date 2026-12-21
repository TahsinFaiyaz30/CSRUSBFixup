#!/usr/bin/env python3
"""Bounded, read-only IORegistry observation. Never opens or resets a USB device."""
import argparse
import datetime
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "test-results/raw"


def read(*args):
    return subprocess.run(args, check=True, capture_output=True, timeout=20).stdout


def registry(selector, name, depth):
    data = read("/usr/sbin/ioreg", "-r", selector, name, "-d", str(depth), "-l", "-a", "-w0")
    return plistlib.loads(data) if data.strip() else []


def children(obj, kind):
    return [x for x in obj.get("IORegistryEntryChildren", []) if x.get("IOObjectClass") == kind]


def hosts(entries):
    found = []
    for d in entries:
        if d.get("IOObjectClass") != "IOUSBHostDevice":
            continue
        identity = tuple(d.get(k) for k in ("idVendor", "idProduct", "bcdDevice"))
        clients = {}
        for interface in children(d, "IOUSBHostInterface"):
            owners = []
            for client in children(interface, "AppleUSBHostInterfaceUserClient"):
                if client.get("IORegistryEntryName") != "bluetoothd":
                    continue
                pid = re.search(r"pid (\d+), bluetoothd", client.get("IOUserClientCreator", ""))
                owners.append(int(pid[1]) if pid else None)
            clients[str(interface["bInterfaceNumber"])] = owners
        # IORegistry's XML sometimes emits a signed 32-bit number for XHC1.
        location = "%08x" % (d["locationID"] & 0xffffffff)
        found.append(dict(location=location, entry=d["IORegistryEntryID"],
                          expected=identity == (0x0a12, 1, 0x8891), interfaces=clients,
                          configured=d.get("kUSBCurrentConfiguration"), speed=d.get("USBSpeed"),
                          power=d.get("IOPowerManagement", {}).get("CurrentPowerState")))
    return found


def topology():
    ports = []
    for controller in registry("-c", "AppleUSBXHCIPCI", 3):
        for port in controller.get("IORegistryEntryChildren", []):
            if port.get("IOObjectClass") not in ("AppleUSB20XHCIPort", "AppleUSB30XHCIPort"):
                continue
            stats = port.get("port-statistics", {})
            ports.append(dict(controller=controller["IORegistryEntryName"],
                              name=port["IORegistryEntryName"], location=port.get("IORegistryEntryLocation"),
                              port=int.from_bytes(port.get("port", b""), "little"),
                              connector=port.get("UsbConnector"), status=port.get("port-status"),
                              devices=len(children(port, "IOUSBHostDevice")),
                              power=port.get("IOPowerManagement", {}).get("CurrentPowerState"),
                              current={k: v for k, v in port.items() if k.startswith("kUSB") and "Current" in k},
                              counters={k: v for k, v in stats.items() if k.endswith("Count")}))
    if not ports:
        raise ValueError("No USB port records")
    return ports


def profile():
    groups = json.loads(read("/usr/sbin/system_profiler", "SPBluetoothDataType",
                             "-json", "-timeout", "10"))["SPBluetoothDataType"]
    props = [g["controller_properties"] for g in groups if "controller_properties" in g]
    addr = None
    if len(props) == 1:
        candidate = re.sub("[:-]", "", props[0].get("controller_address") or "").upper()
        if re.fullmatch("[A-F0-9]{12}", candidate) and candidate not in ("0"*12, "F"*12):
            addr = candidate
    devices = {}
    for label, name in (("speaker", "JBL Charge 5"), ("mouse", "MX Master 4")):
        devices[label] = [key for key in ("device_connected", "device_not_connected")
                          if any(name in item for group in groups for item in group.get(key, []))]
    return addr, dict(controller_count=len(props), valid_address=bool(addr), **devices)


def state():
    devices = hosts(registry("-n", "BT DONGLE10", 4))
    result = subprocess.run(["/usr/bin/pgrep", "-x", "bluetoothd"], capture_output=True, timeout=3)
    if result.returncode not in (0, 1):
        raise ValueError("Could not query bluetoothd")
    return dict(hosts=devices, pids=[int(p) for p in result.stdout.split()])


def snapshot():
    result = read(str(ROOT / "scripts/deploy/post_boot_check.sh"), "--snapshot")
    return Path(result.decode().splitlines()[0].removeprefix("Wrote ")).name


def observe(duration, label):
    RAW.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", prefix=f"trial-{label}-{int(time.time())}-",
                                     suffix=".jsonl", dir=RAW, delete=False) as out:
        print(out.name, flush=True)

        def save(kind, **values):
            record = dict(time=datetime.datetime.now().astimezone().isoformat(timespec="milliseconds"),
                          kind=kind, **values)
            print(json.dumps(record), file=out, flush=True)
            print(record["time"], kind, {k: v for k, v in values.items() if k != "ports"}, flush=True)

        original, start_profile = profile()
        initial = state()
        save("before", ports=topology(), snapshot=snapshot(), **initial, **start_profile)
        if duration == 0:
            return
        start = time.monotonic()
        previous = initial
        deadline = start + duration
        while time.monotonic() < deadline:
            current = state()
            if current != previous:
                save("transition", **current)
                previous = current
            time.sleep(0.8)
        save("end-of-observation", **state())
        final, end_profile = profile()
        same = (original == final) if original and final else None
        save("after", ports=topology(), snapshot=snapshot(), same_address=same, **state(), **end_profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=0, help="0 for a snapshot, 1–600 for a bounded test")
    parser.add_argument("--label", choices=("baseline", "same", "move", "return", "off", "speaker", "wake"),
                        default="baseline")
    args = parser.parse_args()
    if not 0 <= args.seconds <= 600:
        parser.error("Use 0 to 600 seconds")
    os.umask(0o077)
    try:
        observe(args.seconds, args.label)
    except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException, subprocess.SubprocessError) as exc:
        sys.exit(f"Observation incomplete, preserve any partial file. {exc}")
