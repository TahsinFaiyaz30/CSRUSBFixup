# CSRUSBFixup

[![Build and test](https://github.com/TahsinFaiyaz30/CSRUSBFixup/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/TahsinFaiyaz30/CSRUSBFixup/actions/workflows/build.yml)
[![License](https://img.shields.io/badge/license-BSD--3--Clause-blue)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/TahsinFaiyaz30/CSRUSBFixup)](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/latest)

A Lilu plugin for **one CSR8510 A10 USB Bluetooth clone** on x86_64 macOS Sequoia 15.8.4 (24H326). It lets macOS handle pairing, BLE input, stereo audio and file transfers through its native Bluetooth stack.

I started this project after a USB dongle showed up in System Information but failed to turn on in Bluetooth settings. The first clue was a one-byte difference in the USB request. The same controller that stalled three interface requests answered all three device requests.

> [!WARNING]
> **Experimental · 0.3.5 passed one of two warm starts.** The other start needed a physical replug and manual recovery. An earlier build also saw an unexplained system restart. Keep wired input and a separate bootable backup. Cold boot, sleep/wake and reliable unattended recovery remain unverified.

**Downloads** · [Latest release](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/latest) · [Final releases](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases?q=prerelease%3Afalse) · [Pre-releases](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases?q=prerelease%3Atrue) · [All versions](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases)

Choose **RELEASE** for normal use or **DEBUG** for diagnostics. Each ZIP contains one `CSRUSBFixup.kext`. Install only one.

[Check compatibility](docs/compatibility.md) · [Setup and rollback](docs/install.md) · [Report a result](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues/new/choose) · [Discussions](https://github.com/TahsinFaiyaz30/CSRUSBFixup/discussions)

## Check the hardware first

| Component | Tested setup |
| --- | --- |
| USB dongle | BT DONGLE10, `0A12:0001`, `bcdDevice 0x8891`, firmware 513, 12 Mbps |
| Host | AMD Ryzen 5 5600G, B450, OpenCore, XHC1 HS02 |
| Operating system | macOS Sequoia 15.8.4 · 24H326 · Darwin 24.6.0 · x86_64 |
| Load order | Lilu 1.7.3 → BlueToolFixup 2.7.3 → CSRUSBFixup |
| Bluetooth settings in the trial | `-btlfxboardid` `-btlfxallowanyaddr` `-btlfxcsrusb` · LE interval 480, window 48 |

Other devices share this USB ID. **Only the USB suspend step checks the vendor, product and revision.** The other edits affect the matching daemon globally. I have no verified profile for another macOS build, Apple silicon, a different clone or a genuine CSR controller.

## Device tests

| Device | What worked | What remains open |
| --- | --- | --- |
| **Logitech MX Master 4** | BLE mouse input and scrolling during music playback. The mouse reconnected automatically on the first 0.3.5 warm start. | Short link timeouts and cancellation loops can still occur. |
| **JBL Charge 5** | Stereo A2DP playback at 44.1 kHz SBC. Two automatic speaker power-cycle reconnects on 0.3.1. | The first 0.3.5 boot needed Connect. After manual recovery the Mac opened the saved link. Only the audio route was verified then. |
| **Samsung Galaxy S26 Ultra** | Two files sent from the Mac with Bluetooth File Exchange on 0.3.1. | nRF Connect missed the test UUID in two BLE advertising trials. |
| **CoreBluetooth scanning** | 35 reports and 35 callbacks over 12 seconds on recovered 0.3.3. | Scan enable can fail during LE initiation. Receiving advertisements does not establish transmission. |

See the [boot comparison and version history](docs/compatibility.md) for failures, the [test log](docs/field-notes.md) for the sequence of experiments, and the [issue tracker](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues) for open work.

## Which version should I look at?

- [0.3.5](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.5) is the current release, promoted from beta 1. It requests 200 ms of USB suspend before opening the interfaces.
- [0.3.1 beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.1-beta.1) is my reference for the first working native connections. It still has LE retry and hot-plug problems.
- [Earlier builds](CHANGELOG.md) are archived for comparison. The first packaged build was 0.2.0. No version has established reliable startup.

## How it works

The plugin changes validated code pages of `/usr/sbin/bluetoothd` in memory. System files on disk stay intact. The current build checks the kernel, daemon path, validation result, signed page hash and exact instruction context before applying an edit. It refuses unexpected bytes and preserves the controller's actual HCI responses.

The 13 edits cover USB command addressing and event reads, unsupported setup commands, two timer-driven LE cancellations, scan recovery and the USB startup sequence. [Technical notes](docs/bluetoothd-analysis.md) · [Patch table](patches/README.md) · [Source](src/CSRUSBFixup/)

## Build and check

On an Intel Mac with Xcode Command Line Tools and Git, run the following from the repository root.

```sh
scripts/bootstrap.sh --build-only
scripts/build.sh Release
scripts/build.sh Debug
scripts/ci.sh
python3 -IB scripts/distribute.py
```

The two ZIPs are in `build/dist/`. Run `scripts/test.sh` on the **exact** target build for the signed daemon and import checks. CI runs the matching, packaging and simulated USB tests independently of the target machine. A passing build alone does not establish a working Bluetooth connection.

[Contributing](CONTRIBUTING.md) · [Community checks](docs/community.md) · [Release process](docs/releases.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY.md)

Maintained by [Tahsin Faiyaz](https://github.com/TahsinFaiyaz30) · [BSD 3-Clause](LICENSE)
