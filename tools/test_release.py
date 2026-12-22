"""Offline checks for GitHub release channels and packaging."""
from pathlib import Path
import hashlib
import io
import plistlib
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import distribute as dist
import promote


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

    def test_automatic_review(self):
        tags = ["v0.3.5", "v0.3.6-beta.9", "v0.3.6-beta.10"]
        self.assertEqual(promote.plan("0.3.6", "auto", tags, []),
                         {"pre": "v0.3.6-beta.11", "final": "v0.3.6"})
        self.assertEqual(promote.plan("0.3.6", "auto", tags, [tags[-1]]), {})
        for old in ("0.3.5", "0.3.4"):
            self.assertEqual(promote.plan(old, "auto", tags, []), {})

    def test_manual_promotion(self):
        tags = ["v0.3.5", "v0.3.6-beta.1"]
        for channel, number in (("beta", 2), ("alpha", 1), ("rc", 1)):
            self.assertEqual(promote.plan("0.3.6", channel, tags, []),
                             {"pre": f"v0.3.6-{channel}.{number}"})
        self.assertEqual(promote.plan("0.3.6", "final", tags, []), {"final": "v0.3.6"})
        for version, channel in (("0.3.5", "final"), ("0.3.6", "other"), ("0.3.6\n", "beta")):
            with self.assertRaises(ValueError):
                promote.plan(version, channel, tags, [])

    def test_build_links(self):
        link = f"{dist.REPO}/actions/runs/123"
        self.assertEqual(promote.source_ids(""), (None, None))
        self.assertEqual(promote.source_ids(link), ("123", None))
        self.assertEqual(promote.source_ids("123"), ("123", None))
        self.assertEqual(promote.source_ids(link + "/artifacts/45"), ("123", "45"))
        self.assertEqual(promote.source_ids("artifact:45"), (None, "45"))
        for bad in (link.replace("TahsinFaiyaz30", "fork"), "-1", "123/../456", "latest"):
            with self.assertRaises(ValueError):
                promote.source_ids(bad)

    def test_source_checks(self):
        run = {"id": 123, "head_sha": "a" * 40, "head_repository": {"full_name": promote.SLUG},
               "path": ".github/workflows/build.yml", "workflow_id": 42, "event": "push",
               "status": "completed", "conclusion": "success"}
        artifact = {"name": promote.ARTIFACT, "id": 45, "expired": False}
        responses = {"runs/123": run, "workflows/build.yml": {"id": 42},
                     "runs/123/artifacts": {"artifacts": [artifact]}}
        with patch.object(promote, "api", side_effect=responses.__getitem__), patch.object(promote, "git") as git:
            self.assertEqual(promote.select_build("123"), (run, artifact))
            git.assert_called_once_with("merge-base", "--is-ancestor", run["head_sha"], "HEAD")
            for change in ({"head_repository": {"full_name": "fork/repo"}}, {"event": "pull_request"},
                           {"conclusion": "failure"}, {"workflow_id": 5}, {"head_sha": "main"}):
                with patch.dict(run, change), self.assertRaises(ValueError):
                    promote.select_build("123")
            with patch.dict(artifact, expired=True), self.assertRaises(ValueError):
                promote.select_build("123")

    def test_promote_without_rebuilding(self):
        sha = "b" * 40
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in dist.DOCS:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes((ROOT / name).read_bytes())
            pin = root / "docs/releases" / (self.version + ".sha256")
            pin.parent.mkdir(parents=True)
            pin.write_text("0" * 64)
            with self.assertRaisesRegex(ValueError, "hardware build"):
                dist.assemble(root / "final", "v" + self.version, self.version, sha,
                              self.info, self.binary, root)
            pin.write_text(hashlib.sha256(self.binary).hexdigest())
            dist.assemble(root / "snapshot", None, self.version, sha, self.info, self.binary, root)
            raw = io.BytesIO()
            with zipfile.ZipFile(raw, "w") as archive:
                for path in (root / "snapshot").iterdir():
                    archive.write(path, path.name)
            raw = raw.getvalue()
            digest = "sha256:" + hashlib.sha256(raw).hexdigest()
            files = promote.bundle(raw, digest, self.version, sha)
            self.assertEqual(files, (self.info, self.binary))
            for stage, tag in promote.plan(self.version, "auto", [], []).items():
                dist.assemble(root / stage, tag, self.version, sha, *files, root=root)
                archive = next((root / stage).glob("*.zip"))
                with zipfile.ZipFile(archive) as z:
                    self.assertEqual(z.read(archive.stem + "/SOURCE_COMMIT"), (sha + "\n").encode())
                    for part, expected in zip(dist.PARTS, files):
                        self.assertEqual(z.read(archive.stem + "/CSRUSBFixup.kext/" + part), expected)
            for wrong in ((raw + b"!", digest, self.version, sha), (raw, digest, "1.2.3", sha),
                          (raw, digest, self.version, "a" * 40)):
                with self.assertRaises(ValueError):
                    promote.bundle(*wrong)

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
