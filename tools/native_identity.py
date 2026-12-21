"""Read the signed 24H326 instruction stream for offline analysis (§25).

The file cache may contain validated edits. Never write the daemon, accept
a raw hash as an exception, or use the reconstructed view as runtime proof.
"""
from hashlib import sha256
from pathlib import Path
import struct

DAEMON = Path("/usr/sbin/bluetoothd")
SIZE = 0x14d7890
ORIGINAL = "ac04987da3792e1f390df3f9aa0da04af78720dfa32039ad8d8fc86cdd96de6a"
HISTORICAL = "f1db0b715b7a6c1093d5e972e868e2b8406b860dc223d4ee07b42073c9c10b45"

# Independent fixture, checked against test_patch_sites --catalog in tests.
# Fat-file offsets. The first eight were deployed with 0.3.1.
CSR = (
    (0xd1a52, "21", "20"),
    (0xd4240, "8d041105000100000fb7c8", "0f1f440000660f1f440000"),
    (0x13f164, "e80bb90000", "b874020000"),
    (0x13f560, "e80fb50000", "b874020000"),
    (0x148bb9, "3dff3f0000773089c1c1e908488d15c45692000fb60c1185c1",
               "488d15d0569200f642160474b1663d004073240fb6cc84040a"),
    (0x149567, "c605fe4c9200010fb6d2488d", "bfcd020000e80e120000eb6d"),
    (0x162c63, "e80c7efeff", "b874020000"),
    (0x162d8b, "e8e47cfeff", "b874020000"),
    (0x65e3dc, "e84b2cfeff", "0f1f440000"),
    (0x65e43c, "e8eb2bfeff", "0f1f440000"),
    (0x6b927c, "4183bc24b0070000040f851d0400004c89e7be01000000e8987cfeff"
               "4183bc24b4070000010f85c10300004c89e7be02000000",
               "418b9c24b00700008d43fe83e0fd75284c89e78d7001e8997cfeff"
               "83fb0274184c89e783bfb4070000010f85bc0300008d73fe"),
    (0xd38c4, "4989fe488d3dd2fe790031c0e8aec91400498b7e20488b07ff90e800000089c3"
               "85c0742081fbc50200e07521498b7608418b5610488d3dc1fe790031c0e87dc9"
               "1400eb2741c70601000000eb10488d3de1fe790089de31c0e862c91400488d3d"
               "fefe790031c0e854c9140089d85b415e5dc3",
               "4889fb488b7f20488b07ff90e800000085c07506c703010000005b415e5dc355"
               "4889e5415653498b5f2050504889df488b034889e6ff5078595a85c075326681"
               "f99188752b4889df488b036a015eff900001000085c07518bf400d0300e86060"
               "71004889df488b0331f6ff9000010000eba8"),
    (0xd3b0d, "0f85dd030000498b7f20488b07488b7588ff507085c00f85c7030000c745cc00"
               "0000000f57c0410f110424498b7f20488b07488db548ffffff488d55ccff90e0"
               "0000004189c585c00f859503000048895d984c8965c06641c747180001664181"
               "7f14ac057522488b45880fb70005707dffff83f8067711b9530000000fa3c173"
               "076641c747180203",
               "754d498b7f20488b07488b7588ff507085c0753b813b120a01007509e8b5fdff"
               "ff85c075238945cc0f57c0410f110424498b7f20488b07488db548ffffff488d"
               "55ccff90e00000004189c585c07405e98f03000048895d984c8965c06641c747"
               "18000166813bac05751d0fb743022d9082000083f806770f6a53590fa3c17307"
               "6641c74718020390"),
)
CSR = tuple((k, bytes.fromhex(a), bytes.fromhex(b)) for k, a, b in CSR)
# Offline only. Pin the exact prior helper separately. The live kext
# never admits a different release as its own replacement.
USB034 = CSR[-2][2].replace(bytes.fromhex("bf400d0300e8"), bytes.fromhex("bf204e0000e8"))
if sha256(USB034).hexdigest() != "21441ef1af76585b84b8e569cf97586a80df15be1aa33b3e5629b67f1ce83f7e":
    raise ValueError("historical USB helper")
BLUE = (
    (0xd17f4, bytes.fromhex("81fa5c0a000074"), bytes.fromhex("81fa5c0a0000eb")),
    (0x1b7cbd, bytes.fromhex("81f96f1700007730"), b"\x90" * 8),
    (0x2ea801, bytes.fromhex("81f9cf07000072"), bytes.fromhex("81f9cf070000eb")),
    (0x320f3d, bytes.fromhex("81f9cf07000072"), bytes.fromhex("81f9cf070000eb")),
    (0x849240, b"Mac-F60DEB81FF30ACF6\0", b"Mac-7BA5B2D9E42DDD94\0"),
)

# Slice base, CodeDirectory absolute offset, length, and full digest. All
# offsets are fixed, so a malformed header cannot redirect the verifier.
DIRECTORIES = (
    (0x4000, 0xa6e734, 0x14ead,
     "73fd548983cae80c90d23d27c632b03d342a0d535517e648c4535c710a58ff64"),
    (0xa90000, 0x14c7fc4, 0x530d,
     "0d79a8c0a330543c2a021994d170d582e9f9c795e6f340396825f54fe8ea1796"),
)


def verify_slots(image):
    for base, pos, size, digest in DIRECTORIES:
        cd = image[pos:pos + size]
        if sha256(cd).hexdigest() != digest:
            raise ValueError(f"CodeDirectory at {pos:#x}")
        hashes, _, _, count, limit, width, _, _, shift = struct.unpack_from(">5I4B", cd, 16)
        for index in range(count):
            off = base + (index << shift)
            end = min(off + (1 << shift), base + limit)
            h = hashes + index * width
            if sha256(image[off:end]).digest() != cd[h:h + width]:
                raise ValueError(f"signed slot at {off:#x}")


def verified_original(raw):
    if len(raw) != SIZE:
        raise ValueError("24H326 file size")
    image = bytearray(raw)
    observed = []
    for off, original, changed in CSR + BLUE:
        if raw.startswith(original, off):
            continue
        if not raw.startswith(changed, off) and not (off == 0xd38c4 and raw.startswith(USB034, off)):
            raise ValueError(f"unknown edit at {off:#x}")
        observed.append(off)
        image[off:off + len(changed)] = original
    if 0xd3b0d in observed and 0xd38c4 not in observed:
        raise ValueError("USB call without helper")
    verify_slots(image)
    if sha256(image).hexdigest() != ORIGINAL:
        raise ValueError("24H326 original whole file")
    # Independently require the old checkers' exact full-file pin, including
    # the fat header, padding and both signatures outside the code slots.
    signed = bytes(image)
    for off, original, changed in CSR[:8] + BLUE:
        image[off:off + len(original)] = changed
    if sha256(image).hexdigest() != HISTORICAL:
        raise ValueError("24H326 historical whole file")
    return signed, observed


def read_x86():
    raw = DAEMON.read_bytes()
    print("Observed cache SHA-256", sha256(raw).hexdigest())
    try:
        original, observed = verified_original(raw)
    except ValueError as error:
        raise SystemExit(f"Mismatch at {error}") from error
    print("Cached edits at", ", ".join(map(hex, observed)) or "none")
    print("PASS 24H326 signed slots and both reconstructed whole-file hashes")
    return original[0x4000:0x4000 + 0xa89ba0]


if __name__ == "__main__":
    read_x86()
