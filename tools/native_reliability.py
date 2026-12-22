#!/usr/bin/env python3
"""One-shot observation of the native trial. Never opens a Bluetooth device."""
import argparse
import collections
import datetime as dt
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "test-results/raw"
SITES = {
    "hci-bmrequesttype", "event-read-size", "gate-0c2f-chain", "gate-0c2f-setter",
    "gate-0c31-init", "gate-0c2a-chain", "gate-0c2a-restore", "gate-0c63-capability",
}
LE_KEEP = {"le-keep-reduce", "le-keep-scan-params"}
SCAN_IDLE = {"scan-idle-712"}
USB_START = {"usb-start-helper", "usb-start-cycle"}
START_VERSIONS = ("0.3.4", "0.3.5")
TERMS = {
    "Stack initialization complete": "stack_initialized",
    "Bluetooth error - restarting": "restart_request",
    "USBDeviceReEnumerate() returned": "reenumeration_request",
    "[handleSystemFullWake]": "full_wake_message",
    "USB will re-enumerate -- Terminating USB ports": "transport_release_attempt",
    "USB re-enumerated -- Acquiring USB ports": "transport_acquire_attempt",
    "USB re-enumerated -- Acquired USB ports successfully": "transport_acquire_reported",
    "USB re-enumerated -- Failed acquiring USB ports": "transport_acquire_failed",
    "InterruptPipeReadCB failed": "interrupt_error",
    "BulkPipeReadCB failed": "bulk_error",
    "ConnectDevice start:": "connection_request",
    "ACL connected aclConnectCfm": "classic_direction",
    "ACL connected:": "classic_connection_result",
    "ACL disconnected:": "classic_disconnected",
    "handleConnectionCompleteCallback": "le_connection_result",
    "A2DP configured at": "audio_configured",
    "Starting A2DP audio streaming": "stream_start",
    "Stopping A2DP audio streaming": "stream_stop",
    "LE_InitMultipleAdvertising failed": "advertiser_error",
    "Failed to rotate or change the Address": "address_error",
}
PREDICATE = ('(process == "kernel" AND eventMessage CONTAINS "BT DONGLE10") OR '
             '(process == "bluetoothd" AND (' +
             ' OR '.join('eventMessage CONTAINS "' + s + '"' for s in TERMS) + '))')


def snapshot_info(text):
    """Only inspect the local report header. Log text cannot supply a missing field."""
    header = text.partition("## Kernel log")[0]

    def field(pattern):
        match = re.search("^" + pattern, header, re.M)
        return match[1] if match else None

    version = field(r"local\.csrusbfixup\.CSRUSBFixup \(([0-9.]+)\)")
    port = field(r"\+-o BT DONGLE10@([0-9a-fA-F]{8})\b")
    hardware = all(field(rf'\s*"{key}" = (\d+)$') == value for key, value in
                   (("idVendor", "2578"), ("idProduct", "1"), ("bcdDevice", "34961")))
    clients = field(r"USB host devices 1, bluetoothd interface clients (\d+)$")
    power = field(r"state attrib_(on|off)$")
    counters = dict(re.findall(r'"csrusb-([a-z0-9-]+)" = (\d+)', header))
    # An older boot cannot establish that a later site's page was applied.
    sites = SITES
    extra = ()
    if version in ("0.3.2", "0.3.3") + START_VERSIONS:
        sites = sites | LE_KEEP
        extra += ('"csrusb-lekeep-enabled" = Yes', '-csrusbnolekeep absent')
    if version in ("0.3.3",) + START_VERSIONS:
        sites = sites | SCAN_IDLE
        extra += ('"csrusb-scanidle-enabled" = Yes', '-csrusbnoscanidle absent')
    if version in START_VERSIONS:
        sites = sites | USB_START
        extra += ("-csrusbnostart absent",)
    verified = all(f'"csrusb-{site}-active" = Yes' in header and
                   int(counters.get(site + "-patched", 0)) > 0 and
                   all(counters.get(site + "-" + key) == "0" for key in ("refused", "foreign"))
                   for site in sites)
    flags = all(line in header for line in (
        '"csrusb-routed" = Yes', '"csrusb-kernel-match" = Yes',
        '"csrusb-enabled" = Yes', '"csrusb-gates-enabled" = Yes', '-btlfxcsrusb present',
        '-csrusboff absent', '-csrusbnogate absent', '-liluoff absent', '-btlfxoff absent') + extra)
    active = (power == "on" and field("chipset (THIRD_PARTY_DONGLE)$") and
              field("address (present)$") and field("transport (USB)$") and
              field(r"bluetoothExternalDongleFailed\s+(%00)$") and clients == "2" and
              field(r"BuildVersion:\s+(24H326)$") and field(r"bluetoothd PID (\d+)$") and
              field(r"bluetoothHostControllerSwitchBehavior\s+(always%00)$"))
    return dict(boot=field(r"Boot epoch (\d+)$"), captured=field(r"Capture epoch (\d+)$"),
                version=version, port=port, pid=field(r"bluetoothd PID (\d+)$"),
                clients=clients, power=power, devices=field(r"connected devices (\d+)$"),
                speaker=field(r"trial speaker (listed|unlisted)$"),
                mouse=field(r"trial mouse (listed|unlisted)$"),
                trial_observed=bool(active and hardware and port and version in ("0.3.1", "0.3.2", "0.3.3") + START_VERSIONS
                                    and verified and flags))


