# Hardware and compatibility

All recorded tests used one CSR8510 A10 clone on an AMD Ryzen 5 5600G / B450 OpenCore system running x86_64 macOS Sequoia 15.8.4 (24H326). Tests took place on December 21, 2026, Pacific time. These results apply to the original local builds. GitHub builds report their executable checksums separately.

## Controller identification

| Field | Observed value |
| --- | --- |
| Product string | BT DONGLE10 |
| Vendor and product | `0x0A12` and `0x0001` |
| Revision | `0x8891` |
| HCI/LMP version and subversion | `0x0C` and `0x0201` (513) |
| USB connection | Full speed, 12 Mbps. XHC1 HS02 for both 0.3.5 trials |
| LE constraints | One filter accept list entry. Three 27-byte buffers. LE feature byte `0x01` |

Matching the USB ID alone is insufficient. Other revisions, genuine CSR adapters, other OS builds, Apple silicon and other host configurations remain unverified.

## Two warm starts with 0.3.5

Both attempts used the same removable OpenCore setup, 200 ms suspend request, Lilu 1.7.3, BlueToolFixup 2.7.3 and a 48/480 connection scan window. I counted startup as successful only if native initialization completed without a replug or manual controller recovery.

| Observation | First start | Second start |
| --- | --- | --- |
| Last acknowledged LE scan before shutdown | Disable | Enable |
| USB configuration to HCI Reset | 232 ms | 232 ms |
| Reset and Read Local Version | Both succeeded | Both timed out |
| Traffic | 687 inbound ACL packets, including an MTU response | 71 ATT notifications with the prior link identifiers, zero HCI events |
| Applied edits | 13, no refusals | Six before startup stopped, including both USB edits |
| Native state | Two interface clients. Mouse automatic. Speaker connected manually. | Neither interface held after failure. No usable address. |
| Result | **Pass** | **Fail** |

The scan-state difference is a clue. Two trials cannot establish causality. The second boot required a physical replug and a separate manual recovery. The device disappeared again and re-enumerated. Eventually both saved devices connected, both interfaces were held and all 13 edits applied. The Mac requested the saved speaker connection. No listening test was performed on that boot.

## Peripheral tests

| Test | Recorded outcome |
| --- | --- |
| Logitech MX Master 4 | Pairing in Settings, BLE HID motion and scrolling with stereo playback worked on 0.3.1. Brief LE timeouts can precede a successful retry. |
| JBL Charge 5 | Audible SBC at 44.1 kHz. Two successful power-cycle reconnects with the mouse present on 0.3.1. Incoming role switches can fail. |
| Samsung Galaxy S26 Ultra | Two successful Mac-to-phone file sends on 0.3.1, including one after changing USB ports. First transfer was 506 KB at about 60 KB/s. Reverse direction untested. |
| Mouse powered off during playback | On 0.3.2, continuous connection scanning starved the speaker. At interval 480 and window 48, playback stayed clear and the mouse returned without a daemon restart. The scanner then stalled. |
| CoreBluetooth discovery | On 0.3.3 after recovery, 35 advertising reports matched 35 callbacks in 12 seconds. |
| BLE advertising | Two negative trials with nRF Connect on the Galaxy. Single-instance mode eventually reached controller enable after 2,325 refusals of scan-response data. No receiver saw the test service. The temporary setting was restored. |
| USB ports | Settings Off/On worked once on HS06. Reattachment could take several daemon restarts. HS07 saw unplanned drops. XHC1 HS02 also required recovery. |
| Longevity | A 39-minute observation without another USB fault or restart is insufficient to claim sustained stability. |
| Cold boot and sleep/wake | No qualifying trial. |

## Earlier startup results

0.3.0 loaded but stopped at Page 2. Native initialization worked on 0.3.1. After warm boots on 0.3.2 and 0.3.3 there were windows of outbound completions without incoming ACL data. An unexpected restart on 0.3.3 remains unexplained. The single 0.3.4 warm boot timed out. See the [version history](../CHANGELOG.md) and [field notes](field-notes.md).

To report a different configuration, use the [hardware form](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues/new?template=hardware.yml). Describe the observed function, the number of attempts and any manual recovery. Never attach packet logs, addresses or EFI files.
