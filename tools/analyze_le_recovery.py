#!/usr/bin/env python3
"""Summarize one compact bluetoothd log without printing peer addresses.

Use a single same-boot window with all relevant categories (results §30).
Each timer starts a new observation in that process. A missing event stays
unknown. The records do not prove which HCI command was on the USB wire.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import sys

HEADER = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+)\s+\S+\s+bluetoothd\[(\d+):[^]]+\] ")
RESULT = re.compile(r"handleConnectionCompleteCallback\b.*?\bstatus=(\d+)\b")
ARM = "Arming Fast connection scan Timer"


def summarize(lines):
    active = {}
    rows = []
    last = {}
    for line in lines:
        m = HEADER.match(line)
        if not m:
            continue
        pid = int(m[2])
        stamp = dt.datetime.fromisoformat(m[1])
        if pid in last and stamp < last[pid]:
            raise ValueError("Nonmonotonic log within one process")
        last[pid] = stamp
        if ARM in line:
            row = dict(pid=pid, armed=m[1], outcome="incomplete", auto_requests=0, phases=[],
                       scan_resets_ms=[], scan_start_ms=[], scanning_ms=[], rejections_ms=[])
            active[pid] = (stamp, row)
            rows.append(row)
            continue
        if pid not in active:
            continue
        origin, row = active[pid]
        ms = round((stamp - origin).total_seconds() * 1000, 3)
        if "Starting auto connection for" in line:
            row["auto_requests"] += 1
            if "status702_ms" in row:
                row["after_702"].append(["request", ms])
        elif "Scan state change:" in line and " --> Starting(2)" in line:
            row["scan_start_ms"].append(ms)
        elif "Scan state change:" in line and " --> Scanning(3)" in line:
            row["scanning_ms"].append(ms)
        elif re.search(r"Reset scan in LE_Scan:\s+STATUS 712 for location 3\b", line):
            row["phases"].append("scan_reset")
            row["scan_resets_ms"].append(ms)
        elif "Fast connection scan Timer expired" in line:
            row["phases"].append("expiry")
            row.setdefault("expired_ms", ms)
        elif re.search(r"LE Connection Cancelled with status 0\b", line):
            row["phases"].append("cancel_ok")
            row.setdefault("cancel_ok_ms", ms)
        elif (completion := RESULT.search(line)):
            status = int(completion[1])
            if status == 702:
                row["phases"].append("702")
                if "status702_ms" in row:
                    row["after_702"].append(["another_702", ms])
                else:
                    row.update(status702_ms=ms, after_702=[])
            elif status == 712:
                row["rejections_ms"].append(ms)
                if "status702_ms" in row:
                    row["after_702"].append(["callback_712", ms])
            else:
                row.update(outcome="connected" if status == 0 else f"status_{status}", end_ms=ms)
                del active[pid]
        elif "Bluetooth error - restarting" in line:
            reason = re.search(r"reason=(\d+)", line)
            row.update(outcome="restart_" + (reason[1] if reason else "unknown"), end_ms=ms)
            del active[pid]
    return rows


def ordered_burst(row):
    """Require each observed stage, without inferring why a restart occurred."""
    if row["outcome"] != "restart_654" or not row["scan_resets_ms"] or not row["rejections_ms"]:
        return False
    timing = [row["scan_resets_ms"][0], row.get("expired_ms"), row.get("cancel_ok_ms"),
              row.get("status702_ms"), *row["rejections_ms"], row["end_ms"]]
    # Compact timestamps can tie. Preserve line order for the retry pairs.
    events = [event for event, _ in row.get("after_702", [])]
    expected = ["request", "callback_712"] * len(row["rejections_ms"]) + ["request"]
    return (row["phases"] == ["scan_reset", "expiry", "cancel_ok", "702"]
            and None not in timing and timing == sorted(timing) and events == expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="One log show --style compact file")
    args = parser.parse_args()
    try:
        with args.capture.open(errors="replace") as source:
            rows = summarize(source)
        if not rows:
            sys.exit("No fast connection timer found. Verify log format and interval.")
        for row in rows:
            row["ordered_burst"] = ordered_burst(row)
        print(json.dumps(rows, indent=2))
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
