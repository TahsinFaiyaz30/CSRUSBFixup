#!/usr/bin/env python3
"""Check the advertiser mode and HCI trace settings in analysis §22.

Static, read-only checks against the pinned 24H326 system binary. They
show which platform flag selects LE_InitMultipleAdvertising, where Apple
reads its own override, which address type a Mac broadcaster requests,
and how the running daemon re-reads its HCI trace preference. Nothing is
written, no process is contacted and no preference is read or changed.
"""
import hashlib
import struct
from pathlib import Path

BASE = 0x100000000
EXPECTED = "f1db0b715b7a6c1093d5e972e868e2b8406b860dc223d4ee07b42073c9c10b45"
PLATFORM = 0xa625f0      # singleton returned by 0x100338090
CAPABILITY = 0xa625a0    # singleton returned by 0x100337e48
PREFERENCES = 0xa625e0   # singleton returned by 0x100338010
CTOR = 0x2e4c54          # platform constructor, ESI = platform identifier
FACTORY_NEW = 0x2e53cc   # allocation helper that tail-jumps to CTOR


def check(ok, label):
    if not ok:
        raise SystemExit(f"Mismatch at {label}")
    print("PASS", label)


def expect(offset, pattern):
    raw = bytes.fromhex(pattern)
    check(image.startswith(raw, offset), f"{BASE + offset:#x} bytes {pattern}")


def target(offset, prefix, dest, trailing=0):
    tag = bytes.fromhex(prefix)
    operand = offset + len(tag)
    displacement, = struct.unpack_from("<i", image, operand)
    address = operand + 4 + trailing + displacement
    check(image.startswith(tag, offset) and address == dest,
          f"{BASE + offset:#x} -> {BASE + dest:#x}")


def cstring(offset, prefix, text):
    tag = bytes.fromhex(prefix)
    displacement, = struct.unpack_from("<i", image, offset + len(tag))
    address = offset + len(tag) + 4 + displacement
    check(image.startswith(tag, offset) and image.startswith(text.encode() + b"\0", address),
          f"{BASE + offset:#x} string {text!r}")


def cfstring(offset, prefix, text):
    tag = bytes.fromhex(prefix)
    displacement, = struct.unpack_from("<i", image, offset + len(tag))
    address = offset + len(tag) + 4 + displacement
    _, _, pointer, length = struct.unpack_from("<QQQQ", image, address)
    pointer &= 0xfffffffff  # chained rebase in this exact image
    check(image.startswith(tag, offset) and length == len(text) and
          image[pointer:pointer + length] == text.encode(),
          f"{BASE + offset:#x} CFString {text!r}")


def slot(vtable, offset, dest):
    value, = struct.unpack_from("<Q", image, vtable + offset)
    check(not value >> 63 and (value & 0xfffffffff) == dest,
          f"vtable {BASE + vtable:#x}+{offset:#x} -> {BASE + dest:#x}")


def supports_multiple(identifier):
    """Python model of 0x1002e4ccd..0x1002e4d11, before any override."""
    u32 = lambda v: v & 0xffffffff
    if u32(identifier - 0x7d0) < 0x7d0:
        return True
    excluded = u32(identifier - 1) >= 0x7cf or identifier == 9
    outside = u32(identifier - 0x1388) >= 0x3e9
    return not (excluded and outside)


fat = Path("/usr/sbin/bluetoothd").read_bytes()
check(hashlib.sha256(fat).hexdigest() == EXPECTED, "24H326 whole file")
image = fat[0x4000:0x4000 + 0xa89ba0]

# Three singletons used below.
target(0x33809a, "48 8b 05", PLATFORM)
target(0x33811b, "4c 89 35", PLATFORM)
target(0x337e52, "48 8b 05", CAPABILITY)
target(0x33802b, "48 8b 05", PREFERENCES)
target(0x338062, "e8", 0x3086c0)

# The factory builds the platform object. The final fallback passes 1.
expect(0x338825, "be 01 00 00 00")
target(0x33882a, "e8", FACTORY_NEW)
expect(0x3387c1, "be 18 00 00 00")
target(0x3387c6, "e8", FACTORY_NEW)
target(0x338189, "e8", FACTORY_NEW)
expect(0x338184, "be 70 17 00 00")
target(0x2e53d1, "e9", CTOR)

