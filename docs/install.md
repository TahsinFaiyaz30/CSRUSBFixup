# Evaluating a build and rolling back

> [!WARNING]
> Use a spare test setup. Startup can fail and leave Bluetooth unavailable. Keep wired input, save work and verify a separate working boot path before considering a test. Leave the internal EFI, firmware, SIP, AMFI and authenticated root unchanged.

## 1. Check the exact target

These commands read local state on macOS.

```sh
sw_vers
uname -m
uname -r
codesign -dvvv --arch x86_64 /usr/sbin/bluetoothd 2>&1 | grep '^CDHash='
nvram bluetoothExternalDongleFailed
```

Match **15.8.4, 24H326, x86_64, Darwin 24.6.0** and CDHash `73fd548983cae80c90d23d27c632b03d342a0d53`. In System Information → USB, check the product, vendor, revision and firmware against the [test matrix](compatibility.md). Other profiles are unverified. The daemon changes are global.

**Stop if the failure flag reads `%01`.** Preserve it. Do not add an OpenCore rule to delete or force it, reset NVRAM or repeat a failing boot. A replug or downgrade may leave the failure latched.

## 2. Inspect the package

Choose **one** ZIP from the [release page](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases). Use **RELEASE** for normal use or **DEBUG** for diagnostics. Both extract to the same `CSRUSBFixup.kext` name. Keep the two copies separate.

Compare the result of the following command with the matching ZIP checksum on the release page. Substitute the filename you downloaded.

```sh
shasum -a 256 CSRUSBFixup-0.3.5-RELEASE.zip
```

Stop if the checksum differs. Each ZIP contains only the plugin. The source commit and licenses are in the archive comment, visible with `unzip -z`. Obtain [Lilu](https://github.com/acidanthera/Lilu/releases) and [BlueToolFixup](https://github.com/acidanthera/BrcmPatchRAM/releases) separately. Keep an untouched copy of your working removable EFI and verify that you can recover it. Do not overwrite the only bootable copy.

## 3. Reproduce the test configuration on removable media

For experienced OpenCore users with an existing working **external** test EFI, place the extracted bundle under `EFI/OC/Kexts/`. Add a single enabled `Kernel → Add` entry after Lilu and BlueToolFixup. Keep any pre-existing requirements and validate the external config with the matching OpenCore validator before booting.

| Field | Tested value |
| --- | --- |
| BundlePath | `CSRUSBFixup.kext` |
| ExecutablePath | `Contents/MacOS/CSRUSBFixup` |
| PlistPath | `Contents/Info.plist` |
| Arch | `x86_64` |
| MinKernel / MaxKernel | 24.0.0 / 24.99.99 (runtime pinned to 24H326) |
| Load order | Lilu 1.7.3 → BlueToolFixup 2.7.3 → CSRUSBFixup |
| Activation argument | `-btlfxcsrusb` |

The test setup also had `-btlfxboardid`, `-btlfxallowanyaddr` and an external controller selection preference of `always`. Their minimum requirements are unknown. Review the implications for your setup. Never disable the command gates, force a public address or bypass authentication.

**Connection timing matters on 0.3.2 and later.** The tested MobileBluetooth debug preference used `LE.IsConnectionScanOverriden=true`, `ConnectionScanInterval=480` and `ConnectionScanWindow=48` under the same LE dictionary. Continuous scanning can interrupt audio. These settings are separate from the kext. The research helper in the source tree replaces the LE dictionary and restarts Bluetooth. Review it first, keep a private backup of any existing preferences and have the mouse awake with wired input available. Removing an entire dictionary may discard unrelated settings. No advertising override or packet capture is required for a normal report.

## 4. Check the result

From the source directory, `scripts/deploy/post_boot_check.sh --snapshot` writes a private report under `test-results/raw/`. Look for the matching kernel, routing enabled, two USB interface clients, a valid controller address and zero refused or foreign pages. The expected count after full initialization is 13 sites on 0.3.5. Check pointer movement, scrolling, audio and reconnection separately.

Never run a raw probe while bluetoothd owns the dongle. Keep raw traces, logs, hardware addresses, serial numbers, backups and EFI files private.

## 5. Roll back

Use the previously verified alternate boot path. Restore the complete saved external EFI or remove only the plugin entry, its bundle and its activation argument from the external copy. Restore any Bluetooth preferences you changed from your own backup. Preserve existing bonds and the controller failure flag. Confirm the previous configuration is working before considering another test.

## Developer tools

The bounded advertising client can be compiled on macOS with the following command. Compilation does not transmit anything.

```sh
mkdir -p build
clang -Wall -Wextra -Werror -fobjc-arc -framework Foundation -framework CoreBluetooth \
  -Wl,-sectcreate,__TEXT,__info_plist,tools/native_advertise.plist \
  tools/native_advertise.m -o build/native_advertise_receiver
```

A successful callback establishes only that the client received a response. Confirm the actual service UUID independently on a receiver before reporting transmission.
