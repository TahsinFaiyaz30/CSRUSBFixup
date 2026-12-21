#!/usr/bin/env python3
"""Check the advertising control flow in docs/bluetoothd-analysis.md §12.

Reads only the known 24H326 system binary. Offsets below are relative to
the x86_64 slice. No live process, USB access, or modification is involved.
"""
import hashlib
import struct
from pathlib import Path

BASE = 0x100000000
EXPECTED = "f1db0b715b7a6c1093d5e972e868e2b8406b860dc223d4ee07b42073c9c10b45"


def check(ok, label):
    if not ok:
        raise SystemExit(f"Mismatch at {label}")
    print("PASS", label)


def expect(offset, pattern):
    raw = bytes.fromhex(pattern)
    check(image.startswith(raw, offset), f"{BASE + offset:#x} bytes {pattern}")


def target(offset, prefix, dest, trailing=0, adjust=0):
    """Check opcode, signed rel32 operand and any extra field offset."""
    tag = bytes.fromhex(prefix)
    operand = offset + len(tag)
    displacement, = struct.unpack_from("<i", image, operand)
    address = operand + 4 + trailing + displacement + adjust
    check(image.startswith(tag, offset) and address == dest,
          f"{BASE + offset:#x} -> {BASE + dest:#x} (field offset {adjust:#x})")


def table(base, slot, expected):
    delta, = struct.unpack_from("<i", image, base + 4 * slot)
    check(base + delta == expected, f"table {BASE + base:#x}[{slot}] -> {BASE + expected:#x}")


fat = Path("/usr/sbin/bluetoothd").read_bytes()
check(hashlib.sha256(fat).hexdigest() == EXPECTED, "24H326 whole file")
image = fat[0x4000:0x4000 + 0xa89ba0]

# External dongle identity and chipset accessor.
expect(0x1a27a1, "31 ff")
target(0x1a27a3, "e8", 0x134975)
target(0x134979, "89 3d", 0xa6a228)
table(0x31b2a8, 0, 0x31b0fb)
target(0x31b0fb, "48 8d 05", 0x8bd0d6)
check(image.startswith(b"THIRD_PARTY_DONGLE\0", 0x8bd0d6), "chipset zero")

# The broadcaster selects and calls the GAP initialization path.
expect(0x618990, "f7 83 88 00 00 00 fd ff ff ff 0f 94 c2")
target(0x6189a5, "48 8d 0d", 0x618d68)
target(0x6189b1, "e8", 0x1e8916)
target(0x1e89ef, "0f 84", 0x1e8a7a)
target(0x1e8a11, "48 8d 3d", 0x1e87e1)
target(0x1e8a18, "e8", 0x1c767a)

# The stored callback survives the unsupported-chipset return.
target(0x1c7687, "48 83 3d", 0xa57a70, 1)
expect(0x1c76a0, "bb 98 01 00 00")
target(0x1c7711, "4c 89 3d", 0xa57a70)
target(0x1c7718, "80 3d", 0xa57a11, 1)
target(0x1c771f, "0f 85", 0x1c7d9b)
expect(0x1c7d9b, "bb 98 00 00 00")
target(0x1c7da0, "e8", 0x1eb0fe)
target(0x1c7da7, "0f 84", 0x1c76ed)
target(0x1eb112, "48 8d 05", 0xa6a228, adjust=0x50)
expect(0x1eb119, "8b 40 50 85 c0 0f 95 c1 3d 70 17 00 00 0f 95 c0 20 c8")

# The alternate path schedules the completion separately from address setup.
target(0x1e8a7a, "e8", 0x1e88c1)
target(0x1e88f0, "e8", 0x1e8fb8)
target(0x1e8a7f, "4c 89 35", 0xa5f388)
target(0x1e8a8b, "48 8d 3d", 0x1e8b9e)
target(0x1e8a9a, "e8", 0x21cb23)
target(0x1e8ba2, "48 8b 05", 0xa5f388)
expect(0x1e8ba9, "31 ff 31 f6 31 d2 5d ff e0")

# Type 3 selects the private address formatter. The actual command is asynchronous.
target(0x1e9e6a, "48 8d 0d", 0x1ea220)
table(0x1ea220, 3, 0x1ea001)
expect(0x1ea059, "24 3f 0c 40")
target(0x1e9216, "48 8d 35", 0x1ec352)
target(0x1e9227, "e8", 0x146a74)

# The block handles a status and updates the readiness flag used by both consumers.
target(0x618d99, "48 8d 0d", 0x626089)
target(0x6260b0, "e9", 0x625e12)
target(0x625e31, "0f 85", 0x625fb1)
expect(0x625ee0, "c6 43 29 01")
expect(0x619aea, "80 7b 29 00 74 45")
expect(0x61e212, "44 8a 70 29")
