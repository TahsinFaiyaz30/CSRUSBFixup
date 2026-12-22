# Security policy

## Reporting privately

Use [Report a vulnerability](https://github.com/TahsinFaiyaz30/CSRUSBFixup/security/advisories/new) for a suspected validation failure, unintended system change, sensitive information exposure or release integrity issue. Please keep security details out of public issues and discussions while they are under review.

Include the affected tag or commit, macOS build, architecture, minimal reproduction, impact and any safe workaround. Use a synthetic example whenever possible. Never send pairing keys, packet captures, private logs, a system executable, an EFI directory or a complete machine profile.

## Supported scope

Current development targets the latest release and the x86_64 Sequoia 24H326 profile. Earlier betas are retained for comparison. No security maintenance is promised for historical builds or other macOS versions.

## Integrity checks

Check the ZIP checksum and source commit before use. Preserve runtime validation and existing system protections. If a checksum or controller identity differs, stop and report the mismatch. For ordinary hardware failures, use a [redacted bug report](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues/new?template=bug.yml).
