#!/usr/bin/env python3
"""Offline IORegistry tests. No daemon, USB device or actual profile involved."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("hotplug", Path(__file__).with_name("native_hotplug.py"))
observer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observer)


def entry(kind, name="", children=(), **kwargs):
    return dict(IOObjectClass=kind, IORegistryEntryName=name,
                IORegistryEntryChildren=list(children), **kwargs)


def device(clients=()):
    return entry("IOUSBHostDevice", "BT DONGLE10", clients, idVendor=2578, idProduct=1,
                 bcdDevice=34961, locationID=-0x7fe00000, IORegistryEntryID=101)


class HotplugTests(unittest.TestCase):
    def test_distinct_interfaces(self):
        client = entry("AppleUSBHostInterfaceUserClient", "bluetoothd",
                       IOUserClientCreator="pid 123, bluetoothd")
        interfaces = [entry("IOUSBHostInterface", children=[client], bInterfaceNumber=i)
                      for i in (0, 1)]
        host, = observer.hosts([device(interfaces), entry("AppleUSBDevice")])
        self.assertTrue(host["expected"])
        self.assertEqual(host["location"], "80200000")
        self.assertEqual(host["interfaces"], {"0": [123], "1": [123]})

    def test_device_client_without_live_interfaces(self):
        client = entry("AppleUSBHostDeviceUserClient", "bluetoothd")
        other = entry("AppleUSBHostInterfaceUserClient", "other")
        host, = observer.hosts([device([client, entry("IOUSBHostInterface", children=[other],
                                                        bInterfaceNumber=0)])])
        self.assertEqual(host["interfaces"], {"0": []})
        self.assertEqual(observer.hosts([]), [])

    def test_wrong_revision(self):
        item = device()
        item["bcdDevice"] = 1
        self.assertFalse(observer.hosts([item])[0]["expected"])

    def test_profile_privacy_and_fallback(self):
        for address, valid in (("01:02:03:04:05:06", True), ("", False),
                               ("FF-FF-FF-FF-FF-FF", False), ("000000000000", False)):
            group = dict(controller_properties=dict(controller_address=address),
                         device_connected=[{"MX Master 4": {"id": "secret"}}],
                         device_not_connected=[{"JBL Charge 5": {}}, {"private": {}}])
            with patch.object(observer, "read", return_value=json.dumps(dict(SPBluetoothDataType=[group]))):
                resolved, info = observer.profile()
            self.assertEqual(bool(resolved), valid)
            self.assertEqual(info["mouse"], ["device_connected"])
            self.assertEqual(info["speaker"], ["device_not_connected"])
            self.assertNotIn("secret", str(info))
            self.assertNotIn("private", str(info))
            if address:
                self.assertNotIn(address, str(info))

    def test_known_port_counter(self):
        port = entry("AppleUSB20XHCIPort", "HS02", [device()], UsbConnector=3,
                     IORegistryEntryLocation="80200000", port=b"\x02\0\0\0",
                     **{"port-statistics": {"kPortStatConnectCount": 2, "other": "omit"}})
        with patch.object(observer, "registry", return_value=[entry("AppleUSBXHCIPCI", "XHC1", [port])]):
            result, = observer.topology()
        self.assertEqual((result["devices"], result["connector"], result["port"]), (1, 3, 2))
        self.assertEqual(result["counters"], {"kPortStatConnectCount": 2})


if __name__ == "__main__":
    unittest.main()
