"""Pack manifest fixtures: every valid file passes, every invalid file fails with its expected message.

Run: python -m unittest tests/test_pack_manifest.py   (needs: pip install jsonschema)
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from validate_pack import errors_for  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "packs"
EXPECTED = {
    "missing-sha256": "archives/0: 'sha256' is a required property",
    "uppercase-sha256": "archives/0/sha256:",
    "short-sha256": "archives/0/sha256:",
    "negative-bytes": "archives/0/bytes: -1 is less than the minimum of 0",
    "wrong-total": "total_bytes: 1 does not equal the sum of file sizes (61374)",
    "path-traversal": "archives/0/path: '../etc/passwd' must not contain",
    "unknown-license-ref": "license_ref: 'media/diagram.png' refers to unknown license 'gpl'",
    "bad-schema-version": "schema_version: 2 is not supported; expected 1",
    "bad-version": "version: '1.0' does not match",
    "duplicate-path": "path: duplicate file path 'zim/synthetic-fixture.zim'",
    "self-dependency": "dependencies: pack 'synthetic-orbit' depends on itself",
    "missing-licenses": "(root): 'licenses' is a required property",
}


def load(p):
    return json.loads(p.read_text())


class PackManifest(unittest.TestCase):
    def test_valid(self):
        files = sorted((FIX / "valid").glob("*.json"))
        self.assertTrue(files)
        for p in files:
            self.assertEqual(errors_for(load(p)), [], p.name)

    def test_invalid(self):
        files = sorted((FIX / "invalid").glob("*.json"))
        self.assertEqual({p.stem for p in files}, set(EXPECTED), "fixture/expectation mismatch")
        for p in files:
            errs = errors_for(load(p))
            self.assertTrue(any(EXPECTED[p.stem] in e for e in errs), f"{p.name}: {errs}")


if __name__ == "__main__":
    unittest.main()
