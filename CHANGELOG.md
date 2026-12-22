# Release history

[Final releases](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases?q=prerelease%3Afalse) · [Pre-releases](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases?q=prerelease%3Atrue) · [All versions](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases)

The original kexts used numeric bundle versions. The GitHub beta suffix identifies the distribution channel. The version links below include the assets, source and checksums.

| Version | Change | Hardware evidence |
| --- | --- | --- |
| [0.3.5](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.5) · [beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.5-beta.1) | Increased the USB suspend request to 200 ms. Both tags use the same source. | First warm boot passed, second timed out. Manual recovery restored mouse input and the stereo route. |
| [0.3.4 beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.4-beta.1) | Added a 20 ms suspend/resume step for this clone. | Reset and version timed out on warm boot. |
| [0.3.3 beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.3-beta.1) | Returned a failed LE scan start to Idle on stopped status 712. | 35 reports matched 35 callbacks after recovery. An unexpected restart remains unexplained. |
| [0.3.2 beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.2-beta.1) | Kept the pending connection through two timer changes. | 480/48 allowed music to continue while the mouse was off. Scanning could stall afterward. |
| [0.3.1 beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.1-beta.1) | Checked the Page 2 capability before initialization. | First working native setup. Pairing, stereo audio, mouse input and two file transfers verified. |
| [0.3.0 beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.3.0-beta.1) | Seven edits, single-packet event reads and signed page checks. | First USB boot stopped at 0x0C63. |
| [0.2.0 beta 1](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases/tag/v0.2.0-beta.1) | First packaged build with device-directed USB requests and two 0x0C2F gates. | Initial transport work. Native startup was not established. |

[Hardware results](docs/compatibility.md) · [Development notes](docs/field-notes.md) · [Release process](docs/releases.md)
