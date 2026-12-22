"""Build a public, allowlisted release archive from the validated x86_64 bundle."""
import argparse
import hashlib
import os
from pathlib import Path
import plistlib
import re
import struct
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/TahsinFaiyaz30/CSRUSBFixup"
PARTS = ("Contents/Info.plist", "Contents/MacOS/CSRUSBFixup")
DOCS = ("LICENSE", "THIRD_PARTY.md", "LICENSES/Lilu.txt", "LICENSES/MacKernelSDK.txt")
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


def package(out, name, version, commit, info, binary, notes, root=ROOT):
    verify_bundle(version, info, binary)
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Expected a full source commit")
    out.mkdir(parents=True, exist_ok=True)
    folder = "CSRUSBFixup-" + name
    target = out / (folder + ".zip")
    files = {p: (root / p).read_bytes() for p in DOCS}
    files["SOURCE_COMMIT"] = (commit + "\n").encode()
    files["README.md"] = (notes.strip() + "\n\n" +
                          f"[Source]({REPO}/tree/{commit}) · " +
                          f"[Setup and rollback]({REPO}/blob/main/docs/install.md) · " +
                          f"[Compatibility]({REPO}/blob/main/docs/compatibility.md)\n").encode()
    files.update({"CSRUSBFixup.kext/" + part: data for part, data in zip(PARTS, (info, binary))})
    with zipfile.ZipFile(target, "x") as archive:
        for path, data in sorted(files.items()):
            entry = zipfile.ZipInfo(folder + "/" + path)
            entry.create_system = 3
            entry.external_attr = (0o100755 if path.endswith("/MacOS/CSRUSBFixup") else 0o100644) << 16
            archive.writestr(entry, data, zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() or len(archive.namelist()) != len(files):
            raise ValueError("Incomplete ZIP")
        for path, data in files.items():
            if archive.read(folder + "/" + path) != data:
                raise ValueError("ZIP readback failed for " + path)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_bytes(f"{digest}  {target.name}\n".encode())
    print(digest, target.name)
    return target


def assemble(out, tag, version, commit, info, binary, root=ROOT):
    """Package a snapshot or a proposed release without creating a Git ref."""
    stage = channel(tag, version) if tag is not None else "snapshot"
    name = tag[1:] if tag else f"{version}-dev.{commit[:12]}"
    # If a release records a hardware-tested binary, never silently ship a
    # different build under that tag. Snapshots are still available for review.
    pin = root / "docs/releases" / (name + ".sha256")
    if pin.exists() and hashlib.sha256(binary).hexdigest() != pin.read_text().strip():
        raise ValueError("Release executable differs from the recorded hardware build")
    notes_path = root / "docs/releases" / (name + ".md")
    notes = (notes_path.read_text(encoding="utf-8").strip() if notes_path.exists() else
             f"CSRUSBFixup **{name}** · {stage} build for x86_64 Sequoia 24H326 and USB 0A12:0001 revision 0x8891.")
    notes += (f"\n\nBuilt from [`{commit[:12]}`]({REPO}/commit/{commit}). "
              "CI checks the kext and synthetic fixtures. Hardware observations apply only to the tested setup."
              f"\n\nExecutable SHA-256 · `{hashlib.sha256(binary).hexdigest()}`\n\n"
              f"[Test results]({REPO}/blob/main/docs/compatibility.md) · "
              f"[Precautions and rollback]({REPO}/blob/main/docs/install.md)\n")
    package(out, name, version, commit, info, binary, notes, root)
    (out / "release.md").write_bytes(github_notes(notes).encode())
    return stage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Release tag. Omit for a CI snapshot.")
    args = parser.parse_args()
    version = (ROOT / "VERSION").read_text().strip()
    if not re.fullmatch(VERSION, version):
        raise ValueError("Invalid VERSION")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    content = ROOT / "build/Release/CSRUSBFixup.kext"
    info, binary = [(content / path).read_bytes() for path in PARTS]
    stage = assemble(ROOT / "build/dist", args.tag, version, commit, info, binary, ROOT)
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            print(f"channel={stage}", file=stream)


if __name__ == "__main__":
    main()
