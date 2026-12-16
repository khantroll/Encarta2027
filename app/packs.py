"""Pack installer (E06): disk preflight, resumable download, integrity checks, atomic activation, rollback.

Python standard library only (manifest validation reuses scripts/validate_pack.py, which needs jsonschema).

Store layout under ROOT (one filesystem, so every move is a rename):
    ROOT/staging/<sha256>.part            partial downloads, keyed by expected hash (resumable)
    ROOT/packs/<id>/versions/<version>/   verified files at their manifest paths + manifest.json
    ROOT/packs/<id>/state.json            {"active": "<version>", "previous": "<version>" | null}

Activation is a single atomic os.replace of state.json. Until that rename succeeds the previously
active version stays active; a failed download, size mismatch, bad checksum or corrupt archive never
touches it. Rollback swaps "active" and "previous" the same way. Only active and previous are kept.

CLI:
    python -m app.packs --root DIR install MANIFEST_URL [--margin BYTES] [--retries N]
    python -m app.packs --root DIR status | verify PACK_ID | rollback PACK_ID
"""
import argparse
import errno
import hashlib
import http.client
import importlib.util
import json
import os
import shutil
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

CHUNK = 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
DEFAULT_MARGIN_MIN = 100 * 1000 * 1000  # 100 MB (decimal, like the storage plan)
DEFAULT_MARGIN_FRACTION = 0.05
STATE = "state.json"
MANIFEST = "manifest.json"

ZIM_MAGIC = 0x044D495A
ZIM_HEADER_BYTES = 80


