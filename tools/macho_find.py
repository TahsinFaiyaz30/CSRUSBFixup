#!/usr/bin/env python3
"""
macho_find.py - search a (fat or thin) Mach-O for byte patterns and report
every occurrence with slice offset, absolute file offset, VM address,
segment/section, and 4 KiB page placement.

Used to verify CSRUSBFixup patch patterns against the *actual* binary
instead of trusting addresses from older disassembly dumps.

Usage:
  macho_find.py <binary> <hexpattern> [<hexpattern> ...] [--arch x86_64]
  hex patterns may contain spaces and '??' wildcards, e.g. "C6 06 21 41 0F B7 46 18"
"""
import struct
import sys

FAT_MAGIC = 0xCAFEBABE
MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
CPU_TYPE_X86_64 = 0x01000007
CPU_TYPE_ARM64 = 0x0100000C
CPU_NAMES = {CPU_TYPE_X86_64: "x86_64", CPU_TYPE_ARM64: "arm64"}
PAGE = 4096


def parse_pattern(text):
    vals, mask = [], []
    for tok in text.replace(",", " ").split():
        if tok in ("??", "?"):
            vals.append(0)
            mask.append(False)
        else:
            vals.append(int(tok, 16))
            mask.append(True)
    return bytes(vals), mask


def slices(data):
    magic = struct.unpack_from(">I", data, 0)[0]
    if magic == FAT_MAGIC:
        n = struct.unpack_from(">I", data, 4)[0]
        for i in range(n):
            cputype, _sub, off, size, _align = struct.unpack_from(">iiIII", data, 8 + i * 20)
            yield CPU_NAMES.get(cputype & 0xFFFFFFFF, hex(cputype)), off, size
    else:
        cputype = struct.unpack_from("<i", data, 4)[0]
        yield CPU_NAMES.get(cputype & 0xFFFFFFFF, hex(cputype)), 0, len(data)


def sections(data, base):
    magic, _cpu, _sub, _ftype, ncmds, _sizeofcmds, _flags, _res = struct.unpack_from("<IiiIIIII", data, base)
    if magic != MH_MAGIC_64:
        raise SystemExit("not a 64-bit Mach-O slice")
    off = base + 32
    out = []
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, off)
        if cmd == LC_SEGMENT_64:
            segname = data[off + 8: off + 24].split(b"\0")[0].decode()
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", data, off + 24)
            nsects = struct.unpack_from("<I", data, off + 64)[0]
            soff = off + 72
            for _s in range(nsects):
                sectname = data[soff: soff + 16].split(b"\0")[0].decode()
                addr, size, foff = struct.unpack_from("<QQI", data, soff + 32)
                out.append((segname, sectname, addr, size, foff))
                soff += 80
            if nsects == 0:
                out.append((segname, "", vmaddr, filesize, fileoff))
        off += cmdsize
    return out


def find_all(hay, pat, mask, start, end):
    hits = []
    first = next((i for i, m in enumerate(mask) if m), None)
    if first is None:
        return hits
    n = len(pat)
    i = hay.find(bytes([pat[first]]), start + first, end)
    while i != -1:
        s = i - first
        if s >= start and s + n <= end and all(
            (not m) or hay[s + k] == pat[k] for k, m in enumerate(mask)
        ):
            hits.append(s)
        i = hay.find(bytes([pat[first]]), i + 1, end)
    return hits


def main():
    args = sys.argv[1:]
    want_arch = None
    if "--arch" in args:
        k = args.index("--arch")
        want_arch = args[k + 1]
        del args[k: k + 2]
    if len(args) < 2:
        print(__doc__)
        return 2
    path, pats = args[0], args[1:]
    data = open(path, "rb").read()
    for arch, soff, ssize in slices(data):
        if want_arch and arch != want_arch:
            continue
        secs = sections(data, soff)
        print(f"== slice {arch}: file offset 0x{soff:x}, size 0x{ssize:x}")
        for ptxt in pats:
            pat, mask = parse_pattern(ptxt)
            hits = find_all(data, pat, mask, soff, soff + ssize)
            print(f"   pattern [{ptxt}] ({len(pat)} bytes): {len(hits)} hit(s) in slice")
            for h in hits:
                rel = h - soff
                where = "?"
                vm = None
                for seg, sect, addr, size, foff in secs:
                    if foff <= rel < foff + size:
                        where = f"{seg},{sect}"
                        vm = addr + (rel - foff)
                        break
                pg = rel % PAGE
                cross = (pg + len(pat)) > PAGE
                vms = f"0x{vm:x}" if vm is not None else "n/a"
                print(f"     slice+0x{rel:x}  file+0x{h:x}  vm {vms}  [{where}]  "
                      f"page-offset 0x{pg:03x}{'  ** CROSSES 4K PAGE **' if cross else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