def classify(record):
    """Keep event types and numeric status only, never peer IDs, names or payloads."""
    message = record.get("eventMessage", "")
    process = Path(record.get("processImagePath", "")).name
    if process == "kernel":
        if "BT DONGLE10" not in message:
            return None
        if "hardware connection lost" in message:
            kind = "usb_lost"
        elif "hardware port disabled" in message:
            kind = "usb_port_disabled"
        elif "enumerated 0x0a12/0001/8891" in message:
            kind = "usb_enumerated"
        elif "transaction error" in message:
            kind = "usb_transaction_error"
        else:
            return None
        port = re.search(r"(?:BT DONGLE10|HS\d+|AppleUSB20XHCIPort)@([a-fA-F0-9]{8})", message)
        return dict(kind=kind, port=port[1].lower() if port else None)
    if process != "bluetoothd":
        return None
    for term, kind in TERMS.items():
        if term not in message:
            continue
        event = dict(kind=kind, pid=record.get("processID"))
        if kind == "connection_request":
            # Absence of this flag does not prove a background reconnect.
            event["user_flag"] = "UserInitiated" in message
        if kind == "classic_direction":
            # bluetoothd also emits a line without the direction. Ignore that copy.
            match = re.search(r"\bstatus (\d+) incoming ([01])\b", message)
            if not match:
                return None
            event.update(status=int(match[1]), incoming=match[2] == "1")
        # A status 702 after a cancel is not an independent failed connection.
        if kind in ("classic_connection_result", "le_connection_result", "restart_request",
                    "classic_disconnected", "advertiser_error", "address_error"):
            for key, value in re.findall(r"\b(status|result|reason)[= ]+(\d+)\b", message, re.I):
                if key.lower() not in event:
                    event[key.lower()] = int(value)
        return event
    return None


def usb_by_port(events):
    """Do not attribute historical USB events to whichever port is active now."""
    totals = collections.defaultdict(collections.Counter)
    for event in events:
        if event["kind"].startswith("usb_"):
            totals[event.get("port") or "unknown"][event["kind"]] += 1
    return {port: dict(counts) for port, counts in totals.items()}


def log_events(lines, boot_uuid):
    events = []
    finished = False
    seen = 0
    for line in lines:
        record = json.loads(line)
        if finished:
            raise ValueError("Unexpected data after end of unified log")
        if record.get("finished") == 1:
            if record.get("count") != seen:
                raise ValueError("Unexpected unified log entry count")
            finished = True
            continue
        seen += 1
        if not record.get("bootUUID"):
            raise ValueError("Missing unified log boot identifier")
        if record.get("bootUUID", "").upper() != boot_uuid.upper():
            continue
        event = classify(record)
        if event:
            event["time"] = dt.datetime.strptime(record["timestamp"], "%Y-%m-%d %H:%M:%S.%f%z").timestamp()
            events.append(event)
    if not finished:
        raise ValueError("Incomplete unified log response")
    return events


