# Releasing CSRUSBFixup

[Build and test](https://github.com/TahsinFaiyaz30/CSRUSBFixup/actions/workflows/build.yml) · [Promote a build](https://github.com/TahsinFaiyaz30/CSRUSBFixup/actions/workflows/promote.yml) · [Published versions](https://github.com/TahsinFaiyaz30/CSRUSBFixup/releases)

**Just testing?** Download `CSRUSBFixup-x86_64` from a successful build. The build has read access to the repository. It cannot tag a commit or publish a release. New build artifacts are retained for up to 90 days.

## Approve a new version

When a push to `main` passes CI with a version above the latest final tag, GitHub automatically prepares the next beta and a final package from the same binary. The build can finish while the separate review waits.

1. Open **Review deployments** in the review run. Check the source commit, proposed tag and package.
2. Select **pre-release** and choose **Approve and deploy** to publish the beta.
3. When ready, approve **release** separately to promote the same build to final. Leave it pending or reject it to keep only the beta.

Each approval covers one tag. Ignoring a request creates nothing. Rejecting a request stops that publication. Pull requests, manual test builds and pushes for an already released version never request automatic publication. Pushing a tag does not start a release.

## Choose a different build or channel

Open [Promote a build](https://github.com/TahsinFaiyaz30/CSRUSBFixup/actions/workflows/promote.yml) and select **Run workflow** on `main`. Choose **alpha**, **beta**, **rc** or **final**. Leave the build field empty for the latest successful main build. For an older one, paste the build link, artifact link, run ID from its summary or `artifact:ID`.

Choose **Preview only** to inspect the package without a publication request. Otherwise GitHub asks for approval for the selected channel. A direct final request can use the same build as a previous beta. You never need to create a tag by hand.

| Choice | Example tag | GitHub result |
| --- | --- | --- |
| alpha, beta, rc | `v0.3.6-alpha.1`, `v0.3.6-beta.2`, `v0.3.6-rc.1` | Next number for that channel, marked Pre-release |
| final | `v0.3.6` | Final release, marked Latest if newer |

The version comes from `VERSION` at the build commit and must match both version fields in the kext. Promotion reuses the executable and Info.plist. The ZIP name, notes and checksum reflect the channel. Release titles use the project name and tag, such as `CSRUSBFixup v0.3.6-beta.1`.

## Publication checks

The [promotion workflow](../.github/workflows/promote.yml) accepts unexpired artifacts from successful push or manual runs of this repository’s build workflow. The source commit must be in the history of `main`. The workflow verifies the artifact digest, ZIP checksum, source commit and kext identity. It reads the selected build as data and never runs code from the archive.

Only the [publishing job](../.github/workflows/publish.yml) can write tags and releases. Its two GitHub environments, `pre-release` and `release`, allow only `main` and require a review by `@TahsinFaiyaz30`. Admin bypass is off. The job also checks GitHub’s approval record for that run and environment before creating a tag. It refuses to move an existing tag. For a fresh review, start a new promotion instead of rerunning an old approval.

Add optional notes at `docs/releases/0.3.6-beta.1.md` or `docs/releases/0.3.6.md` before building. Describe what changed, which hardware was tested and any failures. The workflow adds release filters above the notes. To require a hardware-tested executable, put its lowercase SHA-256 in a matching `.sha256` file. A mismatch stops packaging.

CI builds Release and Debug on Intel macOS, runs offline fixtures and checks the Release kext. Only the exact target can run the full signed daemon suite using `scripts/test.sh`. CI never installs a kext or modifies an EFI.

## Historical builds

Historical betas through 0.3.4 use the original saved executable and plist. The public packages replace machine-specific documents with publishable notes, source references and licenses. Their ZIP checksums therefore differ from the original lab archives.

The compiler uses the most recent source or VERSION commit time for the build date embedded by Lilu. Use a full Git checkout for reproducible comparisons. An explicit SOURCE_DATE_EPOCH takes precedence. Check an executable hash against the original test record before claiming byte identity.
