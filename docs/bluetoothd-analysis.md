# Why this dongle fails on Sequoia

These notes summarize observations from the x86_64 slice of macOS 15.8.4 build 24H326 and one CSR8510 A10 clone. The [patch table](../patches/README.md) lists the exact offsets. The [field notes](field-notes.md) follow the experiments in order.

## USB requests and event reads

The HCI command path uses an interface-directed request (`0x21`). In the comparison, the dongle stalled all three such transfers and answered three device-directed requests (`0x20`). The completion path did not surface the stall as a useful command result. The host eventually timed out waiting for Reset.

The interrupt endpoint uses 16-byte packets. A 272-byte read could wait past a complete 16-byte response because the clone sent no terminating short packet. Reading one packet lets the existing event reassembler handle long events. This change leaves bulk ACL reads alone. The observations do not establish an equivalent bulk endpoint problem.

## Startup commands

The controller advertised commands it did not finish. The setup and restore callers for `0x0C2F` and `0x0C2A` can use the existing unsupported return path. `0x0C31` needs its own setup continuation. The error returned by `0x0C2C` is tolerated and stays visible. Starting in 0.3.1, the Page 2 path checks supported-commands octet 22, bit 2, before sending `0x0C63`. The original sender remains reachable if the capability exists.

## Cancellation and scan recovery

In the captured sequences a successful LE Create Connection Cancel (`0x200E`) left initiation and scanning refused with `0x0C`. Eleven immediate retries reached restart reason 654. The resulting Reset also disrupted Classic connections. Waiting 9.9 seconds and trying twelve other commands failed to restore initiation.

Two six-second timing updates accounted for 131 of 133 observed cancellations. The plugin skips those calls. It preserves the explicit cancellation paths for disconnect, shutdown, queue changes and privacy updates. Full-duty scanning can starve Classic audio. Interval 480 and window 48 reduced duty to 10% in the coexistence trial.

A refused scan start could also leave the observer in Starting. The 0.3.3 edit handles the stopped callback with status 712 by returning that state to Idle. It preserves the error and the ordinary Stopping transition.

## Advertising

The Mac's multiple-advertiser default led to status 152. A single-instance experiment reached advertising enable, but the clone rejected private address setup and repeatedly refused scan-response data. A local callback can also complete during queue cleanup. Neither controller enable nor a successful API callback proves a receiver saw the service. Two Galaxy trials were negative.

## Signed pages

The x86_64 slice begins at file offset `0x4000`. For an address in its text segment, the file offset is the VM address minus `0x100000000` plus `0x4000`. The runtime checks the exact kernel, daemon path, successful page validation, full-page hash, context, uniqueness and edit window. It does not change the validation result.

A read of the file cache can include known edits from the active session. The offline verifier reconstructs only recognized combinations in a private copy before checking the signed slots and whole-file identity. An unknown byte, partial edit or a USB caller without its helper fails verification. See [PageIdentity.hpp](../src/CSRUSBFixup/PageIdentity.hpp) and [the offline checker](../tools/native_identity.py).

## USB startup

0.3.4 requested 20 ms of suspend after matching the vendor, product and revision. 0.3.5 increased that to 200 ms. Both 0.3.5 boots took 232 ms from the configuration log to Reset. That timing cannot determine the physical state of the USB power rail.

On the failed start, 70 of 71 incoming ATT notifications arrived in a 12 ms burst. One more arrived after the version request. None established a fresh link. No HCI events arrived. The earlier failed data path had working command events and no inbound ACL. Keep the two failure modes separate. See the [comparison](compatibility.md#two-warm-starts-with-035).