# Default multiple-advertising flag at +0xA0 from the platform identifier.
expect(0x2e4c61, "41 89 f6")
expect(0x2e4ccd, "41 8d 8e 30 f8 ff ff")
expect(0x2e4ce1, "81 f9 d0 07 00 00 72 28")
expect(0x2e4ce9, "41 8d 46 ff 3d cf 07 00 00 0f 93 c0 41 83 fe 09 0f 94 c1 08 c1 "
                 "41 8d 86 78 ec ff ff 3d e9 03 00 00 0f 93 c0 84 c1 75 07")
expect(0x2e4d11, "c6 83 a0 00 00 00 01")
check(all(supports_multiple(i) for i in (1, 0x15, 0x16, 0x17, 0x18, 0x7cf, 0x7d0, 0xf9f, 0x1388, 0x1770)),
      "Mac and listed platform identifiers default to multiple advertising")
check(not any(supports_multiple(i) for i in (0, 9, 0xfa0, 0x1387, 0x1771)),
      "identifiers 0, 9, 0xFA0, 0x1387 and 0x1771 default to a single instance")

# Apple's own override, LE / SupportsMultipleAdvertising, replaces +0xA0.
target(0x2e4d1c, "e8", 0x338010)
cstring(0x2e4d24, "48 8d 35", "LE")
cstring(0x2e4d34, "48 8d 35", "SupportsMultipleAdvertising")
expect(0x2e4d56, "ff 50 48")
expect(0x2e4d7a, "45 84 ff 74 64")
cstring(0x2e4dc3, "48 8d 0d", "Warning: Overriding Multiple Advertising support - %{public}s")
expect(0x2e4dda, "8a 45 bf 88 83 a0 00 00 00")

# Preference reader slot +0x48 uses the debug domain and accepts YES/NO.
target(0x30844a - 7, "48 8d 05", 0x9ed7f0)
slot(0x9ed7f0, 0x00, 0x30ab3c)
slot(0x9ed7f0, 0x48, 0x30fc6c)
cfstring(0x30fcbf, "48 8d 35", "com.apple.MobileBluetooth.debug")
target(0x30fcc9, "e8", 0x7e4672)
for offset, word in ((0x30fd83, "TRUE"), (0x30fd9c, "YES"), (0x30fdb9, "FALSE"), (0x30fdd4, "NO")):
    cfstring(offset, "48 8d 15", word)

# LeBroadcaster reads +0xA0 once. Zero logs and selects mode 1.
target(0x617488, "e8", 0x338090)
expect(0x61748d, "80 b8 a0 00 00 00 00 75 4a")
cstring(0x6174bf, "48 8d 0d", "Using a single advertising instance")
expect(0x6174d6, "c7 83 88 00 00 00 01 00 00 00")
expect(0x61723e, "c7 83 88 00 00 00 00 00 00 00")

# stackDidStart: mode 0 or 2 asks for multiple advertising (EDX).
target(0x618976, "e8", 0x337e48)
expect(0x618981, "ff 91 b8 01 00 00")
expect(0x618990, "f7 83 88 00 00 00 fd ff ff ff 0f 94 c2 34 01 0f b6 c0 8d 3c 40")
target(0x6189b1, "e8", 0x1e8916)
target(0x1e89ef, "0f 84", 0x1e8a7a)
target(0x1e8a18, "e8", 0x1c767a)
cstring(0x1e8a3e, "48 8d 3d", "LE_InitMultipleAdvertising failed with status %!")
target(0x1e8a7a, "e8", 0x1e88c1)
target(0x1e8a8b, "48 8d 3d", 0x1e8b9e)
target(0x1e8a9a, "e8", 0x21cb23)

# Address type is 3 unless the device class is AppleTV.
target(0x3a0d5c, "48 8d 05", 0x9f1828)
slot(0x9f1828, 0x1b8, 0x3a2e1a)
target(0x3a2e24, "8a 05", 0xa62768)
cfstring(0x3a2e3b, "48 8d 3d", "AppleTV")
target(0x3a2e47, "88 05", 0xa62768)

# Completion: nonzero status leaves +0x29 clear, success sets mode and ready.
expect(0x625e2f, "85 f6 0f 85")
expect(0x625e50, "41 80 fe 01 b8 02 00 00 00 83 d8 00 44 88 b3 00 69 00 00 89 83 88 00 00 00")
expect(0x625ee0, "c6 43 29 01")

