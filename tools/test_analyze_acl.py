#!/usr/bin/env python3
"""Offline synthetic PacketLogger fixtures. No real devices or captures."""
import datetime as dt
from pathlib import Path
import runpy
import struct
import unittest

analyzer = runpy.run_path(str(Path(__file__).with_name("analyze_acl.py")))
summarize = analyzer["summarize"]
start = dt.datetime(1970, 1, 1)
end = start + dt.timedelta(seconds=1)


def record(kind, buf, second=0, micros=0):
    return struct.pack(">IIIB", 9 + len(buf), second, micros, kind) + buf


def mtu(kind, opcode, flags=0x20):
    return record(kind, struct.pack("<BBHHHBH", 1, flags, 7, 3, 4, opcode, 23))


class TestACL(unittest.TestCase):
    def test_multiple_completed_handles_no_rx(self):
        data = record(0, b"\x03\x0c\x00") + mtu(2, 2) * 3
        data += record(1, bytes.fromhex("13 09 02 01 00 02 00 02 00 01 00"))
        row = summarize(data, start, end)
        self.assertEqual(row["resets"], 1)
        self.assertEqual(row["completion_events"], 1)
        self.assertEqual(row["completed_packets"], 3)
        self.assertEqual(row["mtu_requests_out"], 3)
        self.assertEqual(row["acl_in"], 0)
        self.assertIsNone(row["first_in_bytes"])

    def test_mtu_and_continuation(self):
        data = mtu(2, 2) + mtu(3, 3) + mtu(3, 3, 0x10) + mtu(3, 2)
        row = summarize(data, start, end)
        self.assertEqual(row["first_in_bytes"], 11)
        self.assertEqual(row["mtu_responses_in"], 1)
        self.assertEqual(row["mtu_requests_out"], 1)
        self.assertEqual(row["acl_in"], 3)

    def test_short_capture_preserves_declared_length(self):
        data = record(3, b"\x01\x20\x3c\x00" + b"private payload")
        data += record(0xfc, b"private metadata")
        row = summarize(data, start, end)
        self.assertEqual(row["clipped_in"], 1)
        self.assertEqual(row["first_in_bytes"], 64)
        self.assertEqual(row["in_multiple_of_64"], 1)
        self.assertNotIn("private", str(row))

    def test_exact_time_and_half_open(self):
        data = record(0, b"\x0e\x20\x00", micros=999999)
        data += record(0, b"\x03\x0c\x00", second=1)
        row = summarize(data, end - dt.timedelta(microseconds=1), end)
        self.assertEqual(row["cancels"], 1)
        self.assertEqual(row["resets"], 0)
        self.assertEqual(row["first"], "1970-01-01T00:00:00.999999")

    def test_corrupt_packet_never_means_no_rx(self):
        for bad in (b"x", mtu(3, 3)[:-1], record(2, b"\x00" * 3),
                    record(3, b"\x00" * 5), record(1, b"\x13\x01\x01"),
                    record(1, b"\x13\x05"), record(0, b"\x03\x0c\x01"),
                    record(3, b"", micros=1000000), b"\x00" * 13,
                    record(0xfc, b"", second=1) + mtu(3, 3)):
            with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                summarize(mtu(2, 2) + bad, start, end)

    def test_no_traffic_no_conclusion(self):
        for buf in (b"", record(0xfc, b"message"), record(0xfc, b"", second=2)):
            with self.assertRaises(ValueError):
                summarize(buf, start, end)
        with self.assertRaises(ValueError):
            summarize(mtu(2, 2), end, start)
        with self.assertRaises(ValueError):
            analyzer["timestamp"]("2026-12-21T08:44:16-08:00")


if __name__ == "__main__":
    unittest.main()
