#!/usr/bin/env python3
"""Offline cases for the one-shot reliability report. No calls to system tools."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("reliability", Path(__file__).with_name("native_reliability.py"))
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def snapshot():
    counters = [f'"csrusb-{site}-{key}" = {value}' for site in report.SITES
                for key, value in (("active", "Yes"), ("patched", 2), ("refused", 0), ("foreign", 0))]
    return """Boot epoch 1000
BuildVersion: 24H326
local.csrusbfixup.CSRUSBFixup (0.3.1)
bluetoothHostControllerSwitchBehavior always%00
bluetoothExternalDongleFailed %00
bluetoothd PID 100
-btlfxcsrusb present
-csrusboff absent
-csrusbnogate absent
-liluoff absent
-btlfxoff absent
"csrusb-enabled" = Yes
"csrusb-routed" = Yes
"csrusb-kernel-match" = Yes
"csrusb-gates-enabled" = Yes
+-o BT DONGLE10@00900000
"idProduct" = 1
"bcdDevice" = 34961
"idVendor" = 2578
USB host devices 1, bluetoothd interface clients 2
chipset THIRD_PARTY_DONGLE
state attrib_on
transport USB
address present
connected devices 2
trial mouse listed
trial speaker listed
""" + "\n".join(counters)


def entry(message, process="/usr/sbin/bluetoothd", boot="a"):
    return dict(eventMessage=message, processImagePath=process, processID=42,
                timestamp="2026-12-21 04:30:55.976139-0800", bootUUID=boot)


class ReliabilityTest(unittest.TestCase):
    def test_count_boot_once_even_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "one").write_text(snapshot())
            (root / "restarted").write_text(snapshot().replace("PID 100", "PID 200"))
            (root / "later").write_text(snapshot().replace("epoch 1000", "epoch 2000"))
            (root / "unverified").write_text(snapshot().replace("epoch 1000", "epoch 3000")
                                             .replace("0.3.1", "0.3.0"))
            self.assertEqual(report.summarize(root.glob("*")), [1000, 2000])

    def test_ambiguous_or_stale(self):
        self.assertTrue(report.snapshot_info(snapshot())["trial_observed"])
        for old, new in (("clients 2", "clients 0"), ("devices 1,", "devices 2,"),
                         ("attrib_on", "attrib_off"), ("-patched\" = 2", "-patched\" = 0"),
                         ("-foreign\" = 0", "-foreign\" = 1"), ("-refused\" = 0", "-refused\" = 1"),
                         ("address present", "address missing"), ("PID 100", "PID unavailable"),
                         ("always%00", "never"), ("24H326", "unverified"),
                         ("34961", "123"), ("2578", "321"), ("-csrusboff absent", "-csrusboff present"),
                         ('-enabled" = Yes', '-enabled" = No'), ('-active" = Yes', '-active" = No')):
            with self.subTest(field=old):
                data = snapshot().replace(old, new, 1) + "\n## Kernel log\n" + snapshot()
                self.assertFalse(report.snapshot_info(data)["trial_observed"])

    def test_le_keep_release(self):
        lekeep = "\n".join(f'"csrusb-{site}-{key}" = {value}' for site in report.LE_KEEP
                           for key, value in (("active", "Yes"), ("patched", 1), ("refused", 0), ("foreign", 0)))
        base = snapshot().replace("(0.3.1)", "(0.3.2)")
        # 0.3.2 needs its own sites and switches; 0.3.1 never does.
        self.assertFalse(report.snapshot_info(base)["trial_observed"])
        good = base + "\n-csrusbnolekeep absent\n\"csrusb-lekeep-enabled\" = Yes\n" + lekeep
        self.assertTrue(report.snapshot_info(good)["trial_observed"])
        for old, new in (("-csrusbnolekeep absent", "-csrusbnolekeep present"),
                         ('"csrusb-lekeep-enabled" = Yes', '"csrusb-lekeep-enabled" = No'),
                         ('"csrusb-le-keep-reduce-patched" = 1', '"csrusb-le-keep-reduce-patched" = 0'),
                         ('"csrusb-le-keep-scan-params-refused" = 0', '"csrusb-le-keep-scan-params-refused" = 1')):
            with self.subTest(field=old):
                self.assertFalse(report.snapshot_info(good.replace(old, new, 1))["trial_observed"])
        self.assertTrue(report.snapshot_info(snapshot() + "\n-csrusbnolekeep present")["trial_observed"])

    def test_scan_idle_requires_both_le_groups(self):
        base = snapshot().replace("(0.3.1)", "(0.3.3)")
        flags = ('-csrusbnolekeep absent', '"csrusb-lekeep-enabled" = Yes',
                 '-csrusbnoscanidle absent', '"csrusb-scanidle-enabled" = Yes')
        fields = [f'"csrusb-{site}-{key}" = {value}' for site in report.LE_KEEP | report.SCAN_IDLE
                  for key, value in (("active", "Yes"), ("patched", 1), ("refused", 0), ("foreign", 0))]
        full = base + "\n" + "\n".join((*flags, *fields))
        self.assertTrue(report.snapshot_info(full)["trial_observed"])
        for entry in (*flags, *fields):
            with self.subTest(entry=entry):
                self.assertFalse(report.snapshot_info(full.replace(entry, ""))["trial_observed"])
        self.assertFalse(report.snapshot_info(full.replace("0.3.3", "0.3.4"))["trial_observed"])

        startup = ["-csrusbnostart absent"] + [
            f'"csrusb-{site}-{key}" = {value}' for site in report.USB_START
            for key, value in (("active", "Yes"), ("patched", 1), ("refused", 0), ("foreign", 0))]
        for version in ("0.3.4", "0.3.5"):
            complete = full.replace("0.3.3", version) + "\n" + "\n".join(startup)
            self.assertTrue(report.snapshot_info(complete)["trial_observed"])
            for item in (*flags, *fields, *startup):
                with self.subTest(version=version, missing=item):
                    self.assertFalse(report.snapshot_info(complete.replace(item, ""))["trial_observed"])
        self.assertFalse(report.snapshot_info(complete.replace("0.3.5", "0.3.6"))["trial_observed"])

    def test_disconnected_accessory_is_not_controller_loss(self):
        info = report.snapshot_info(snapshot().replace("mouse listed", "mouse unlisted")
                                    .replace("devices 2", "devices 1"))
        self.assertTrue(info["trial_observed"])
        self.assertEqual(info["mouse"], "unlisted")

    def test_hardware_loss_vs_enumeration(self):
        def kernel(message):
            return report.classify(entry(message, "/kernel"))
        self.assertIsNone(kernel("BT DONGLE10@00900000: aborting 1 request"))
        self.assertIsNone(kernel("HS07@00a00000: other device hardware connection lost"))
        self.assertEqual(kernel("HS07@00a00000: BT DONGLE10: hardware connection lost"),
                         dict(kind="usb_lost", port="00a00000"))
        self.assertEqual(kernel("HS06@00900000: destroying (BT DONGLE10): hardware port disabled"),
                         dict(kind="usb_port_disabled", port="00900000"))
        self.assertEqual(kernel("BT DONGLE10@00a00000 endpoint transaction error")["kind"],
                         "usb_transaction_error")
        self.assertEqual(kernel("HS06@00900000: enumerated 0x0a12/0001/8891 (BT DONGLE10 / 10)"),
                         dict(kind="usb_enumerated", port="00900000"))

    def test_port_attribution(self):
        events = [dict(kind="usb_lost", port="00a00000"), dict(kind="usb_lost", port=None),
                  dict(kind="usb_enumerated", port="00900000"), dict(kind="stack_initialized"),
                  dict(kind="usb_lost", port="00a00000")]
        self.assertEqual(report.usb_by_port(events),
                         {"00a00000": {"usb_lost": 2}, "unknown": {"usb_lost": 1},
                          "00900000": {"usb_enumerated": 1}})

    def test_old_boot_and_private_fields(self):
        lines = [entry("Stack initialization complete", boot="old"),
                 entry("ACL connected: private-name, result 0"),
                 entry("handleConnectionCompleteCallback address=private-name status=702"),
                 entry("LE_InitMultipleAdvertising failed with status  STATUS 152 (status=65535)"),
                 dict(finished=1, count=4)]
        data = report.log_events(map(json.dumps, lines), "A")
        self.assertEqual(len(data), 3)
        self.assertAlmostEqual(data[0]["time"], 1797856255.976139, places=4)
        self.assertEqual(data[0]["result"], 0)
        self.assertEqual(data[1]["status"], 702)
        self.assertEqual(data[2]["status"], 152)
        self.assertNotIn("private-name", str(data))

    def test_incomplete_log(self):
        for lines in ([], [entry("Stack initialization complete")], [dict(finished=1, count=3)]):
            with self.assertRaises(ValueError):
                report.log_events(map(json.dumps, lines), "a")

    def test_wake_logs_are_not_physical_events(self):
        events = [
            ("[handleSystemFullWake] trying to acquire USB Transport", "full_wake_message"),
            ("USB will re-enumerate -- Terminating USB ports...", "transport_release_attempt"),
            ("USB re-enumerated -- Acquiring USB ports...", "transport_acquire_attempt"),
            ("USB re-enumerated -- Acquired USB ports successfully", "transport_acquire_reported"),
            ("USB re-enumerated -- Failed acquiring USB ports", "transport_acquire_failed"),
        ]
        parsed = [report.classify(entry(line)) for line, _ in events]
        self.assertEqual([event["kind"] for event in parsed], [kind for _, kind in events])
        self.assertEqual(report.usb_by_port(parsed), {})

    def test_power_context_is_optional_and_restricted(self):
        root = {"IORegistryEntryName": "IOPMrootDomain", "Hibernate Mode": 0,
                "Standby Enabled": False, "AutoPowerOff Enabled": "invalid", "other": "secret"}
        self.assertEqual(report.power_context([root]),
                         {"IOPMSystemSleepType": None, "AutoPowerOff Enabled": None,
                          "Standby Enabled": False, "Hibernate Mode": 0})
        for invalid in (None, [], [root, root], [{}], ["secret"]):
            self.assertIsNone(report.power_context(invalid))

    def test_power_window(self):
        lines = ["2026-12-21 04:29:00 -0800 Wake from sleep",
                 "2026-12-21 04:30:55 -0800 Assertions prevent Sleep",
                 "2026-12-21 04:30:55 -0800 Sleep Entering sleep",
                 "2026-12-21 04:30:56 -0800 DarkWake from sleep",
                 "2026-12-21 04:30:57 -0800 Wake from sleep"]
        data = report.power_events(lines, 1797856254, 1797856260)
        self.assertEqual([row["kind"] for row in data], ["Sleep", "DarkWake", "Wake"])

    def test_direction_and_user_flag_are_distinct(self):
        def parse(text):
            return report.classify(entry(text))
        self.assertIsNone(parse("ACL connected aclConnectCfm for device name status 0"))
        prefix = "ACL connected aclConnectCfm for device name status "
        self.assertEqual(parse(prefix + "0 incoming 1"),
                         dict(kind="classic_direction", pid=42, status=0, incoming=True))
        self.assertEqual(parse(prefix + "10709 incoming 0"),
                         dict(kind="classic_direction", pid=42, status=10709, incoming=False))
        self.assertTrue(parse("ConnectDevice start: Peer name < UserInitiated >")["user_flag"])
        self.assertFalse(parse("ConnectDevice start: Peer name")["user_flag"])


if __name__ == "__main__":
    unittest.main()