# HCI tracing: HCITraces / HCIFileTraces, reloaded on a Darwin notification.
cstring(0x308a17, "48 8d 35", "HCITraces")
cstring(0x308a27, "48 8d 35", "StackDebugEnabled")
expect(0x308a6b, "80 7d af 01 75 08 b0 01 41 88 07 41 88 06")
cstring(0x308aa2, "48 8d 35", "HCILiveTraces")
cstring(0x308af5, "48 8d 35", "HCIFileTraces")
expect(0x308b14, "4c 89 f1 ff 50 48")
cstring(0x308ba7, "48 8d 0d", "liveTracing:%{public}s fileTracing:%{public}s hciLiteLogging:%{public}s")
cstring(0x308856, "48 8d 3d", "com.apple.MCX._managementStatusChangedForDomains")
cstring(0x3088a1, "48 8d 3d", "com.apple.bluetooth.prefsChanged")
target(0x3088a8, "e8", 0x7e5386)
target(0x308887, "48 8d 05", 0x308c2b)
cstring(0x308c63, "48 8d 0d", "Root prefs changed")
expect(0x308c7a, "48 8b 03 48 89 df ff 10")
# LE Read Supported States (analysis §23): stored as eight bytes, but only
# single-state bits of byte 0 are ever tested. No combination bit is read.
STATES = 0xa58aa8
target(0x146569, "e8", 0x1e5eda)
cstring(0x14656f, "48 8d 35", "initCmdReadLeSupportedStatesCB")
target(0x1e5ee1, "48 89 05", STATES)
for offset, bit in ((0x1e72ed, 0x20), (0x1e7bf0, 0x04), (0x1e7ed2, 0x02),
                    (0x1e7f38, 0x01), (0x1e7f9e, 0x08), (0x1e95ed, 0x40)):
    target(offset, "f6 05", STATES, trailing=1)
    check(image[offset + 6] == bit, f"{BASE + offset:#x} tests states byte 0 mask {bit:#04x}")
# The only other uses: a diagnostic log of all eight bytes and a reset.
cstring(0x1e86d2, "48 8d 3d", "supportedStates:%@ ADFlags:%x LeRoles:%x LeCurrentAddressType:%x discoveryType:%x\n")
target(0x1e86d9, "48 8d 35", STATES)
expect(0x1e86e0, "ba 08 00 00 00")
expect(0x1eaa9e, "31 db")
target(0x1eaaa0, "48 89 1d", STATES)
# Connection scan override and the six-second cancel (analysis §23, results §39).
# LE / IsConnectionScanOverriden (bool reader +0x48), then ConnectionScanInterval
# and ConnectionScanWindow (integer reader +0x58), stored at +0x436 and +0x434.
slot(0x9ed7f0, 0x58, 0x3101b4)
cstring(0x634279, "48 8d 35", "IsConnectionScanOverriden")
expect(0x6342a1, "ff 50 48")
cstring(0x63432f, "48 8d 35", "ConnectionScanInterval")
expect(0x634351, "ff 50 58")
expect(0x634389, "66 44 89 a3 36 04 00 00")
cstring(0x6343e8, "48 8d 35", "ConnectionScanWindow")
expect(0x63440a, "ff 50 58")
expect(0x634442, "66 44 89 a3 34 04 00 00")
# On fast-timer expiry both branches cancel the pending connection through
# 0x10063d02c: unchanged parameters reduce connection timing, changed ones
# cancel for scan parameters. Parameter comparison is 0x1001d5e7e.
target(0x65a20e, "e8", 0x1d5e7e)
target(0x65a223, "0f 84", 0x65a3e3)
target(0x1d5e82, "80 3d", 0xa588e0, trailing=1)
check(image[0x1d5e88] == 1, "comparison requires a connection in progress")
cstring(0x65a3bc, "48 8d 0d", "Reducing connection timing for current connections")
target(0x65a3dc, "e8", 0x63d02c)
cstring(0x65a41c, "48 8d 0d", "Cancelling connections due to connection scan params: window - 0x%x, interval - 0x%x")
target(0x65a43c, "e8", 0x63d02c)
print("OK")
