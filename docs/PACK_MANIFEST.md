# Pack manifest

A pack is a versioned set of files (ZIM archives and other assets). Its manifest is one JSON file that describes the files; it holds no content. Schema: [`schemas/pack.schema.json`](../schemas/pack.schema.json) (JSON Schema 2020-12), manifest `schema_version` 1.

## Rules
- **Checksum algorithm: SHA-256**, lowercase hex, 64 characters, over the exact file bytes. No other algorithm is accepted.
- `version` and dependency versions are exact `MAJOR.MINOR.PATCH`. Ranges are not supported yet.
- `path` is relative to the pack root, with no `.` or `..` segments and no absolute paths.
- `total_bytes` must equal the sum of `bytes` over `archives` and `assets`.
- Every file's `license_ref` must match an `id` in `licenses`. Each license's `attribution_ref` points to its entry in `docs/LICENSES.md` (#9), which holds the source URL and attribution text.
- No unknown fields. Paths must be unique across `archives` and `assets`. A pack must not depend on itself.

## Example
```json
{
  "schema_version": 1,
  "id": "synthetic-orbit",
  "version": "1.0.0",
  "title": "Synthetic Orbit Pack",
  "archives": [
    {"path": "zim/synthetic-fixture.zim", "bytes": 61300, "sha256": "<64 hex chars>", "license_ref": "cc0"}
  ],
  "assets": [
    {"path": "media/diagram.png", "bytes": 74, "sha256": "<64 hex chars>", "license_ref": "cc0"}
  ],
  "dependencies": [{"id": "base-engine-data", "version": "2.1.0"}],
  "licenses": [{"id": "cc0", "spdx": "CC0-1.0", "attribution_ref": "synthetic-fixture"}],
  "total_bytes": 61374
}
```
Full file: `tests/fixtures/pack-manifests/valid/full.json`.

## Validate
```bash
pip install jsonschema
python scripts/validate_pack.py tests/fixtures/pack-manifests/valid/full.json
python -m unittest tests/test_pack_manifest.py
```
Fixtures: `tests/fixtures/pack-manifests/valid/` (must pass) and `tests/fixtures/pack-manifests/invalid/` (each must fail with the message listed in the test).

## Follow-ups (not in this change)
- **Signing:** the manifest has no signature field yet. A signature scheme and key handling need their own decision; add a field in a new `schema_version` or as an optional field then.
- Downloader and file verification against these hashes: #6, see [PACKS.md](PACKS.md).
