#!/usr/bin/env python3
"""Verify the built bundle and the exact x86_64 CodeDirectory without modifying either."""
import argparse
import hashlib
from pathlib import Path
import plistlib
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CD = '73fd548983cae80c90d23d27c632b03d342a0d535517e648c4535c710a58ff64'
DAEMON = Path('/usr/sbin/bluetoothd')
PAGE = 4096


def require(test, message):
    if not test:
        raise SystemExit('FAILED: ' + message)


def run(*args):
    return subprocess.check_output([str(a) for a in args], text=True).strip()


def directory(data):
    magic, count = struct.unpack_from('>II', data)
    require(magic == 0xCAFEBABE, 'unexpected fat header')
    slices = [struct.unpack_from('>5I', data, 8 + 20 * i) for i in range(count)]
    x86, = [(offset, size) for cpu, _, offset, size, _ in slices if cpu == 0x01000007]
    offset, size = x86
    require(offset == 0x4000 and size == 0xa89ba0, 'unexpected slice layout')
    image = data[offset:offset + size]
    n = struct.unpack_from('<I', image, 16)[0]
    pos = 32
    for _ in range(n):
        cmd, length = struct.unpack_from('<II', image, pos)
        if cmd == 0x1d:  # LC_CODE_SIGNATURE
            start, sc_size = struct.unpack_from('<II', image, pos + 8)
            break
        pos += length
    else:
        raise SystemExit('FAILED: no signature')
    sc = image[start:start + sc_size]
    magic, _, blobs = struct.unpack_from('>III', sc)
    require(magic == 0xFADE0CC0, 'unexpected signature format')
    slots = dict(struct.unpack_from('>II', sc, 12 + i * 8) for i in range(blobs))
    cd = sc[slots[0]:]
    magic, length, _, _, hashes, _, _, ncode, _, hsize, kind, _, shift = struct.unpack_from('>9I4B', cd)
    require(magic == 0xFADE0C02 and hashlib.sha256(cd[:length]).hexdigest() == CD,
            'unverified CodeDirectory')
    require((ncode, hsize, kind, shift) == (2667, 32, 2, 12), 'unexpected page table')
    return offset, image, cd[hashes:hashes + ncode * hsize]


def signed_pages(binary):
    # Also validate every signed code slot, both whole-file pins, and
    # complete helper/call combinations before checking a different release.
    import runpy
    identity = runpy.run_path(str(ROOT/"tools/native_identity.py"))
    data, _ = identity["verified_original"](DAEMON.read_bytes())
    base, image, hashes = directory(data)
    pages = set()
    data = bytearray(data)
    sites = run(ROOT/'build/test_patch_sites', '--catalog').splitlines()
    require(len(sites) == 13, 'unexpected site count')
    contexts = []
    for line in sites:
        name, off, length, edit, orig, changed = line.split()
        off, length, edit = int(off), int(length), int(edit)
        orig, changed = bytes.fromhex(orig), bytes.fromhex(changed)
        limits = {"usb-start-helper": (0xd38bd, 144, 7, 114),
                  "usb-start-cycle": (0xd3ae7, 182, 38, 136)}
        valid = ((off, length, edit, len(orig)) == limits[name] if name in limits else 0 < length <= 80)
        require(valid and 0 <= edit < length and 0 < len(orig) <= length-edit
                and base <= off <= base + len(image) - length and off % PAGE + length <= PAGE,
                name + ' invalid context range')
        pos = off + edit
        require(len(orig) == len(changed) and data[pos:pos+len(orig)] in (orig, changed),
                name + ' unexpected edit bytes')
        data[pos:pos+len(orig)] = orig  # private copy only, then verify the signed page below
        contexts.append((name, off, length))
        require(name.encode() + b'\0' in binary and changed in binary, name + ' missing from kext')
        pages.add(off - off % PAGE)
    require(len(pages) == 9 and len({c[0] for c in contexts}) == len(sites), 'wrong page or site set')
    for off in sorted(pages):
        page = bytearray(data[off:off + PAGE])
        if off == 0xd1000 and page[0x7f4:0x7fb] == bytes.fromhex('81fa5c0a0000eb'):
            page[0x7fa] = 0x74  # local copy only, BlueToolFixup VendorCheck
        index = (off - base) // PAGE * 32
        digest = hashes[index:index + 32]
        require(hashlib.sha256(page).digest() == digest and digest in binary,
                f'signed page or kext digest mismatch at {off:#x}')
        print(f'  {off:#x} {digest.hex()}')
    # Check uniqueness only after normalizing all sites, including shared pages.
    for name, off, length in contexts:
        ctx = data[off:off + length]
        require(data.count(ctx, base, base + len(image)) == 1 and binary.count(ctx) == 1,
                name + ' context missing or ambiguous')
    print(f'CodeDirectory {CD}, {len(pages)} signed pages, {len(sites)} unique contexts')


