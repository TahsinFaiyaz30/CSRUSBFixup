#!/usr/bin/env python3
"""Read-only checks for 24H326 USB lifecycle, LE retries and wake (analysis §§16–19)."""
import runpy
from pathlib import Path
import struct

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


image = runpy.run_path(str(Path(__file__).with_name("native_identity.py")))["read_x86"]()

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

# The connectionCancelCb log gives names to these four stack flags.
pending, restart, cancel, deferred = 0xa588e0, 0xa58905, 0xa588e1, 0xa58908
for op, pattern, dest in ((0x1d60d0, "0f b6 35", pending), (0x1d60d7, "0f b6 15", restart),
                          (0x1d60de, "0f b6 0d", cancel), (0x1d60e5, "44 0f b6 05", deferred)):
    target(op, pattern, dest)
target(0x1d60ed, "48 8d 3d", 0x89c06b)
check(image.startswith(b"connectionCancelCb lConnectionInProgress", 0x89c06b), "cancel trace")
target(0x1d5333, "80 3d", pending, 1)
expect(0x1d534b, "bb 1d 05 00 00")
target(0x1d5395, "80 3d", cancel, 1)
expect(0x1d53ad, "bb 27 05 00 00")
expect(0x1d5d7d, "85 c0 8b 4d a0 8a 55 10 74 4f")
target(0x1d5dd6, "c6 05", pending, 1)
expect(0x1d5ddc, "01")
target(0x1d5ff3, "85 c0 0f 84", 0x1d6083)
target(0x1d6083, "c6 05", cancel, 1)
expect(0x1d6089, "01")
target(0x1d614b, "81 fb c8 02 00 00 75 4b 80 3d", cancel, 1)
target(0x1d615c, "80 3d", deferred, 1)
target(0x1d6163, "0f 84", 0x1d62c6)
target(0x1d62e5, "48 8d 3d", 0x1da90c)
target(0x1da9b8, "e8", 0x1d6097)
target(0x1d619e, "31 c0 88 05", cancel)
target(0x1d61a6, "88 05", deferred)
expect(0x1d61ac, "81 fb be 02 00 00 74 1a 85 db")
target(0x1d61be, "80 3d", pending, 1)
expect(0x1d61c4, "00 75 bb")
target(0x1d6182, "c6 05", restart, 1)
target(0x1d6194, "e8", 0x1e4c1e)

# With restart clear, failed LE completions drop pending and report up.
target(0x1d8517, "80 3d", restart, 1)
target(0x1d856d, "31 c0 88 05", pending)
target(0x1d8575, "88 05", restart)
expect(0x1d858a, "41 8d 85 42 fd ff ff 83 f8 0b")
target(0x1d859a, "48 8d 0d", 0x1d8cf4)
for status, handler in ((702, 0x1d85f9), (709, 0x1d85ae), (712, 0x1d85f9)):
    delta, = struct.unpack_from("<i", image, 0x1d8cf4 + 4 * (status - 702))
    check(0x1d8cf4 + delta == handler, f"LE result {status} -> {BASE + handler:#x}")
target(0x1d8606, "e9", 0x1d8aef)
target(0x1d8aef, "e8", 0x1e3bc1)

# Cancelled (3) and ordinary failure have different reissue decisions.
target(0x650697, "48 8d 0d", 0x986c60)
expect(0x6506d3, "83 b8 60 03 00 00 03")
expect(0x6506ea, "41 81 fe be 02 00 00 74 15")
target(0x650ab3, "31 f6 e8", 0x63d71a)
target(0x650bbe, "4c 63 b7 a0 03 00 00 4d 85 f6 0f 84", 0x650dfc)
target(0x650bac, "41 81 fe c5 02 00 00 0f 84", 0x650db9)
target(0x650cf7, "41 81 fe c9 02 00 00 0f 84", 0x650db9)
target(0x650d04, "41 81 fe c7 02 00 00 0f 85", 0x650f7e)
expect(0x650de6, "c6 87 29 04 00 00 01 45 31 ed")
target(0x651024, "31 f6 e8", 0x63d71a)
expect(0x651039, "41 b5 01")
target(0x651051, "41 81 fe be 02 00 00 0f 95 c1 08 c1 0f 85", 0x6536ca)
expect(0x65370a, "4c 63 b0 a0 03 00 00 4d 85 f6 74 30")
expect(0x653746, "45 84 ed 74 1a")
for process_list in (0x650dfc, 0x653752):
    target(process_list, "e8", 0x64d1f4)
    target(process_list + 12, "e8", 0x64b4b0)
expect(0x64b59b, "80 bb 29 04 00 00 01 75 39")
expect(0x6579fa, "c6 80 29 04 00 00 00")
target(0x657a93, "e8", 0x64b4b0)
target(0x64ba0d, "48 8d 0d", 0x98c680)
target(0x64c01c, "e8", 0x1e95cf)
target(0x1e9729, "e8", 0x1d5304)
target(0x64c041, "45 85 f6 0f 84", 0x64c25f)
target(0x64c2a2, "be 01 00 00 00 e8", 0x63d71a)

# Analysis §27. Verify the original LeObserver callbacks before any edit.
target(0x69cf76, "48 8d 35", 0xa054d8)
for index, (pointer, name) in enumerate(((0x8e3cd4, "Stopped"), (0x8b857c, "Idle"),
                                         (0x8e3cdc, "Starting"), (0x8dbda8, "Scanning"),
                                         (0x8e3ce5, "Stopping"))):
    rebase(0xa054d8 + index * 8, pointer)
    check(image.startswith(name.encode() + b"\0", pointer), f"scan state {index} {name}")
expect(0x69cfe3, "41 89 9e b0 07 00 00")
target(0x69c330, "8b87b0070000 83e0fd 83f801 7509 400fb6f6 e9", 0x6af668)
expect(0x69c38d, "31c0 4883c408 5b 5d c3")
target(0x6ac0c5, "e8", 0x69c330)
target(0x6ad117, "e8", 0x69c330)
target(0x6b0a75, "4889df be02000000 e8", 0x69cf30)
target(0x6af63c, "be03000000 e8", 0x69cf30)
target(0x6b5212, "83bfb007000000 0f84", 0x6b52b9)
target(0x6b521f, "4189f6 4989fc 85f6 0f84", 0x6b5302)
target(0x6b5248, "4489f7 4c89fe e8", 0x7decf8)
target(0x6b5253, "4181fec8020000 0f85", 0x6b56cf)
target(0x6b5270, "84c0 7408 4c89f7 e8", 0x7ded52)
target(0x6b527c, "4183bc24b007000004 0f85", 0x6b56a8)
target(0x6b528b, "4c89e7 be01000000 e8", 0x69cf30)
target(0x6b5298, "4183bc24b407000001 0f85", 0x6b5668)
target(0x6b52a7, "4c89e7 be02000000 e8", 0x6b5a0a)
target(0x6b52b4, "e9", 0x6b56a8)
target(0x6b5668, "4c89e7 31f6 e8", 0x6b5a0a)
expect(0x6b56a8, "488b05596e3200 488b00 483b45d0 7512 4881c4d8000000 5b415c415d415e415f5dc3")
target(0x6b5b3e, "4889df 31f6 e8", 0x69c330)
