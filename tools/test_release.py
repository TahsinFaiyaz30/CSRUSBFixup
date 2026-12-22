"""Offline checks for GitHub release channels and packaging."""
from pathlib import Path
import hashlib
import plistlib
import struct
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import distribute as dist


class ReleaseTests(unittest.TestCase):
    def test_channel(self):
        for suffix, expected in (("", "stable"), ("-beta.1", "beta"), ("-rc.23", "rc"), ("-alpha.2", "alpha")):
            self.assertEqual(dist.channel("v0.3.5" + suffix, "0.3.5"), expected)

    def test_github_notes(self):
        notes = "USB startup timing\n\n> [!WARNING]\n> One of two warm starts passed.\n"
        links, body = dist.github_notes(notes).split("\n\n", 1)
        self.assertEqual(body, notes)
        releases = f"{dist.REPO}/releases"
        self.assertIn(f"[Final releases]({releases}?q=prerelease%3Afalse)", links)
        self.assertIn(f"[Pre-releases]({releases}?q=prerelease%3Atrue)", links)
        self.assertIn(f"[All versions]({releases})", links)

    def test_refusals(self):
        for tag in ("v1.0.0", "0.3.5", "v0.3.5-beta", "v0.3.5-rc.0", "v0.3.5-rc.01",
                    "v0.3.5/rc.2", "v0.3.5beta", "v0.3.5-beta.1\n", "v0.3.5+dirty", ""):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                dist.channel(tag, "0.3.5")

    def setUp(self):
        self.version = (ROOT / "VERSION").read_text().strip()
        template = (ROOT / "src/CSRUSBFixup/Info.plist.in").read_text()
        self.info = template.replace("@VERSION@", self.version).replace(
            "@BUNDLE_ID@", "local.csrusbfixup.CSRUSBFixup").encode()
        self.binary = struct.pack("<IIII", 0xfeedfacf, 0x01000007, 3, 11)

    def test_wrong_bundle(self):
        for field in ("CFBundleVersion", "CFBundleShortVersionString", "CFBundleExecutable",
                      "CFBundlePackageType", "CFBundleIdentifier", "OSBundleLibraries"):
            data = plistlib.loads(self.info)
            del data[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                dist.verify_bundle(self.version, plistlib.dumps(data), self.binary)
        for binary in (bytes(16), self.binary + b"/Users/example"):
            with self.assertRaises(ValueError):
                dist.verify_bundle(self.version, self.info, binary)

    def test_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            args = (out, self.version, self.version, "a" * 40, self.info, self.binary, "Test build")
            archive = dist.package(*args)
            with zipfile.ZipFile(archive) as z:
                paths = {p.split("/", 1)[1] for p in z.namelist()}
                expected = {*dist.DOCS, "SOURCE_COMMIT", "README.md",
                            *("CSRUSBFixup.kext/" + p for p in dist.PARTS)}
                self.assertEqual(paths, expected)
                exe = archive.stem + "/CSRUSBFixup.kext/" + dist.PARTS[1]
                self.assertEqual(z.getinfo(exe).external_attr >> 16, 0o100755)
            self.assertEqual(archive.with_suffix(".zip.sha256").read_text(),
                             f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")
            with self.assertRaises(FileExistsError):
                dist.package(*args)


if __name__ == "__main__":
    unittest.main()
