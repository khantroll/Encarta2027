#!/usr/bin/env python3
"""Validate pack manifests against schemas/pack.schema.json plus cross-field rules.

Usage: validate_pack.py MANIFEST.json [...]   (exit 1 if any manifest is invalid)
"""
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = json.loads((Path(__file__).parent.parent / "schemas" / "pack.schema.json").read_text())


def message(e) -> str:
    if e.validator == "not":  # only used by the file path rule
        return f"{e.instance!r} must not contain '.' or '..' segments"
    if e.validator == "const":
        return f"{e.instance!r} is not supported; expected {e.validator_value!r}"
    return e.message


def errors_for(manifest) -> list[str]:
    """Human-readable problems, empty if valid. Cross-field rules run only once the schema passes."""
    out = [
        f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {message(e)}"
        for e in sorted(Draft202012Validator(SCHEMA).iter_errors(manifest), key=lambda e: list(map(str, e.absolute_path)))
    ]
    if out:
        return out
    files = manifest["archives"] + manifest["assets"]
    total = sum(f["bytes"] for f in files)
    if total != manifest["total_bytes"]:
        out.append(f"total_bytes: {manifest['total_bytes']} does not equal the sum of file sizes ({total})")
    paths = [f["path"].lower() for f in files]  # case-fold: collide on case-insensitive filesystems
    out += [f"path: duplicate file path {p!r} (compared case-insensitively)" for p in sorted({p for p in paths if paths.count(p) > 1})]
    for key, label in (("licenses", "license"), ("dependencies", "dependency")):
        ids = [x["id"] for x in manifest[key]]
        out += [f"{key}: duplicate {label} id {i!r}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    known = {lic["id"] for lic in manifest["licenses"]}
    out += [f"license_ref: {f['path']!r} refers to unknown license {f['license_ref']!r}"
            for f in files if f["license_ref"] not in known]
    if any(d["id"] == manifest["id"] for d in manifest["dependencies"]):
        out.append(f"dependencies: pack {manifest['id']!r} depends on itself")
    return out


def main(argv) -> int:
    bad = 0
    for name in argv:
        try:
            errs = errors_for(json.loads(Path(name).read_text()))
        except (OSError, ValueError) as e:  # ValueError covers bad UTF-8 and bad JSON
            errs = [f"cannot read manifest: {e}"]
        for e in errs:
            print(f"{name}: {e}")
        bad += bool(errs)
        if not errs:
            print(f"{name}: ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
