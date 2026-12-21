#!/usr/bin/env python3
"""Read-only checks for 24H326 USB lifecycle, LE retries and wake (analysis §§16–18)."""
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

# A location-3 scan reset and the subsequent create/cancel operations.
for slot, opcode, mask, length in ((0xac, 0x200c, 0x1a08, 2), (0xd8, 0x2042, 0x2540, 6),
                                   (0xad, 0x200d, 0x1a10, 25), (0xae, 0x200e, 0x1a20, 0)):
    check(struct.unpack_from("<HHH", image, 0xa43360 + 24 * slot + 2) == (opcode, mask, length),
          f"command {slot:#x} opcode {opcode:#x} support {mask:#x} length {length}")
target(0x1f3508, "48 8d 35", 0x1f39ac)
expect(0x1f3513, "bf d8 00 00 00 ba 01 00 00 00")
target(0x1f3525, "e8", 0x146a74)
expect(0x1f352f, "bf ac 00 00 00 ba 01 00 00 00")
target(0x1f353b, "e8", 0x146a74)
target(0x1f3624, "4c 8d 15", 0x1f39ac)
target(0x1f363a, "e8", 0x1b621d)
expect(0x1f39ac, "85 ff 74 0a be 03 00 00 00")
target(0x1f39b5, "e9", 0x1f39f8)
target(0x1f3a35, "48 8d 3d", 0x8a315f)
check(image.startswith(b"Reset scan in LE_Scan:", 0x8a315f), "scan reset log")
for slot, policy, send in ((0x1d51c9, 0x1d51da, 0x1d51f4), (0x1d5d4f, 0x1d5d5a, 0x1d5d72)):
    expect(slot, "bf ad 00 00 00")
    expect(policy, "31 c9" if policy == 0x1d51da else "b9 01 00 00 00")
    target(send, "e8", 0x14f348)
target(0x1d5fe0, "48 8d 35", 0x1d6097)
expect(0x1d5fe7, "bf ae 00 00 00")
target(0x1d5fee, "e8", 0x146a74)

# A guarded opcode / (status == 712) observer precedes ordinary dispatch.
for compare, opcode in ((0x15687e, "0f b7 fb"), (0x156fdc, "44 89 ff")):
    expect(compare, "31 f6 41 81 fe c8 02 00 00 40 0f 94 c6 " + opcode)
    target(compare + 16, "e8", 0x137daa)
target(0x156fff, "e8", 0x15a401)
target(0x157087, "e8", 0x15a4ee)
target(0x137daa, "48 8b 05", 0xa4f820)
expect(0x137df2, "89 df 44 89 f6 41 ff d0")
target(0x49e0e3, "48 8d 3d", 0x49eac0)
target(0x49e0ec, "e8", 0x137b2d)
target(0x137b34, "48 8d 35", 0xa4f820)
target(0x49eb02, "8a 05", 0xa63a58)
expect(0x49eb08, "8d 48 01")
target(0x49eb0b, "88 0d", 0xa63a58)
expect(0x49eb11, "80 f9 0b 73 3b")
target(0x49eb41, "c6 05", 0xa63a58, 1)
expect(0x49eb47, "00")
expect(0x49eb78, "be 8e 02 00 00")
target(0x49eb80, "e8", 0x4a3282)
expect(0x49eb85, "0f 0b")


def rebase(offset, dest):
    # Low 36 bits of an on-disk chained rebase, only for this exact image.
    value, = struct.unpack_from("<Q", image, offset)
    check(not value >> 63 and (value & 0xfffffffff) == dest,
          f"rebase {BASE + offset:#x} -> {BASE + dest:#x}")


# The two USB tables share submission, acquire and release methods.
target(0x120a24, "48 8d 35", 0xa432d0)
target(0x120a30, "e8", 0x1a218e)
for select, table, name, init in ((0x1a29e8, 0xa42df8, 0x86d100, 0xd1568),
                                  (0x1a289f, 0xa42f48, 0x86d980, 0xceccb)):
    target(select, "48 8d 05", table)
    expect(select + 7, "49 89 04 24")
    rebase(table + 8, name)
    rebase(table + 0x10, init)
    rebase(table + 0x30, 0xcd90d)
    rebase(table + 0xa8, 0xd1bb4)
    rebase(table + 0xb0, 0xd1bcb)
target(0xd1742, "e8", 0x7e576a)
target(0x3affe4, "e8", 0x3b01a2)
target(0x3b024d, "e8", 0xcc416)
target(0xcc41b, "e9", 0x120ca0)
target(0x120ca4, "48 8b 05", 0xa432d0)
expect(0x120cab, "48 8b 80 b0 00 00 00")
target(0x3b0048, "e8", 0x3b03ea)
target(0x3b0481, "e8", 0xcc40c)
target(0xcc411, "e9", 0x120c82)
target(0x120c86, "48 8b 05", 0xa432d0)
expect(0x120c8d, "48 8b 80 a8 00 00 00")

# The full-wake release and acquire decisions are conditional.
target(0x2e4c7a, "48 8d 05", 0x9ebae0)
expect(0x2e4c81, "48 89 03")
for slot, dest in ((0xdd8, 0x31e09a), (0xe10, 0x304b8e), (0xe18, 0x304b9c), (0xe20, 0x31e250)):
    rebase(0x9ebae0 + slot, dest)
target(0x31e09e, "e8", 0x1214e7)
expect(0x31e0a3, "85 c0 0f 94 c0")
target(0x1214f1, "8b 05", 0xa43300)
expect(0x3b01d1, "ff 91 20 0e 00 00 3c 04")
expect(0x3b02b4, "3c 05")
expect(0x3b02e2, "3c 06")
expect(0x3b01ea, "be 01 00 00 00 ff 91 10 0e 00 00")
expect(0x304b92, "40 88 b7 d0 04 00 00")
expect(0x304ba0, "8a 87 d0 04 00 00")
expect(0x3b0400, "ff 91 d8 0d 00 00 b3 01 84 c0")
target(0x3b040a, "0f 84", 0x3b051b)
expect(0x3b041b, "ff 91 18 0e 00 00 84 c0")
target(0x3b0423, "0f 84", 0x3b051b)
expect(0x3b050a, "31 f6 ff 91 10 0e 00 00")
for i, (op, name, key) in enumerate(((0x31e287, 0x8bd355, "IOPMSystemSleepType"),
                                     (0x31e2cc, 0x8bd369, "AutoPowerOff Enabled"),
                                     (0x31e2e2, 0x8bd37e, "Standby Enabled"),
                                     (0x31e2f8, 0x8bd38e, "Hibernate Mode"))):
    cf_string = 0xa0d098 + i * 32
    target(op, "48 8d 35", cf_string)
    rebase(cf_string + 16, name)
    check(image.startswith(key.encode() + b"\0", name), key)
