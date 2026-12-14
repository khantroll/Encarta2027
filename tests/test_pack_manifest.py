"""Pack manifest fixtures: every valid file passes, every invalid file fails with its expected message.

Run: python -m unittest tests/test_pack_manifest.py   (needs: pip install jsonschema)
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from jsonschema import Draft202012Validator  # noqa: E402
from validate_pack import SCHEMA, errors_for  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "pack-manifests"
EXPECTED = {
    "missing-sha256": "archives/0: 'sha256' is a required property",
    "uppercase-sha256": "archives/0/sha256: 'FBE96C",
    "short-sha256": "archives/0/sha256: 'abc123' does not match",
    "sha1-hash": "archives/0/sha256: 'aaaaaaaa",
    "duplicate-license-id": "licenses: duplicate license id 'cc0'",
    "duplicate-dependency-id": "dependencies: duplicate dependency id 'base-engine-data'",
    "case-colliding-paths": "duplicate file path 'zim/synthetic-fixture.zim' (compared case-insensitively)",
    "unknown-field": "(root): Additional properties are not allowed ('extra'",
    "bytes-wrong-type": "archives/0/bytes: '61300' is not of type 'integer'",
    "bad-dependency-version": "dependencies/0/version: '^2.1' does not match",
    "root-not-object": "(root): [1, 2] is not of type 'object'",
    "absolute-path": "archives/0/path: '/abs/x.zim' does not match",
    "backslash-path": "archives/0/path:",
    "missing-total-bytes": "(root): 'total_bytes' is a required property",
    "empty-license-ref": "assets/0/license_ref: '' should be non-empty",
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


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_pack.py"), *args],
                              capture_output=True, text=True)

    def test_exit_codes(self):
        self.assertEqual(self.run_cli(str(FIX / "valid" / "full.json")).returncode, 0)
        self.assertEqual(self.run_cli(str(FIX / "invalid" / "wrong-total.json")).returncode, 1)

    def test_unreadable_files_are_reported_not_crashed(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d, "bad.json")
            bad.write_bytes(b"\xff\xfe not utf-8")
            r = self.run_cli(str(bad), str(Path(d, "missing.json")))
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.count("cannot read manifest"), 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)


class Schema(unittest.TestCase):
    def test_schema_is_valid(self):
        Draft202012Validator.check_schema(SCHEMA)


if __name__ == "__main__":
    unittest.main()