def check_imports(kext, binary, info, oc):
    needed = set(run('nm', '-ju', binary).splitlines())
    report = run('kmutil', 'libraries', '--arch', 'x86_64', '--unsupported',
                 '--all-symbols', '--bundle-path', kext)
    exported = {sym for sym, lib in re.findall(r'^\s*(\S+) in .*?: (com\.apple\.kpi\.\w+) ',
                                               report, re.M) if lib in info['OSBundleLibraries']}
    pads = {'__ZN9IOService19_RESERVEDIOService0Ev', '__ZN9IOService19_RESERVEDIOService1Ev'}
    leftover = needed - exported - pads
    require(len(leftover) == 8 and all(sym.startswith(('__ZN7LiluAPI', '__ZN13KernelPatcher', '_lilu'))
                                       for sym in leftover), 'unclassified imports ' + str(sorted(leftover)))
    if oc:
        def symbols(bundle, flags):
            return set(run('nm', '-arch', 'x86_64', flags,
                           oc/'Kexts'/(bundle + '.kext')/'Contents/MacOS'/bundle).splitlines())
        require(leftover <= symbols('Lilu', '-gjU'), 'target Lilu is missing an export')
        require(pads <= symbols('RestrictEvents', '-ju'), 'vtable pad references differ from RestrictEvents')
        print('Target Lilu exports verified. Both vtable pad references also appear in RestrictEvents.')
    print(f'Imports {len(needed)}, declared KPI {len(needed & exported)}, '
          f'Lilu {len(leftover)}, IOService pad references {len((needed - exported) & pads)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oc', type=Path, help='compare symbols against these actual EFI/OC dependencies')
    parser.add_argument('--kext', type=Path, default=ROOT/'build/Release/CSRUSBFixup.kext')
    args = parser.parse_args()
    kext = args.kext.resolve()
    binary = kext/'Contents/MacOS/CSRUSBFixup'
    info = plistlib.loads((kext/'Contents/Info.plist').read_bytes())
    require('Mach-O 64-bit kext bundle x86_64' in run('file', binary), 'wrong bundle type')
    require(info['CFBundleIdentifier'] == 'local.csrusbfixup.CSRUSBFixup' and
            info['CFBundleVersion'] == (ROOT/'VERSION').read_text().strip() and
            'as.vit9696.Lilu' in info['OSBundleLibraries'], 'wrong bundle identity or version')
    require(run('sw_vers', '-buildVersion') == '24H326', 'unexpected build')
    image = binary.read_bytes()
    require(run('sysctl', '-n', 'kern.version').encode() + b'\0' in image,
            'running kernel version does not match the kext')
    signed_pages(image)
    check_imports(kext, binary, info, args.oc)
    print('PASSED: offline bundle verification, executable SHA-256', hashlib.sha256(image).hexdigest())


if __name__ == '__main__':
    main()
