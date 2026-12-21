# Development notes

These observations cover one USB clone on one x86_64 OpenCore system. All tests took place on December 21, 2026 (Pacific time). The version is the source revision at the time of the entry. A build alone does not establish hardware support.

## 0.2.0

The dongle stalled all three interface requests and answered all three device requests. The first 0.2.0 build covers that change and the two flow-control callers.

A 16-byte event can sit in a larger read while the host waits for another packet. Read one packet and let the daemon reassemble longer events.

The full-length reply now gets through. The next hang occurs at Set Controller To Host Flow Control.

Use the existing unsupported-command continuation so the setup chain can advance.

The first 22 steps completed with 0x0C31 gated. Write Num Broadcast Retransmissions left the controller unresponsive.

Both callers already know how to handle the unsupported status.

The controller answered 42 commands, including the 0x0C2C error that macOS tolerates. Both LE and Classic discovery worked in the replay.

## 0.3.0

Pin the kernel and the complete code pages for Sequoia build 24H326. Reject unknown changes.

The test used a separate USB boot volume. A dry run checked the proposed changes against a verified copy.

Keep the unmodified configuration available for comparison and rollback. Collect the boot status without claiming a connection.

The executable and property list on USB matched the packaged files before boot.

The seven edits loaded. Setup stopped locally at 0x0C63 because this controller lacks Page 2 support.

## 0.3.1

Keep the original send path for supported controllers. This brings 0.3.1 to eight edits.

Only the executable and Info.plist changed between the two staged bundles. The previous build remained available for rollback.

The packaged files matched the 0.3.1 files staged for the native trial.

All eight edits applied. The speaker appeared in discovery. LE retries and an unexpected USB disconnect still occurred.

Once discovery stopped, the saved connection carried audible A2DP audio at 44.1 kHz using SBC.

Pointer movement and scrolling worked during playback. The Bluetooth switch in System Settings also worked in this trial.

Track the client callback separately from the controller enable command and reception on a second device.

Both paired devices were present after recovery. The snapshot records USB ownership separately from the reported power state.

Separate outgoing connection failures from USB removal. A successful callback alone cannot establish radio transmission.

Two transfers to a Galaxy S26 Ultra completed. The first sent 506 KB at about 60 KB/s. Moving ports required retries before both accessories worked again.

The saved configuration could be restored separately. A working session on XHC1 still leaves repeated reattachment untested.

Follow the cancel and reissue sequence through restart reason 654. Treat wake handling as a separate path.

The Galaxy saw nearby devices during the 45-second window but missed the test service. The client callback was insufficient evidence.

The source and test notes were recoverable without the original installation. No second radio trial took place at this point.

A local callback can receive zero during cleanup even if the controller never sent a successful response.

The Mac requested multiple advertising instances. The stack rejected that mode for this controller.

The platform check explains the local refusal. A separate receiver is still needed to establish actual transmission.

Packet logs can include private addresses and link keys. Store captures locally and report only aggregate counts.

Keep the internal boot volume unchanged, use a separate recovery path and leave controller validation and failure reporting intact.

A successful LE cancel was followed by eleven refused attempts and a daemon restart. Single-instance advertising reached controller enable in a separate trial.

Changing connection parameters did not prevent the next initiation from failing after a successful cancel.

Use a bounded sequence with no paired peer and confirm that the native stack has released the device first.

Try a second group of commands after cancellation and preserve the original response codes.

Waiting 9.9 seconds and trying twelve lighter commands did not restore initiation or scanning. Both returned Command Disallowed until Reset.

## 0.3.2

Version 0.3.2 skips two timer-driven calls to cancel. Explicit disconnect and address changes still go through their original paths.

The new bundle and the 0.3.1 reference remained separate. Both directions were checked before the next boot.

All ten edits applied. The controller completed 17 outgoing packets, but no incoming ACL data appeared for roughly 6.7 minutes.

Another connection request reached a different cancel path and triggered reason 654. Pairing the mouse again restored input.

Unexpected removals also occurred on earlier builds during inquiry. The timing alone does not identify the cause.

With full-duty scanning the speaker timed out. A 48-unit window in a 480-unit interval leaves airtime for Classic traffic.

Check playback while the mouse is off, then verify HID input and scanning when it returns. Count genuine cancellations separately.

Music stayed clear during the mouse-off trial. The mouse reconnected automatically after a short failed link, with no timer cancel or reason 654.

Reconstruct only recognized edits in a private copy, then check the signed slots and complete file identities. Keep the runtime checks intact.

After a refused scan start, the observer could stay in Starting. The client received no callbacks and issued no new scan command.

## 0.3.3

The eleventh edit in 0.3.3 lets a later scan proceed. The normal stopping path and the reported error stay intact.

The external boot configuration no longer removes the failure flag. A latched failure can prevent controller selection on a later boot.

The executable and property list matched the package. The downgrade rehearsal preserved the protected boot configuration.

Scanning recovered, but inbound ACL traffic was missing. An unexpected system restart followed. The next boot timed out during Reset and version detection. The cause remains unknown.

Following manual recovery, the mouse and speaker worked together. A 12-second scan delivered every recorded report to the client.

Count complete records in separate time windows. A recovered 0.3.3 session had 508 incoming packets while two earlier warm-start windows had none.

The clone refused scan-response data 2,325 times before enabling advertising for about 23 seconds. The Galaxy missed the service again. The temporary setting was restored.

## 0.3.4

Version 0.3.4 requests a 20 ms pause for the matching vendor, product and revision. Preserve USB errors and the normal path for other devices.

Reset and Read Local Version timed out. Both accessories returned after manual recovery, with 389 incoming ACL packets observed.

## 0.3.5

Version 0.3.5 changes the delay for the matched clone. Keep the helper and its caller together on the same verified page.

Reset and version detection succeeded, all 13 edits applied and 687 ACL packets arrived. The mouse reconnected automatically. The speaker needed a click.

Both boots took 232 ms from configuration to Reset. The second yielded 71 ATT notifications and no HCI events. Manual recovery restored mouse input and the stereo route. Cold boot remains untested.
