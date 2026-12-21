#!/usr/bin/env python3
"""Read-only static cross-check of the USB lifecycle on 24H326 (analysis §16)."""
import hashlib
from pathlib import Path
import struct

EXPECTED = "f1db0b715b7a6c1093d5e972e868e2b8406b860dc223d4ee07b42073c9c10b45"
ACTIVE = 0xa4b538
BASE = 0x100000000


def check(ok, msg):
    if not ok:
        raise SystemExit("Mismatch: " + msg)
    print("PASS", msg)


def expect(offset, pattern):
    check(image.startswith(bytes.fromhex(pattern), offset), f"{BASE + offset:#x} bytes {pattern}")


def target(offset, pattern, expected, trailing=0):
    code = bytes.fromhex(pattern)
    operand = offset + len(code)
    delta, = struct.unpack_from("<i", image, operand)
    check(image.startswith(code, offset) and operand + 4 + trailing + delta == expected,
          f"{BASE + offset:#x} -> {BASE + expected:#x}")


fat = Path("/usr/sbin/bluetoothd").read_bytes()
check(hashlib.sha256(fat).hexdigest() == EXPECTED, "24H326 whole file")
image = fat[0x4000:0x4000 + 0xa89ba0]

# Destruction closes the device and, when it is active, clears the global.
target(0xd2830, "e8", 0xd2862)
target(0xd288f, "e8", 0xd0028)
target(0xd2931, "48 39 1d", ACTIVE)
expect(0xd2938, "75 19")
target(0xd2948, "48 c7 05", ACTIVE, 4)
expect(0xd294f, "00 00 00 00")

# New service notification sets up a candidate, then signals the condition.
target(0xcf6b6, "48 8d 0d", 0xd272f)
target(0xcf6c0, "e8", 0x7e4a56)
target(0xcf710, "89 0d", 0xa4b498)
target(0xcf716, "48 8d 0d", 0xa4b440)
expect(0xcf71d, "4c 89 74 c1 08")
target(0xcf729, "e8", 0x7e5764)

# Two calling paths open and configure before selecting the device.
expect(0xcf8d5, "49 8b 7e 20 48 8b 07 ff 90 e8 00 00 00")
for op, configure, select, prefix in ((0xcee35, 0xcee4f, 0xceec1, "4c 89 25"),
                                        (0xd16cf, 0xd16e9, 0xd1769, "4c 89 2d")):
    target(op, "e8", 0xcf8bd)
    target(configure, "e8", 0xcf936)
    expect(configure + 5, f"85 c0 74 {select - configure - 9:02x}")
    target(select, prefix, ACTIVE)

# The alternate entry tests the pointer, calls the setup helper and returns zero.
target(0xd1bb4, "48 83 3d", ACTIVE, 1)
expect(0xd1bbb, "00 75 0a")
target(0xd1bc2, "e8", 0xd1568)
expect(0xd1bc8, "31 c0 c3")
target(0xd15a2, "e8", 0xcf233)
target(0xd1628, "e8", 0xd0218)

# Submission can return 1205 before issuing any USB request.
target(0xcd931, "4c 8b 35", ACTIVE)
target(0xcd95e, "b8 b5 04 00 00 4d 85 f6 0f 84", 0xcdac8)
