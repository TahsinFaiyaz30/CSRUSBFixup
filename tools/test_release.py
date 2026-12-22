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
        names = dist.filenames("0.3.5-dev." + run["head_sha"][:12])
        files = [{"name": name, "id": i, "expired": False} for i, name in enumerate(names.values(), 45)]
        responses = {"runs/123": run, "workflows/build.yml": {"id": 42},
                     "runs/123/artifacts": {"artifacts": files}}
        with patch.object(promote, "api", side_effect=responses.__getitem__), patch.object(promote, "git",
                        return_value=b"0.3.5") as git:
            expected = (run, dict(zip(dist.CONFIGS, files)))
            self.assertEqual(promote.select_build("123"), expected)
            git.assert_any_call("merge-base", "--is-ancestor", run["head_sha"], "HEAD")
            for artifact in files:
                self.assertEqual(promote.select_build(f"123/artifacts/{artifact['id']}"), expected)
                with patch.dict(artifact, expired=True), self.assertRaises(ValueError):
                    promote.select_build("123")
            with self.assertRaises(ValueError):
                promote.select_build("123/artifacts/999")
            for change in ({"head_repository": {"full_name": "fork/repo"}}, {"event": "pull_request"},
                           {"conclusion": "failure"}, {"workflow_id": 5}, {"head_sha": "main"}):
                with patch.dict(run, change), self.assertRaises(ValueError):
                    promote.select_build("123")

    def test_promote_without_rebuilding(self):
        sha = "b" * 40
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in dist.NOTICES:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes((ROOT / name).read_bytes())
            pin = root / "docs/releases" / (self.version + ".sha256")
            pin.parent.mkdir(parents=True)
            pin.write_text("0" * 64)
            with self.assertRaisesRegex(ValueError, "hardware build"):
                dist.package(root / "final", "v" + self.version, self.version, sha, self.pair, root)
            pin.write_text(hashlib.sha256(self.binary).hexdigest())
            snapshot = dist.package(root / "snapshot", None, self.version, sha, self.pair, root)
            raw = {c: p.read_bytes() for c, p in snapshot.items()}
            bundles = {c: dist.read_package(b, sha, root) for c, b in raw.items()}
            self.assertEqual(bundles, self.pair)
            for stage in ("alpha", "beta", "rc", "final"):
                tag, = promote.plan(self.version, stage, [], []).values()
                result = dist.package(root / stage, tag, self.version, sha, bundles, root)
                self.assertEqual({c: f.read_bytes() for c, f in result.items()}, raw)
                self.assertEqual({c: f.name for c, f in result.items()}, dist.filenames(tag[1:]))
                hashes = {c: dist.sha256(b) for c, b in raw.items()}
                notes = dist.release_notes(tag, sha, hashes, root)
                for c, f in result.items():
                    self.assertIn(f"/releases/download/{tag}/{f.name}", notes)
                    self.assertIn(hashes[c], notes)
            with self.assertRaises(ValueError):
                dist.read_package(raw["Debug"], "a" * 40, root)
            with patch.object(promote, "api", return_value=raw["Debug"]), self.assertRaises(ValueError):
                promote.fetch({"id": 45, "digest": "sha256:" + dist.sha256(raw["Release"])})

    def test_wrong_pair(self):
        for bad in ({"Release": self.pair["Release"]}, {"Debug": self.pair["Debug"]},
                    {"Release": self.pair["Debug"], "Debug": self.pair["Release"]},
                    dict(self.pair, Debug=self.pair["Release"])):
            with self.assertRaises(ValueError):
                dist.verify_pair(self.version, bad)

    def setUp(self):
        self.version = (ROOT / "VERSION").read_text().strip()
        template = (ROOT / "src/CSRUSBFixup/Info.plist.in").read_text()
        self.info = template.replace("@VERSION@", self.version).replace(
            "@BUNDLE_ID@", "local.csrusbfixup.CSRUSBFixup").encode()
        header = struct.pack("<IIII", 0xfeedfacf, 0x01000007, 3, 11)
        self.binary = header + b"REL-035-2026-12-21\x00"
        self.pair = {"Release": (self.info, self.binary),
                     "Debug": (self.info, header + b"DBG-035-2026-12-21\x00")}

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
            args = (out, None, self.version, "a" * 40, self.pair)
            packages = dist.package(*args)
            self.assertEqual(set(out.iterdir()), set(packages.values()))
            self.assertEqual(set(packages), {"Release", "Debug"})
            for config, archive in packages.items():
                self.assertTrue(archive.name.endswith("-" + config.upper() + ".zip"))
                with zipfile.ZipFile(archive) as z:
                    self.assertEqual(z.namelist(), ["CSRUSBFixup.kext/Contents/Info.plist",
                                                    "CSRUSBFixup.kext/Contents/MacOS/CSRUSBFixup"])
                    self.assertEqual(z.getinfo(dist.PATHS[1]).external_attr >> 16, 0o100755)
                    for notice in dist.NOTICES:
                        self.assertIn((ROOT / notice).read_bytes(), z.comment)
                changed = io.BytesIO(archive.read_bytes())
                with zipfile.ZipFile(changed, "a") as z:
                    z.writestr("README.md", "unexpected")
                with self.assertRaises(ValueError):
                    dist.read_package(changed.getvalue(), "a" * 40)
            with self.assertRaises(FileExistsError):
                dist.package(*args)


if __name__ == "__main__":
    unittest.main()