def _load_validator():
    spec = importlib.util.spec_from_file_location(
        "validate_pack", Path(__file__).resolve().parent.parent / "scripts" / "validate_pack.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.errors_for


class PackError(Exception):
    pass


class InvalidManifest(PackError):
    pass


class InsufficientSpace(PackError):
    def __init__(self, pack: str, needed: int, remaining: int, margin: int, free: int, where: Path):
        self.needed, self.remaining, self.margin, self.free = needed, remaining, margin, free
        super().__init__(
            f"not enough free space to install {pack}: need {needed:,} bytes "
            f"({remaining:,} to download + {margin:,} staging margin), only {free:,} bytes free on {where}")


class DownloadInterrupted(PackError):
    """Transfer stopped early. The partial file is kept; installing again resumes it."""


class IntegrityError(PackError):
    """Wrong size, bad checksum or corrupt archive. The bad file is deleted; the active pack is untouched."""


class StoreLocked(PackError):
    pass


@dataclass(frozen=True)
class PackState:
    id: str
    active: str | None
    previous: str | None


def default_margin(total_bytes: int) -> int:
    return max(DEFAULT_MARGIN_MIN, int(total_bytes * DEFAULT_MARGIN_FRACTION))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def check_zim(path: Path) -> None:
    """Structural check of a ZIM file: header magic, major version, and libzim's own MD5 trailer."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        header = f.read(ZIM_HEADER_BYTES)
        if len(header) < ZIM_HEADER_BYTES:
            raise IntegrityError(f"{path.name}: corrupt archive (shorter than the ZIM header)")
        magic, major = struct.unpack_from("<IH", header, 0)
        (checksum_pos,) = struct.unpack_from("<Q", header, 72)
        if magic != ZIM_MAGIC:
            raise IntegrityError(f"{path.name}: corrupt archive (not a ZIM file)")
        if major not in (5, 6):
            raise IntegrityError(f"{path.name}: corrupt archive (unsupported ZIM major version {major})")
        if checksum_pos < ZIM_HEADER_BYTES or checksum_pos + 16 != size:
            raise IntegrityError(f"{path.name}: corrupt archive (checksum position {checksum_pos} does not fit file size {size})")
        f.seek(0)
        md5, left = hashlib.md5(), checksum_pos
        while left:
            chunk = f.read(min(CHUNK, left))
            if not chunk:
                raise IntegrityError(f"{path.name}: corrupt archive (truncated)")
            md5.update(chunk)
            left -= len(chunk)
        if md5.digest() != f.read(16):
            raise IntegrityError(f"{path.name}: corrupt archive (internal ZIM checksum does not match)")


def _fsync_dir(path: Path) -> None:
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def _inside(base: Path, rel: str) -> Path:
    target = (base / rel).resolve()
    if base.resolve() not in target.parents:
        raise InvalidManifest(f"path {rel!r} escapes the pack directory")
    return target


class PackStore:
    def __init__(self, root, free_space=None, retries: int = 3, timeout: float = 30.0,
                 retry_delay: float = 1.0, log=None):
        """free_space(path) -> bytes free; injectable so tests can simulate a low disk."""
        self.root = Path(root)
        self.staging = self.root / "staging"
        self.packs = self.root / "packs"
        self.free_space = free_space or (lambda p: shutil.disk_usage(p).free)
        self.retries, self.timeout, self.retry_delay = retries, timeout, retry_delay
        self.log = log or (lambda msg: None)
        self._errors_for = _load_validator()

    # ---- state -------------------------------------------------------------------------------
    def state(self, pack_id: str) -> PackState:
        p = self.packs / pack_id / STATE
        if not p.exists():
            return PackState(pack_id, None, None)
        d = json.loads(p.read_text())
        return PackState(pack_id, d.get("active"), d.get("previous"))

    def list_states(self) -> list:
        if not self.packs.is_dir():
            return []
        return [self.state(p.name) for p in sorted(self.packs.iterdir()) if (p / STATE).exists()]

    def version_dir(self, pack_id: str, version: str) -> Path:
        return self.packs / pack_id / "versions" / version

    def active_dir(self, pack_id: str) -> Path | None:
        s = self.state(pack_id)
        return self.version_dir(pack_id, s.active) if s.active else None

    def active_archives(self) -> list:
        """ZIM paths of every active pack, e.g. to hand to kiwix-serve / a provider."""
        out = []
        for s in self.list_states():
            if s.active:
                d = self.version_dir(s.id, s.active)
                m = json.loads((d / MANIFEST).read_text())
                out += [d / a["path"] for a in m["archives"]]
        return out

    def _set_state(self, pack_id: str, active: str | None, previous: str | None) -> None:
        d = self.packs / pack_id
        d.mkdir(parents=True, exist_ok=True)
        _write_atomic(d / STATE, json.dumps({"active": active, "previous": previous}, indent=2).encode() + b"\n")

    # ---- locking ---------------------------------------------------------------------------
    def _lock(self):
        self.root.mkdir(parents=True, exist_ok=True)
        lock = self.root / ".lock"
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise StoreLocked(f"pack store is busy ({lock} exists); if no install is running, delete that file") from None
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return lock

    # ---- manifest --------------------------------------------------------------------------
    def fetch_manifest(self, url: str) -> dict:
        _check_scheme(url)
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as r:
                raw = r.read(MAX_MANIFEST_BYTES + 1)
        except (urllib.error.URLError, OSError) as e:
            raise PackError(f"cannot fetch manifest {url}: {e}") from None
        if len(raw) > MAX_MANIFEST_BYTES:
            raise InvalidManifest(f"manifest {url} is larger than {MAX_MANIFEST_BYTES} bytes")
        try:
            manifest = json.loads(raw)
        except ValueError as e:
            raise InvalidManifest(f"manifest {url} is not valid JSON: {e}") from None
        self.check_manifest(manifest)
        return manifest

    def check_manifest(self, manifest) -> None:
        errs = self._errors_for(manifest)
        if errs:
            raise InvalidManifest("invalid manifest: " + "; ".join(errs))

    # ---- install ---------------------------------------------------------------------------
    def preflight(self, manifest: dict, margin: int | None = None) -> int:
        """Raise InsufficientSpace unless free space >= bytes still to download + staging margin."""
        margin = default_margin(manifest["total_bytes"]) if margin is None else margin
        self.staging.mkdir(parents=True, exist_ok=True)
        staged = 0
        for f in manifest["archives"] + manifest["assets"]:
            part = self.staging / f"{f['sha256']}.part"
            if part.exists():
                staged += min(part.stat().st_size, f["bytes"])
        remaining = manifest["total_bytes"] - staged
        needed = remaining + margin
        free = self.free_space(self.root)
        label = f"{manifest['id']} {manifest['version']}"
        if free < needed:
            raise InsufficientSpace(label, needed, remaining, margin, free, self.root)
        self.log(f"preflight ok for {label}: need {needed:,} bytes ({remaining:,} to download + {margin:,} margin), {free:,} free")
        return needed

    def install(self, manifest_url: str, margin: int | None = None) -> PackState:
        lock = self._lock()
        try:
            manifest = self.fetch_manifest(manifest_url)
            return self._install(manifest, manifest_url, margin)
        finally:
            lock.unlink(missing_ok=True)

    def _install(self, manifest: dict, base_url: str, margin: int | None) -> PackState:
        pid, ver = manifest["id"], manifest["version"]
        cur = self.state(pid)
        if cur.active == ver:
            self.log(f"{pid} {ver} is already active")
            return cur
        self.preflight(manifest, margin)
        files = manifest["archives"] + manifest["assets"]
        for f in files:
            self._fetch_file(urllib.parse.urljoin(base_url, f["path"]), f)
        for a in manifest["archives"]:
            check_zim(self.staging / f"{a['sha256']}.part")

        # Assemble the version directory beside its final name, then rename it into place.
        versions = self.packs / pid / "versions"
        versions.mkdir(parents=True, exist_ok=True)
        build = versions / f".{ver}.incoming"
        if build.exists():
            shutil.rmtree(build)
        build.mkdir()
        uses = {}
        for f in files:
            uses[f["sha256"]] = uses.get(f["sha256"], 0) + 1
        for f in files:  # identical content at several paths: copy all but the last use
            dest = _inside(build, f["path"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            src = self.staging / f"{f['sha256']}.part"
            uses[f["sha256"]] -= 1
            if uses[f["sha256"]]:
                shutil.copyfile(src, dest)
            else:
                os.replace(src, dest)
        _write_atomic(build / MANIFEST, json.dumps(manifest, indent=2).encode() + b"\n")
        final = versions / ver
        if final.exists():  # a stale, inactive copy of this version (cur.active != ver here)
            shutil.rmtree(final)
        os.replace(build, final)
        _fsync_dir(versions)

        # The single atomic switch.
        self._set_state(pid, ver, cur.active)
        self.log(f"activated {pid} {ver}" + (f" (previous {cur.active} kept for rollback)" if cur.active else ""))
        self._prune(pid)
        return self.state(pid)

    def _fetch_file(self, url: str, f: dict) -> None:
        part = self.staging / f"{f['sha256']}.part"
        attempt = 0
        while True:
            try:
                self._download(url, part, f["bytes"])
                break
            except DownloadInterrupted as e:
                if attempt >= self.retries:
                    raise
                attempt += 1
                self.log(f"{e}; resuming (retry {attempt} of {self.retries})")
                time.sleep(self.retry_delay * attempt)
        got = sha256_file(part)
        if got != f["sha256"]:
            part.unlink(missing_ok=True)
            raise IntegrityError(f"{f['path']}: bad checksum (expected sha256 {f['sha256']}, got {got}); file discarded")

    def _download(self, url: str, part: Path, expected: int) -> None:
        _check_scheme(url)
        have = part.stat().st_size if part.exists() else 0
        if have > expected:
            part.unlink()
            have = 0
        if have == expected:
            return  # complete; the checksum decides whether it is good
        req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:  # our offset is not satisfiable: start over
                part.unlink()
                raise DownloadInterrupted(f"{url}: server rejected resume offset {have}") from None
            raise PackError(f"{url}: HTTP {e.code}") from None
        except (urllib.error.URLError, OSError) as e:
            raise DownloadInterrupted(f"{url}: {e}") from None
        with resp:
            if have and resp.status == 206:
                start, total = _content_range(resp.headers.get("Content-Range"))
                if start != have:
                    raise PackError(f"{url}: server resumed at byte {start}, asked for {have}")
                mode = "ab"
            else:  # 200: server ignored the Range header, so restart from zero
                start, mode = 0, "wb"
                total = resp.headers.get("Content-Length")
                total = int(total) if total and total.isdigit() else None
                if have:
                    self.log(f"{url}: server does not support resume; restarting")
            if total is not None and total != expected:
                part.unlink(missing_ok=True)
                raise IntegrityError(f"{url}: server reports {total} bytes, manifest says {expected}")
            written = start
            try:
                with open(part, mode) as out:
                    while chunk := resp.read(min(CHUNK, expected - written + 1)):
                        written += len(chunk)
                        if written > expected:
                            raise IntegrityError(f"{url}: more data than the manifest's {expected} bytes")
                        out.write(chunk)
            except IntegrityError:
                part.unlink(missing_ok=True)
                raise
            except OSError as e:
                if e.errno == errno.ENOSPC:
                    raise PackError(f"{url}: disk full after {part.stat().st_size} of {expected} bytes; "
                                    "free some space and install again to resume") from None
                raise DownloadInterrupted(f"{url}: interrupted at {part.stat().st_size} of {expected} bytes ({e.__class__.__name__})") from None
            except http.client.HTTPException as e:
                raise DownloadInterrupted(f"{url}: interrupted at {part.stat().st_size} of {expected} bytes ({e.__class__.__name__})") from None
        if written < expected:
            raise DownloadInterrupted(f"{url}: interrupted at {written} of {expected} bytes")

    def _prune(self, pack_id: str) -> None:
        s = self.state(pack_id)
        keep = {s.active, s.previous}
        versions = self.packs / pack_id / "versions"
        for d in versions.iterdir():
            if d.name not in keep and not d.name.startswith("."):
                shutil.rmtree(d)

    # ---- verify / rollback -----------------------------------------------------------------
    def verify(self, pack_id: str, version: str | None = None) -> list:
        """Re-hash an installed version (default: active). Returns problems, empty if intact."""
        version = version or self.state(pack_id).active
        if not version:
            return [f"{pack_id}: no active version"]
        d = self.version_dir(pack_id, version)
        try:
            manifest = json.loads((d / MANIFEST).read_text())
        except (OSError, ValueError) as e:
            return [f"{pack_id} {version}: cannot read manifest: {e}"]
        problems = []
        for f in manifest["archives"] + manifest["assets"]:
            p = d / f["path"]
            if not p.is_file():
                problems.append(f"{f['path']}: missing")
            elif p.stat().st_size != f["bytes"]:
                problems.append(f"{f['path']}: size {p.stat().st_size}, expected {f['bytes']}")
            elif sha256_file(p) != f["sha256"]:
                problems.append(f"{f['path']}: bad checksum")
        for a in manifest["archives"]:
            p = d / a["path"]
            if p.is_file() and not problems:
                try:
                    check_zim(p)
                except IntegrityError as e:
                    problems.append(str(e))
        return problems

    def rollback(self, pack_id: str) -> PackState:
        lock = self._lock()
        try:
            s = self.state(pack_id)
            if not s.previous or not self.version_dir(pack_id, s.previous).is_dir():
                raise PackError(f"{pack_id}: no previous version to roll back to")
            problems = self.verify(pack_id, s.previous)
            if problems:
                raise IntegrityError(f"{pack_id} {s.previous} failed verification, not activated: " + "; ".join(problems))
            self._set_state(pack_id, s.previous, s.active)
            self.log(f"rolled back {pack_id} to {s.previous} ({s.active} kept)")
            return self.state(pack_id)
        finally:
            lock.unlink(missing_ok=True)


def _check_scheme(url: str) -> None:
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        raise PackError(f"unsupported URL scheme in {url!r}; use http or https")


def _content_range(value):
    # "bytes START-END/TOTAL"
    try:
        unit, rng = value.split(" ", 1)
        span, total = rng.split("/", 1)
        start = int(span.split("-", 1)[0])
        return start, (None if total == "*" else int(total))
    except (AttributeError, ValueError):
        raise PackError(f"bad Content-Range header {value!r}") from None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Install, verify and roll back content packs.")
    ap.add_argument("--root", required=True, help="pack store directory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install", help="download, verify and activate a pack")
    i.add_argument("manifest_url")
    i.add_argument("--margin", type=int, help="staging margin in bytes (default: max(100 MB, 5%% of pack))")
    i.add_argument("--retries", type=int, default=3, help="automatic resume attempts per file")
    sub.add_parser("status", help="list packs and their active/previous versions")
    v = sub.add_parser("verify", help="re-hash the active version of a pack")
    v.add_argument("pack_id")
    r = sub.add_parser("rollback", help="reactivate the previous version of a pack")
    r.add_argument("pack_id")
    a = ap.parse_args(argv)
    store = PackStore(a.root, retries=getattr(a, "retries", 3), log=lambda m: print(m, flush=True))
    try:
        if a.cmd == "install":
            s = store.install(a.manifest_url, margin=a.margin)
            print(f"{s.id}: active {s.active}, previous {s.previous or '-'}")
        elif a.cmd == "status":
            states = store.list_states()
            for s in states:
                print(f"{s.id}: active {s.active or '-'}, previous {s.previous or '-'}")
            if not states:
                print("no packs installed")
        elif a.cmd == "verify":
            problems = store.verify(a.pack_id)
            for p in problems:
                print(f"PROBLEM {p}")
            print(f"{a.pack_id}: {'ok' if not problems else f'{len(problems)} problem(s)'}")
            return 1 if problems else 0
        elif a.cmd == "rollback":
            s = store.rollback(a.pack_id)
            print(f"{s.id}: active {s.active}, previous {s.previous or '-'}")
    except PackError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
