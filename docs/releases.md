# Releasing CSRUSBFixup

The [workflow](../.github/workflows/build.yml) builds x86_64 Release and Debug kexts on Intel macOS. Pull requests, pushes to main and manual runs produce a downloadable CI artifact only. A tag push can publish a release. Only the publish job has write access.

## Cut a release

1. Set `VERSION` to the numeric bundle version, for example `0.3.5`. Keep the version in sync with the reviewed test profile. Add notes under `docs/releases/` named after each intended tag without the leading `v`, for example `0.3.5-beta.1.md` and `0.3.5.md`.
2. Verify the hardware notes and the rollback path. Run `scripts/test.sh` against the pinned daemon on the target build. Record exactly which hardware trials were completed.
3. Merge to `main` and check the build. Tag the reviewed commit and push one tag at a time. The workflow refuses a version mismatch, malformed tag or commit outside main.
4. For promotion, tag the same reviewed commit as the beta. Compare the executable hashes and verify the downloaded ZIP checksums. Never move a published tag to change its contents.

| Tag example | GitHub result |
| --- | --- |
| `v0.3.5-alpha.1`, `v0.3.5-beta.1`, `v0.3.5-rc.1` | Prerelease, excluded from Latest |
| `v0.3.5` | Final release, marked Latest |

The workflow uses the project name and tag as the title, for example `CSRUSBFixup v0.3.5-beta.1`. Start the notes with what changed. The packaging script adds links to final releases, pre-releases and all versions above the notes on GitHub.

A tag does not change the version in Info.plist. For a new version, the following example illustrates the order of operations. Use the actual reviewed version and commit.

```sh
git tag -a v0.3.6-beta.1 -m "0.3.6 beta 1" origin/main
git push origin refs/tags/v0.3.6-beta.1
# After verifying the prerelease
git tag -a v0.3.6 -m "0.3.6" 'v0.3.6-beta.1^{commit}'
git push origin refs/tags/v0.3.6
```

## Contents and checks

The public ZIP is built from an explicit file list. It includes the Release executable, Info.plist, source commit, notes, license and third-party terms. CI verifies the Mach-O type, architecture, bundle identity, version, patch contexts, page digests in the kext, offline USB behavior, archive contents and ZIP checksum. Only the exact target can run the full daemon suite. CI never installs a kext or modifies an EFI.

Historical betas through 0.3.4 use the original saved executable and plist. The public packages replace machine-specific documents with publishable notes, source references and licenses. Their ZIP checksums therefore differ from the original lab archives.

The compiler uses the most recent source or VERSION commit time for the build date embedded by Lilu. Use a full Git checkout for reproducible comparisons. An explicit SOURCE_DATE_EPOCH takes precedence. Check an executable hash against the original test record before claiming byte identity.

To require the exact executable from a hardware trial, put its lowercase SHA-256 in a file beside the release notes with the same name and a .sha256 extension. The two 0.3.5 tags use this check. A mismatch stops publication.
