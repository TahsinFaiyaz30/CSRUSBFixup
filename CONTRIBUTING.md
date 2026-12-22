# Contributing to CSRUSBFixup

Start with the [hardware matrix](docs/compatibility.md) and [open issues](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues). A report that identifies the exact dongle revision and separates a working session from a reliable boot is useful even without a code change.

## Choose a channel

- [Report a bug](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues/new?template=bug.yml) for a reproducible failure or regression.
- [Share hardware results](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues/new?template=hardware.yml) for successes, failures or partial results.
- [Request a feature](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues/new?template=feature.yml) for a focused change with a way to verify it.
- [Ask a question](https://github.com/TahsinFaiyaz30/CSRUSBFixup/discussions/new?category=q-a) or [discuss an idea](https://github.com/TahsinFaiyaz30/CSRUSBFixup/discussions/new?category=ideas) before proposing a new OS profile.
- Use [private reporting](SECURITY.md) for security problems.

[How automatic labels, duplicate checks and reopening work](docs/community.md)

## Protect personal data

Keep captures, full logs, EFI files, backups, system binaries, serial numbers, Bluetooth addresses and keys off GitHub. Summarize error codes and counts. Crop or redact screenshots first. Never repeat a failed power transition or change the failure flag for a report.

## Before opening a pull request

1. Work on a branch and keep the change focused. Explain which observation motivated it.
2. Preserve the signed-page checks, exact contexts, genuine controller responses, security settings and saved pairings. Include negative cases for new match logic. A shared USB ID alone does not establish compatibility.
3. Run the relevant tests below. List the checks you ran and any that still require hardware.
4. Review `git diff --cached` and the affected documents. Include rollback instructions if behavior or configuration changes.
5. Open a pull request against `main`. Link the issue, summarize the evidence and identify the limits of the test.

## Checks

With Python 3, these suites use generated input and local files.

```sh
python3 -IB tools/test_analyze_acl.py
python3 -IB tools/test_analyze_le_recovery.py
python3 -IB tools/test_native_hotplug.py
python3 -IB tools/test_native_reliability.py
python3 -IB tools/test_release.py
```

On Intel macOS with Xcode Command Line Tools and Git, run the build and offline fixtures.

```sh
scripts/bootstrap.sh --build-only
scripts/build.sh Release
scripts/build.sh Debug
scripts/ci.sh
```

On the pinned 24H326 target, `scripts/test.sh` also reads the signed daemon and verifies imports. Other runners can verify the bundle and synthetic fixtures. Report hardware observations separately. No installation or raw controller access is required for a normal code contribution.

Read the [code of conduct](CODE_OF_CONDUCT.md) and [license](LICENSE). Preserve the [upstream notices](THIRD_PARTY.md).