def power_events(lines, start, end):
    events = []
    for line in lines:
        parts = line.split(None, 4)
        if len(parts) < 4 or parts[3] not in ("Sleep", "Wake", "DarkWake"):
            continue
        stamp = dt.datetime.strptime(" ".join(parts[:3]), "%Y-%m-%d %H:%M:%S %z").timestamp()
        if start <= stamp <= end:
            events.append(dict(time=stamp, kind=parts[3]))
    return events


def power_context(domains):
    """Record only the four properties consulted by the wake path on this build."""
    if (not isinstance(domains, list) or len(domains) != 1 or not isinstance(domains[0], dict)
            or domains[0].get("IORegistryEntryName") != "IOPMrootDomain"):
        return None
    domain = domains[0]
    keys = ("IOPMSystemSleepType", "AutoPowerOff Enabled", "Standby Enabled", "Hibernate Mode")
    return {key: domain[key] if isinstance(domain.get(key), int) else None for key in keys}


def read_power_context():
    # An unavailable optional snapshot must not discard a valid log window.
    try:
        data = subprocess.run(["/usr/sbin/ioreg", "-ar", "-n", "IOPMrootDomain", "-d", "1"],
                              check=True, capture_output=True, timeout=10).stdout
        return power_context(plistlib.loads(data))
    except (OSError, ValueError, plistlib.InvalidFileException, subprocess.SubprocessError):
        return None


def read_command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True,
                          errors="replace", timeout=180).stdout


def summarize(reports):
    # A positive observation is not evidence of an uninterrupted boot or of pairing.
    boots = set()
    for path in reports:
        info = snapshot_info(path.read_text(errors="replace"))
        if info["boot"] and info["trial_observed"]:
            boots.add(int(info["boot"]))
    return sorted(boots)


def collect(minutes):
    output = read_command(str(ROOT / "scripts/deploy/post_boot_check.sh"), "--snapshot")
    report = Path(output.splitlines()[0].removeprefix("Wrote "))
    info = snapshot_info(report.read_text())
    end = int(info["captured"])
    start = max(int(info["boot"]), end - minutes * 60)
    uuid = read_command("/usr/sbin/sysctl", "-n", "kern.bootsessionuuid").strip()
    if not uuid:
        raise ValueError("No current boot identifier")
    report_data = dict(snapshot=report.name, current=info, start=start, end=end,
                       power_at_collection=read_power_context(),
                       observed_boot_epochs=summarize(RAW.glob("post-boot-*.txt")))
    log = read_command("/usr/bin/log", "show", "--no-pager", "--style", "ndjson",
                       "--start", f"@{start}", "--end", f"@{end}", "--info",
                       "--predicate", PREDICATE)
    events = log_events(log.splitlines(), uuid)
    power = read_command("/usr/bin/pmset", "-g", "log")
    if not re.search(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4} ", power, re.M):
        raise ValueError("No dated power log records")
    events += power_events(power.splitlines(), start, end)
    events.sort(key=lambda event: event["time"])
    for event in events:
        event["time"] = dt.datetime.fromtimestamp(event["time"], dt.timezone.utc).isoformat()
    report_data["timeline"] = events
    report_data["usb_by_port"] = usb_by_port(events)
    report_data["counts"] = dict(collections.Counter(e["kind"] for e in events))
    with tempfile.NamedTemporaryFile(mode="w", dir=RAW, prefix=f"reliability-{end}-",
                                     suffix=".json", delete=False) as dest:
        json.dump(report_data, dest, indent=2)
        dest.write("\n")
    print(dest.name)
    print(json.dumps({k: v for k, v in report_data.items() if k != "timeline"}, indent=2))
    print("Counts cover retained events only. Do not add overlapping windows.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=15,
                        help="Look back 1 to 1440 minutes in this boot (default 15)")
    args = parser.parse_args()
    if not 1 <= args.minutes <= 1440:
        parser.error("Use a window of 1 to 1440 minutes")
    os.umask(0o077)
    try:
        collect(args.minutes)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"Observation incomplete. Do not count as a clean interval. {exc}")
