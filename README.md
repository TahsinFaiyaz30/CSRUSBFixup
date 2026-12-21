# CSRUSBFixup

Experimental Lilu plugin for a CSR8510 A10 USB clone on x86_64 macOS Sequoia 15.8.4 (24H326).
This source snapshot is for comparison. See [the current test matrix](https://github.com/TahsinFaiyaz30/CSRUSBFixup/blob/main/docs/compatibility.md) before evaluating any build.

- Match the dongle revision 0x8891 as well as USB 0A12:0001.
- Keep a separate working boot path and wired input. Initialization can fail.
- Read the [development notes](docs/field-notes.md) and [precautions](docs/install.md).
- Build on macOS with Xcode Command Line Tools using scripts/bootstrap.sh and scripts/build.sh Release.

Maintained by [Tahsin Faiyaz](https://github.com/TahsinFaiyaz30). See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY.md).
