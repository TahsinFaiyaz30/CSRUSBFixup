# Patches

CSRUSBFixup 0.3.5 has **13 sites on nine signed pages**. It leaves the system executable on disk intact. In memory,
the kext rewrites a few bytes of bluetoothd's code pages when the kernel
validates them. The authoritative definition of every patch is
[`src/CSRUSBFixup/PatchSites.hpp`](../src/CSRUSBFixup/PatchSites.hpp):
* file offset;
* exact context bytes;
* edit offset and edit bytes.

The kext and `tools/test_patch_sites.cpp` both compile from it.

| id | file offset (context) | edit | gate? |
|---|---|---|---|
| `hci-bmrequesttype` | 0xd1a44, 74 bytes | +14: `21` → `20` | no (always on with `-btlfxcsrusb`) |
| `gate-0c2f-chain` | 0x13f547, 41 bytes | +25: `E8 0F B5 00 00` → `B8 74 02 00 00` | yes (`-csrusbnogate` turns it off) |
| `gate-0c2f-setter` | 0x162d6b, 52 bytes | +32: `E8 E4 7C FE FF` → `B8 74 02 00 00` | yes |
| `event-read-size` | 0xd4221, 65 bytes | +31: `8D 04 11 05 00 01 00 00 0F B7 C8` → `0F 1F 44 00 00 66 0F 1F 44 00 00` | no (transport fix) |
| `gate-0c31-init` | 0x14954f, 66 bytes | +24: `C6 05 FE 4C 92 00 01 0F B6 D2 48 8D` → `BF CD 02 00 00 E8 0E 12 00 00 EB 6D` | yes |
| `gate-0c2a-chain` | 0x13f140, 66 bytes | +36: `E8 0B B9 00 00` → `B8 74 02 00 00` | yes |
| `gate-0c2a-restore` | 0x162c43, 54 bytes | +32: `E8 0C 7E FE FF` → `B8 74 02 00 00` | yes |
| `gate-0c63-capability` | 0x148b93, 79 bytes | +38, 25 bytes at 0x148bb9. Test 0x100a6a290[22] bit 2 and advance via 0x100144b77 if absent. Retain conditional 0x85 setup otherwise. | yes |
| `le-keep-reduce` (0.3.2) | 0x65e3bc, 46 bytes | +32: `E8 4B 2C FE FF` → `0F 1F 44 00 00` (call 0x10063d02c skipped). | LE group (`-csrusbnogate` or `-csrusbnolekeep`) |
| `le-keep-scan-params` (0.3.2) | 0x65e41c, 49 bytes | +32: `E8 EB 2B FE FF` → `0F 1F 44 00 00` | LE group |
| `scan-idle-712` (0.3.3) | 0x6b926b, 78 bytes | +17, 51 bytes at 0x6b927c. Release a failed scan start to Idle. Preserve stop handling. | Requires LE group, disabled by `-csrusbnoscanidle` |
| `usb-start-helper` (0.3.4–5) | 0xd38bd, 144 bytes | +7, 114 bytes. Preserve OpenSeize result, check revision and request suspend, wait and resume. 20 ms in 0.3.4, 200 ms in 0.3.5. | USB startup |
| `usb-start-cycle` (0.3.4–5) | 0xd3ae7, 182 bytes | +38, 136 bytes. After matching VID and PID call the verified helper before the interface iterator. | USB startup |

Both startup edits share page `0xd3000`. The caller requires the complete
helper. The USB startup group requires the scan recovery group and is
disabled by `-csrusbnostart`. Only the suspend operation is limited to
0A12:0001 revision 8891. The runtime rejects earlier timing bytes.
See the [startup comparison](../docs/compatibility.md#two-warm-starts-with-035). Keep all
gates enabled. Never use `-csrusbnogate` on this controller.

Only for macOS 15.8.4 (24H326), bluetoothd x86_64 CDHash
`73fd548983cae80c90d23d27c632b03d342a0d53`. To support another build:
1. Find the same instructions in its disassembly.
2. Prove that each context is unique and inside one page.
3. Add new entries; never widen the matching.
4. Extend `scripts/test.sh`.

A per-build variant table would be the next step if that is ever needed.
