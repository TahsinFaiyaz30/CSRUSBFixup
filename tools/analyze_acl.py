#!/usr/bin/env python3
"""Count HCI and ACL activity in one private PacketLogger file.

Times are displayed as UTC with no offset, as in the 24H326 captures
in results §55. Use one half-open interval [start, end) per invocation.
No peer identifiers, handles, data, names or paths are printed.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import struct
import sys

HEADER = struct.Struct(">IIIB")
EPOCH = dt.datetime(1970, 1, 1)


def timestamp(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is not None or len(value) < 19:
        raise ValueError("use a full PacketLogger date and time without an offset")
    return parsed


def packets(data):
    offset = 0
    previous = None
    while offset < len(data):
        if len(data) - offset < HEADER.size:
            raise ValueError("incomplete PacketLogger header")
        size, sec, usec, kind = HEADER.unpack_from(data, offset)
        end = offset + size + 4
        if size < 9 or end > len(data) or usec >= 1000000:
            raise ValueError("invalid PacketLogger length or clock")
        stamp = EPOCH + dt.timedelta(seconds=sec, microseconds=usec)
        if previous is not None and stamp < previous:
            raise ValueError("PacketLogger clock moved backwards")
        previous = stamp
        yield stamp, kind, data[offset + HEADER.size:end]
        offset = end


def u16(buf, index):
    return int.from_bytes(buf[index:index+2], "little")


def summarize(data, start, end):
    if end <= start:
        raise ValueError("empty or reversed interval")
    totals = dict(records=0, commands=0, events=0, resets=0, cancels=0,
                  completion_events=0, completed_packets=0, acl_out=0, acl_in=0,
                  clipped_out=0, clipped_in=0, first_in_bytes=None,
                  in_multiple_of_64=0, mtu_requests_out=0, mtu_responses_in=0)
    # Validate framing through EOF even when only an early window is selected.
    for stamp, kind, buf in packets(data):
        if not start <= stamp < end:
            continue
        if not totals["records"]:
            totals["first"] = stamp.isoformat(timespec="microseconds")
        totals["last"] = stamp.isoformat(timespec="microseconds")
        totals["records"] += 1
        if kind == 0:
            if len(buf) < 3 or len(buf) != buf[2] + 3:
                raise ValueError("invalid command length")
            totals["commands"] += 1
            totals["resets"] += u16(buf, 0) == 0x0c03
            totals["cancels"] += u16(buf, 0) == 0x200e
        elif kind == 1:
            if len(buf) < 2 or len(buf) != buf[1] + 2:
                raise ValueError("invalid event length")
            totals["events"] += 1
            if buf[0] == 0x13:
                if len(buf) < 3 or len(buf) != 3 + 4 * buf[2]:
                    raise ValueError("invalid completion list")
                totals["completion_events"] += 1
                totals["completed_packets"] += sum(u16(buf, i) for i in range(5, len(buf), 4))
        elif kind in (2, 3):
            if len(buf) < 4 or len(buf) > u16(buf, 2) + 4:
                raise ValueError("invalid ACL length")
            # macOS can intentionally log just a prefix of ACL payloads.
            # Keep the advertised HCI length distinct from the capture size.
            length = u16(buf, 2) + 4
            direction = "in" if kind == 3 else "out"
            totals["acl_" + direction] += 1
            totals["clipped_" + direction] += len(buf) < length
            if kind == 3:
                if totals["first_in_bytes"] is None:
                    totals["first_in_bytes"] = length
                totals["in_multiple_of_64"] += length % 64 == 0
            # Only an entire, unfragmented ATT Exchange MTU PDU qualifies.
            if (len(buf) == length == 11 and (buf[1] & 0x30) != 0x10
                    and u16(buf, 4) == 3 and u16(buf, 6) == 4):
                totals["mtu_requests_out"] += kind == 2 and buf[8] == 2
                totals["mtu_responses_in"] += kind == 3 and buf[8] == 3
    if not totals["commands"] + totals["events"] + totals["acl_in"] + totals["acl_out"]:
        raise ValueError("no HCI traffic in interval")
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("start", type=timestamp)
    parser.add_argument("end", type=timestamp)
    args = parser.parse_args()
    try:
        result = summarize(args.capture.read_bytes(), args.start, args.end)
    except OSError:
        sys.exit("Unable to read private capture")
    except ValueError as error:
        sys.exit(str(error))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
