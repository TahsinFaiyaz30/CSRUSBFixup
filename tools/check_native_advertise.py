#!/usr/bin/env python3
"""Check the advertising control flow in docs/bluetoothd-analysis.md §§12–13, 20–21.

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


def short_branch(offset, opcode, dest):
    delta, = struct.unpack_from("b", image, offset + 1)
    check(image[offset] == opcode and offset + 2 + delta == dest,
          f"{BASE + offset:#x} short branch -> {BASE + dest:#x}")


def rotation_flag(offset, value):
    target(offset, "c6 05", 0xa5f3a9, trailing=1)
    expect(offset + 6, f"{value:02x}")


# The start and stop paths consult a busy flag. It is not a success flag.
rotation_flag(0x1e908c, 1)
target(0x1eb0dc, "8a 05", 0xa5f3a9)
for call, busy in ((0x1c5d2f, 0x1c5d47), (0x1c696d, 0x1c6985)):
    target(call, "e8", 0x1eb041)
    expect(busy, "bb e9 0f 00 00")
short_branch(0x1c5d36, 0x74, 0x1c5d86)
short_branch(0x1c6974, 0x74, 0x1c69cf)

# The real completion saves the result but clears the byte before testing it.
expect(0x1ec358, "89 fb")
rotation_flag(0x1ec364, 0)
expect(0x1ec36b, "85 db")
short_branch(0x1ec36d, 0x74, 0x1ec3b0)
short_branch(0x1ec380, 0x74, 0x1ec3b0)
short_branch(0x1ec3c4, 0xeb, 0x1ec3b0)
target(0x1ec3b0, "e8", 0x1e5d31)

# The non-command path has its own timer. Both its callback and setup failure
# also clear the byte and notify the same listeners.
short_branch(0x1e9211, 0x74, 0x1e922e)
short_branch(0x1e922c, 0xeb, 0x1e92a1)
target(0x1e922e, "48 8d 3d", 0x1ec337)
target(0x1e923b, "e8", 0x21cb23)
rotation_flag(0x1ec345, 0)
target(0x1ec34d, "e9", 0x1e5d31)
rotation_flag(0x1e9295, 0)
target(0x1e929c, "e8", 0x1e5d31)

# The broadcaster registers a listener which reads the host's address array.
target(0x6190f4, "48 8d 3d", 0x619156)
target(0x6190fb, "e8", 0x1e5c42)
target(0x1e5c49, "0f b7 05", 0xa58a08)
target(0x1e5cc8, "48 8d 0d", 0xa58a10)
target(0x1e5d31, "66 83 3d", 0xa58a08, trailing=1)
target(0x1e5d44, "4c 8d 35", 0xa58a10)
expect(0x1e5d4e, "49 8b 04 de")
expect(0x1e5d65, "ff d0")
target(0x619178, "e8", 0x1ea4ee)
target(0x1ea4f2, "0f b6 05", 0xa5f348)
expect(0x1ea4f9, "48 8d 0c c5 00 00 00 00 48 29 c1")
target(0x1ea504, "48 8d 05", 0xa5f350)
target(0x1e88c5, "0f b6 05", 0xa5f348)
target(0x1e88e1, "48 8d 3d", 0xa5f350)

# Example of a synchronous refusal without a callback. This clone advertises
# the bit, so this path alone does not explain the observed startup failure.
expect(0xa43360 + 24 * 0xa5 + 2, "05 20 10 19 06 00")
expect(0x1e921d, "bf a5 00 00 00 48 89 da 31 c0")
expect(0x146be1, "0f b7 40 04 41 bc 74 02 00 00")
target(0x146c06, "85 c1 0f 84", 0x146dbb)
expect(0x146dbb, "48 8b 05 46 57 89 00 48 8b 00 48 3b 45 d8 75 1d 44 89 e0")
expect(0x146dce, "48 81 c4 20 01 00 00 5b 41 5c 41 5e 41 5f 5d c3")
target(0x1e92a1, "e8", 0x1551c3)
expect(0x1e92a6, "48 8b 05 5b 32 7f 00")

# 0x2005 is a non-vendor command. During a stack halt a false policy
# result can leave a zero sender return before any completion is queued.
target(0x146c7a, "e8", 0x1312de)
target(0x1312e2, "8a 05", 0xa4f60a)
expect(0x146c81, "74 57 41 0f b7 47 02 3d 00 fc 00 00 75 30")
target(0x146cca, "e8", 0x15330f)
target(0x146ccf, "45 31 e4 84 c0 0f 84", 0x146dbb)
target(0x153313, "48 8b 05", 0xa4fa00)
expect(0x153329, "5d ff e0 31 c0 5d c3")
target(0x08db86, "48 8d 3d", 0x08dd38)
target(0x08db91, "e9", 0x153302)
target(0x153306, "48 89 3d", 0xa4fa00)
target(0x08dd62, "48 8d 05", 0x844610)
expect(0x08dd69, "66 44 39 24 88 75 24")
expect(0x08dd94, "48 83 f9 0b 48 8d 51 01 0f 92 c3 48 89 d1 48 83 fa 0c 75 c1")
expect(0x08de4d, "80 e3 01 89 d8")
allowed = [struct.unpack_from("<H", image, 0x844610 + 4 * i)[0] for i in range(12)]
check(allowed == [0xc03, 0xc01, 0xc63, 0x2001, 0xfc1a] + [0xfc5d] * 2 + [0xfdd0] * 5,
      "no Set Random Address in halted-stack opcode list")

# Same command queue entry for the two sender families.
expect(0x146d06, "4c 89 75 98")
target(0x146db3, "e8", 0x152d3a)
expect(0x146db8, "41 89 c4")
target(0x14f630, "e8", 0x152d3a)
expect(0x1e922c, "eb 73")
target(0x153348, "88 1d", 0xa4f9f4)
target(0x152d79, "80 3d", 0xa4f9f4, trailing=1)
target(0x152d7f, "01 0f 85", 0x152ea3)
target(0x152f5d, "48 8d 3d", 0x884c91)
check(image.startswith(b"OI_HCICmdQueue_AddCommand failed, BT_MAC_IN_DARK_SLEEP_MODE", 0x884c91),
      "dark sleep refusal")
expect(0x152f8e, "bb 7c 0e 00 00")
target(0x3b00af, "31 ff e8", 0x153330)
target(0x3b0883, "0f b6 bb 29 05 00 00 e8", 0x153330)
target(0x3b0b72, "31 ff e8", 0x153330)
target(0x152ea3, "8b 05", 0xa4f9ec)
expect(0x152ecd, "39 c8 75 12")
target(0x152ed4, "e8", 0x0d6fbe)
expect(0x152ed9, "bb 63 02 00 00")
target(0x152f1b, "89 05", 0xa4f9ec)
expect(0x152f2f, "31 db")
target(0x152f31, "80 3d", 0xa4f9e8, trailing=1)
expect(0x152f37, "01 75 59")
target(0x152f3a, "80 3d", 0xa6a301, trailing=1)
expect(0x152f40, "00 74 50")
target(0x152f43, "e8", 0x152fc1)
expect(0x152fa3, "89 d8")
target(0x15302e, "e8", 0x15a0e7)
target(0x153033, "85 c0 0f 85", 0x15328f)
target(0x1532e9, "bf 7b 02 00 00 48 89 c6 e8", 0x0d5b40)

# The callback for 0x2005 is shared by genuine events and local cleanup.
# Check the selected wrapper, record layout, real event match and local
# error paths independently. A callback argument of zero is ambiguous.
for idx in (0xa5, 0xa6, 0xa8, 0xa9, 0xaa):
    slot = 0xa43360 + 24 * idx
    opcode, = struct.unpack_from("<H", image, slot + 2)
    check(opcode == 0x2000 + idx - 0xa0 and image[slot + 0x12] == 0,
          f"0x{opcode:04x} descriptor selects return format zero")
expect(0x146b03, "49 89 f6")
expect(0x146ce9, "c6 45 88 0e 41 0f b7 47 02 66 89 45 84 66 89 5d 86")
target(0x146d43, "e8", 0x14ef50)
expect(0x146d48, "48 89 45 90")
expect(0x14ef54, "0f b6 47 12")
target(0x14ef5e, "48 8d 0d", 0x14f26c)
table(0x14f26c, 0, 0x14ef6e)
target(0x14ef6e, "48 8d 05", 0x14fa0a)
expect(0x14fa0a, "55 48 89 e5 5d ff e6")

# Command Complete response with status byte, matched to an expected event.
expect(0x15a1c4, "b8 5b 02 00 00 66 39 d1 74 38")
expect(0x15a1da, "c1 e6 05 41 0f 10 06 41 0f 10 4e 10")
target(0x15a1ff, "e8", 0x15a23e)
target(0x156fad, "0f 86", 0x157123)
target(0x156fc3, "0f b6 3c 02 e8", 0x19564b)
target(0x19565e, "48 8d 0d", 0x845dd8)
statuses = struct.unpack_from("<67I", image, 0x845dd8)
check(statuses[0] == 0 and all(statuses[1:]) and statuses[0x12] == 718,
      "in-range controller status zero is unique, invalid parameters maps to 718")
expect(0x156fcc, "41 89 c6")
target(0x156fff, "e8", 0x15a401)
target(0x15a40d, "bf 0e 00 00 00 5d e9", 0x15a418)
expect(0x15a455, "46 38 6c 23 fd 74 07 46 38 6c 23 fe 75 38")
expect(0x15a463, "66 42 39 54 23 f9 75 30 41 81 fe 00 fc 00 00 72 3e")
target(0x15a4d3, "e8", 0x15a062)
target(0x15a4d8, "e8", 0x15a23e)
expect(0x15705c, "48 8b 75 98 48 8d 95 c0 fd ff ff 44 89 f7 ff 55 90")

# Queued and expected records can also be drained with a local error.
target(0x143476, "e8", 0x152c56)
target(0x14347b, "e8", 0x15a5b4)
target(0x152c86, "bf 81 00 00 00 e8", 0x157ac4)
target(0x15a5da, "bf 81 00 00 00 e8", 0x157ac4)
target(0x15a333, "48 8d 3d", 0x15a638)
target(0x15a642, "bf 6d 02 00 00 48 89 de e8", 0x157ac4)
target(0x153208, "e8", 0x157ac4)
expect(0x157ad6, "48 89 f3 41 89 fe")
expect(0x157c3b, "84 c0 74 54")
target(0x157c93, "41 81 fe 6d 02 00 00 0f 85", 0x157e86)
target(0x157e8b, "41 83 ff 0e 0f 84", 0x157f1d)
target(0x157f49, "0f b7 7b 06 e8", 0x19550d)
target(0x195529, "48 8d 0d", 0xa43360)
expect(0x157f52, "31 c9 80 78 12 00 44 0f 44 f1")
expect(0x157f5c, "48 8b 73 18 44 89 f7 4c 89 fa ff 53 10")
