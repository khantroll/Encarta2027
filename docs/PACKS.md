# Pack installer (E06)

Installs a content pack described by a [pack manifest](PACK_MANIFEST.md): checks free space, downloads with resume, verifies every file, then activates the new version atomically. The previous version is kept for rollback. Code: [`app/packs.py`](../app/packs.py) (Python standard library; manifest validation reuses `scripts/validate_pack.py`, which needs `jsonschema`). Command line and Python API only; no UI.

## Run
```bash
pip install -r tests/requirements.txt
python -m app.packs --root ~/packstore install https://example.org/packs/orbit/manifest.json
python -m app.packs --root ~/packstore status
python -m app.packs --root ~/packstore verify orbit
python -m app.packs --root ~/packstore rollback orbit
```
File URLs are resolved relative to the manifest URL (`zim/x.zim` next to `manifest.json`). Only `http` and `https` are accepted. Failures exit 1 with an `error:` line.

## Store layout
```
ROOT/staging/<sha256>.part           partial downloads, keyed by the expected SHA-256
ROOT/packs/<id>/versions/<version>/  verified files at their manifest paths, plus manifest.json
ROOT/packs/<id>/state.json           {"active": "<version>", "previous": "<version>" | null}
ROOT/.lock                           held while an install or rollback runs
```
Staging and versions live under one root, so every move is a rename on one filesystem.

## Steps
1. **Manifest:** fetched (max 1 MB) and validated with the E05 schema and cross-field rules. An invalid manifest stops the install before any file is requested.
2. **Disk preflight:** needs `bytes still to download + staging margin` free on the store's filesystem. Otherwise it refuses and prints every number, e.g. `need 61,374 bytes (60,374 to download + 1,000 staging margin), only 60,000 bytes free on /path`. Bytes already staged by an interrupted run are subtracted. Default margin: the larger of 100 MB and 5% of the pack (`--margin` overrides). A disk that fills up mid-download stops the install and keeps the partial file.
3. **Download with resume:** each file goes to `staging/<sha256>.part`. If a part exists, the request sends `Range: bytes=N-` and appends. A server that answers 200 instead of 206 is restarted from byte 0; a 206 at the wrong offset is an error; a 416 discards the part. Dropped connections are retried automatically (`--retries`, default 3); after that the partial file stays and the next `install` resumes it.
4. **Integrity:** the server's size must equal the manifest's `bytes`, and extra data is refused. The finished file's SHA-256 must match the manifest, otherwise the file is deleted. Every archive must also pass a ZIM structure check: header magic, major version 5 or 6, and libzim's own MD5 trailer over the file. That catches a damaged ZIM even when the manifest hash was computed over the damaged bytes.
5. **Atomic activation:** verified files are moved into `versions/.<version>.incoming`, which is renamed to `versions/<version>`. Then `state.json` is rewritten through a temp file, fsync and `os.replace`. That rename is the switch: before it the old version is active, after it the new one is. Any failure in steps 1–4, or before the rename, leaves the previous version active and untouched.
6. **Prune:** only the `active` and `previous` versions are kept.

**Rollback** swaps `active` and `previous` with the same atomic rename, after re-verifying the previous version's sizes, hashes and ZIM checksums. A damaged previous version is not activated. Rolling back twice returns to the newer version. **Verify** re-hashes the active version and reports missing, resized or altered files.

`PackStore.active_archives()` returns the ZIM paths of all active packs, for handing to kiwix-serve or a provider. The viewer does not use it yet.

## Tests
`tests/test_packs.py` runs against a loopback HTTP server with Range support and injected faults, using small in-memory fixtures (synthetic ZIM-shaped files plus one real python-libzim fixture). It covers interrupted transfers (manual and automatic resume, a server without Range support), bad checksum, corrupt archive, size mismatch, invalid manifest, simulated low disk (injected `free_space`), a failure during the state switch, rollback, pruning, on-disk corruption, the lock and the CLI. CI runs it in the `viewer` job (`discover -s tests`) with the outbound network blocked.

## Not in this change
- Real archive downloads (E10), UI, and E07 hardening.
- Dependency resolution: `dependencies` are validated but not installed or checked against active packs.
- Manifest signing (see [PACK_MANIFEST.md](PACK_MANIFEST.md)); trust rests on the manifest URL for now.
- A stale `.lock` left by a crash must be deleted by hand; the error says where it is.
- Windows: written for it (`os.replace`, no symlinks) but not run there.
