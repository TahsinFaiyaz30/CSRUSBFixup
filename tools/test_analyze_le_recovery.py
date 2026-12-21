#!/usr/bin/env python3
"""Offline compact-log fixtures. No controller access or system queries."""
from pathlib import Path
import runpy
import unittest

analyzer = runpy.run_path(str(Path(__file__).with_name("analyze_le_recovery.py")))
summarize = analyzer["summarize"]
ordered = analyzer["ordered_burst"]
request = "Starting auto connection for 1 devices"
complete = "handleConnectionCompleteCallback address=private-name status="
restart = "Bluetooth error - restarting { reason=654 }"
sequence = [
    analyzer["ARM"], request,
    "Scan state change: Idle(1) --> Starting(2)",
    "Reset scan in LE_Scan: STATUS 712 for location 3 (status=65535)",
    "Fast connection scan Timer expired !", "LE Connection Cancelled with status 0",
    complete + "702", *([request, complete + "712"] * 10), request, restart,
]


def line(i, msg, pid=101):
    return f"2026-12-21 05:18:00.{i:03d} Df bluetoothd[{pid}:a] [test] {msg}"


def parse(messages):
    return summarize(line(i, msg) for i, msg in enumerate(messages))


class SequenceTest(unittest.TestCase):
    def test_burst_and_privacy(self):
        row, = parse(sequence)
        self.assertTrue(ordered(row))
        self.assertEqual(row["auto_requests"], 12)
        self.assertEqual(len(row["after_702"]), 21)
        self.assertEqual(len(row["rejections_ms"]), 10)
        self.assertEqual(row["scan_resets_ms"], [3])
        self.assertNotIn("private-name", str(row))

    def test_missing_or_reordered_events(self):
        for i in (3, 4, 5, 6, 7, -2, -1):
            copy = sequence.copy()
            copy.pop(i)
            with self.subTest(removed=i):
                self.assertFalse(ordered(parse(copy)[0]))
        self.assertFalse(ordered(parse(sequence[:5] + [sequence[6], sequence[5]] + sequence[7:])[0]))
        # The timestamps tie, but a rejection printed before a request is not a match.
        for i in (4, 5, 7):
            copy = sequence.copy()
            copy[i], copy[i + 1] = copy[i + 1], copy[i]
            self.assertFalse(ordered(summarize(line(0, msg) for msg in copy)[0]))

    def test_pid_separation_and_new_timer(self):
        rows = summarize([line(0, restart), line(1, analyzer["ARM"]), line(2, analyzer["ARM"], 102),
                          line(3, complete + "0", 102), line(4, analyzer["ARM"]),
                          line(6, complete + "709"), line(7, restart)])
        self.assertEqual([r["outcome"] for r in rows], ["incomplete", "connected", "status_709"])
        self.assertEqual(rows[2]["end_ms"], 2)
        self.assertFalse(any(map(ordered, rows)))

    def test_out_of_order_capture(self):
        with self.assertRaises(ValueError):
            summarize([line(5, analyzer["ARM"]), line(4, restart)])
        self.assertEqual(summarize(["unrelated", line(9, complete + "712")]), [])


if __name__ == "__main__":
    unittest.main()
