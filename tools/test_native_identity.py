"""Regression fixtures for the offline 24H326 cache reader. No daemon writes."""
from hashlib import sha256
from pathlib import Path
import runpy
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
identity = runpy.run_path(str(ROOT / "tools/native_identity.py"))
verify = identity["verified_original"]
csr, blue = identity["CSR"], identity["BLUE"]


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original, _ = verify(identity["DAEMON"].read_bytes())

    def test_catalog(self):
        rows = subprocess.check_output([ROOT / "build/test_patch_sites", "--catalog"], text=True)
        entries = []
        for row in rows.splitlines():
            _, off, _, edit, old, new = row.split()
            entries.append((int(off) + int(edit), bytes.fromhex(old), bytes.fromhex(new)))
        self.assertEqual(sorted(entries), sorted(csr))
        last = 0
        for off, old, new in sorted(csr + blue):
            self.assertGreaterEqual(off, last)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)
            self.assertTrue(self.original.startswith(old, off))
            last = off + len(old)

    def test_observed_views_and_fully_cached_releases(self):
        for changes, expected in (
            ((), identity["ORIGINAL"]),
            (csr[:8] + blue, identity["HISTORICAL"]),
            (csr[:2] + blue[:1] + blue[2:], "8ce49a47582427abd3e019dd231a4b8f1204f55cd43049757668c3eee5dcee1a"),
            (csr[:2] + blue, "0a238bd247634531e7ae39b077d9e7973f613b0567a0f27d14a8a888f7f9c2ee"),
            (csr[:2] + csr[8:10] + blue, "51fcea86dedb8edb0ba3b58506a8ecee1db75a78197b2b1d578e9636410d9f7f"),
            (csr[:10] + blue, None),
            (csr + blue, None),
        ):
            with self.subTest(expected=expected):
                sample = bytearray(self.original)
                for off, old, new in changes:
                    sample[off:off + len(old)] = new
                before = sha256(sample).hexdigest()
                if expected:
                    self.assertEqual(before, expected)
                clean, seen = verify(sample)
                self.assertEqual(clean, self.original)
                self.assertEqual(seen, [e[0] for e in changes])
                self.assertEqual(sha256(sample).hexdigest(), before)

    def test_unknown_or_torn_edit(self):
        sample = bytearray(self.original)
        for off, old, new in csr + blue:
            with self.subTest(off=hex(off)):
                sample[off:off + len(old)] = new
                sample[off] = next(x for x in range(256) if x not in (old[0], new[0]))
                with self.assertRaisesRegex(ValueError, "unknown edit"):
                    verify(sample)
                sample[off:off + len(old)] = old
        sample[0x65e3dc] = 0x0f
        with self.assertRaisesRegex(ValueError, "unknown edit"):
            verify(sample)

    def test_prior_usb_helper_and_torn_interval(self):
        sample = bytearray(self.original)
        for off, old, new in csr[-2:]:
            sample[off:off+len(old)] = identity["USB034"] if off == 0xd38c4 else new
        self.assertEqual(verify(sample), (self.original, [0xd38c4, 0xd3b0d]))
        sample[0xd38c4+89] = 0x40
        with self.assertRaisesRegex(ValueError, "unknown edit"):
            verify(sample)

    def test_usb_call_requires_helper(self):
        sample = bytearray(self.original)
        off, old, new = csr[-1]
        self.assertEqual(off, 0xd3b0d)
        sample[off:off+len(old)] = new
        with self.assertRaisesRegex(ValueError, "USB call without helper"):
            verify(sample)

    def test_unrelated_changes_and_partial_pages(self):
        for off, error in ((0x65e3db, "signed slot"), (0x849580, "signed slot"),
                           (0xa6e6ff, "signed slot"), (0x14c7f8f, "signed slot"),
                           (0xa6e734, "CodeDirectory"), (0x14c7fc4, "CodeDirectory"),
                           (0, "original whole file"), (-1, "original whole file")):
            with self.subTest(off=hex(off)):
                sample = bytearray(self.original)
                sample[off] ^= 1
                with self.assertRaisesRegex(ValueError, error):
                    verify(sample)
        with self.assertRaisesRegex(ValueError, "file size"):
            verify(self.original[:-1])

    def test_original_pin_does_not_replace_historical_pin(self):
        with patch.dict(verify.__globals__, HISTORICAL="0" * 64):
            with self.assertRaisesRegex(ValueError, "historical whole file"):
                verify(self.original)


if __name__ == "__main__":
    unittest.main()
