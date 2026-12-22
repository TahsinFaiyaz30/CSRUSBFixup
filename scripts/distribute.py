"""Package a pair of x86_64 CSRUSBFixup bundles. Never tag or publish."""
import argparse
import hashlib
import io
from pathlib import Path
import plistlib
import re
import struct
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/TahsinFaiyaz30/CSRUSBFixup"
PARTS = ("Contents/Info.plist", "Contents/MacOS/CSRUSBFixup")
CONFIGS = ("Release", "Debug")
NOTICES = ("LICENSE", "THIRD_PARTY.md", "LICENSES/Lilu.txt", "LICENSES/MacKernelSDK.txt")
NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}"


def channel(tag, version):
    match = re.fullmatch(rf"v({VERSION})(?:-(alpha|beta|rc)\.[1-9][0-9]*)?", tag)
    if not match or match[1] != version:
        raise ValueError(f"Expected v{version} or v{version}-(alpha|beta|rc).N")
    return match[2] or "stable"


def github_notes(notes):
    releases = f"{REPO}/releases"
    return (f"[Final releases]({releases}?q=prerelease%3Afalse) · "
            f"[Pre-releases]({releases}?q=prerelease%3Atrue) · "
            f"[All versions]({releases})\n\n{notes}")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verify_bundle(version, info, binary):
    plist = plistlib.loads(info)
    if (plist.get("CFBundleVersion") != version or
            plist.get("CFBundleShortVersionString") != version or
            plist.get("CFBundlePackageType") != "KEXT" or
            plist.get("CFBundleExecutable") != "CSRUSBFixup" or
            plist.get("CFBundleIdentifier") != "local.csrusbfixup.CSRUSBFixup" or
            "as.vit9696.Lilu" not in plist.get("OSBundleLibraries", {})):
        raise ValueError("Unexpected kext identity or version")
    magic, cpu, _, kind = struct.unpack_from("<IIII", binary)
    if (magic, cpu, kind) != (0xfeedfacf, 0x01000007, 11):
        raise ValueError("Expected an x86_64 Mach-O kext bundle")
    if any(v in binary for v in (b"/Users/", b"/home/", b"\\Users\\")):
        raise ValueError("Local path found in executable")


def verify_pair(version, bundles):
    if set(bundles) != set(CONFIGS) or not re.fullmatch(VERSION, version):
        raise ValueError("Expected Release and Debug for one numeric version")
    for config, marker in zip(CONFIGS, (b"REL-", b"DBG-")):
        info, binary = bundles[config]
        verify_bundle(version, info, binary)
        # Lilu embeds these prefixes in its VersionInfo property.
        if not re.search(marker + rb".{3}-\d{4}-\d\d-\d\d\x00", binary):
            raise ValueError(f"Missing {config} build marker")
    if bundles["Release"][1] == bundles["Debug"][1]:
        raise ValueError("Release and Debug executables must be distinct")


def metadata(commit, root):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Expected a full source commit")
    # Preserve the original plists, executables and full notices. The ZIP
    # comment is accessible with unzip -z and adds no extracted files.
    comment = f"Source: {REPO}/commit/{commit}\n".encode()
    for path in NOTICES:
        comment += f"\n--- {path} ---\n".encode() + (root / path).read_bytes()
    if len(comment) > 65535:
        raise ValueError("Notices exceed the ZIP comment limit")
    return comment


PATHS = tuple("CSRUSBFixup.kext/" + part for part in PARTS)


def read_package(raw, commit, root=ROOT):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sorted(archive.namelist()) != sorted(PATHS):
            raise ValueError("Unexpected ZIP layout")
        if archive.comment != metadata(commit, root):
            raise ValueError("Source or license notice mismatch")
        for entry in archive.infolist():
            mode = 0o100755 if "/MacOS/" in entry.filename else 0o100644
            if entry.external_attr >> 16 != mode or entry.file_size > 16 * 1024 * 1024:
                raise ValueError("Unexpected file mode or size")
        return tuple(archive.read(path) for path in PATHS)


def filenames(name):
    return {config: f"CSRUSBFixup-{name}-{config.upper()}.zip" for config in CONFIGS}


def check_pin(root, tag, bundles):
    pin = root / "docs/releases" / (tag[1:] + ".sha256")
    if pin.exists() and sha256(bundles["Release"][1]) != pin.read_text().strip():
        raise ValueError("Release executable differs from the recorded hardware build")


def package(out, tag, version, commit, bundles, root=ROOT):
    verify_pair(version, bundles)
    if tag is not None:
        channel(tag, version)
        check_pin(root, tag, bundles)
    name = tag[1:] if tag else f"{version}-dev.{commit[:12]}"
    comment = metadata(commit, root)
    out.mkdir(parents=True, exist_ok=True)
    targets = {config: out / filename for config, filename in filenames(name).items()}
    for target in targets.values():
        if target.exists():
            raise FileExistsError(target)
    for config, target in targets.items():
        with zipfile.ZipFile(target, "x") as archive:
            archive.comment = comment
            for path, data in zip(PATHS, bundles[config]):
                entry = zipfile.ZipInfo(path)
                entry.create_system = 3
                entry.external_attr = (0o100755 if "/MacOS/" in path else 0o100644) << 16
                archive.writestr(entry, data, zipfile.ZIP_DEFLATED, compresslevel=9)
        raw = target.read_bytes()
        if read_package(raw, commit, root) != bundles[config]:
            raise ValueError("ZIP readback failed")
        print(sha256(raw), target.name)
    return targets


def download_notes(tag, digests):
    names = filenames(tag[1:])
    link = f"{REPO}/releases/download/{tag}"
    return (f"**[Release]({link}/{names['Release']})** for normal use · "
            f"[Debug]({link}/{names['Debug']}) for diagnostics. Install only one.\n\n"
            "<details>\n<summary>ZIP checksums (SHA-256)</summary>\n\n"
            f"- Release · `{digests['Release']}`\n"
            f"- Debug · `{digests['Debug']}`\n\n</details>\n\n"
            f"[Setup and rollback]({REPO}/blob/main/docs/install.md) · "
            f"[Compatibility]({REPO}/blob/main/docs/compatibility.md) · "
            f"[Licenses]({REPO}/blob/main/THIRD_PARTY.md)")


def release_notes(tag, commit, digests, root=ROOT):
    source = root / "docs/releases" / (tag[1:] + ".md")
    notes = (source.read_text(encoding="utf-8").strip() if source.exists() else
             "Experimental build for x86_64 Sequoia 24H326 and USB 0A12:0001 revision 0x8891.")
    return github_notes(f"{notes}\n\nBuilt from [`{commit[:12]}`]({REPO}/commit/{commit}). "
                        "Hardware results apply only to the tested configuration.\n\n"
                        f"{download_notes(tag, digests)}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Proposed version tag. Omit for a CI snapshot.")
    parser.add_argument("--out", type=Path, default=ROOT / "build/dist")
    args = parser.parse_args()
    version = (ROOT / "VERSION").read_text().strip()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    bundles = {config: tuple((ROOT / "build" / config / "CSRUSBFixup.kext" / path).read_bytes()
                             for path in PARTS) for config in CONFIGS}
    package(args.out, args.tag, version, commit, bundles)


if __name__ == "__main__":
    main()
