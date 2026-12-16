"""E06 pack installer: preflight, resumable download, integrity checks, atomic activation, rollback.

Everything runs against a local loopback HTTP server and small in-memory fixtures; nothing leaves the machine.
Run: python -m unittest tests/test_packs.py   (needs: pip install jsonschema; libzim only for the real-ZIM test)
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from app import packs  # noqa: E402
from app.packs import (DownloadInterrupted, InsufficientSpace, IntegrityError, InvalidManifest,  # noqa: E402
                       PackError, PackStore, StoreLocked, check_zim)

MARGIN = 1000


def fake_zim(payload: bytes) -> bytes:
    """Smallest file our ZIM check accepts: header (magic, v6) + payload + libzim-style MD5 trailer."""
    header = bytearray(80)
    struct.pack_into("<IHH", header, 0, packs.ZIM_MAGIC, 6, 1)
    struct.pack_into("<Q", header, 72, 80 + len(payload))
    body = bytes(header) + payload
    return body + hashlib.md5(body).digest()


def manifest_for(pack_id, version, archives, assets=None, **overrides):
    def entry(path, data):
        return {"path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "license_ref": "cc0"}
    m = {
        "schema_version": 1, "id": pack_id, "version": version, "title": f"Test pack {pack_id}",
        "archives": [entry(p, d) for p, d in archives.items()],
        "assets": [entry(p, d) for p, d in (assets or {}).items()],
        "dependencies": [], "licenses": [{"id": "cc0", "spdx": "CC0-1.0", "attribution_ref": "synthetic-fixture"}],
    }
    m["total_bytes"] = sum(f["bytes"] for f in m["archives"] + m["assets"])
    m.update(overrides)
    return m


class FakeServer:
    """Loopback HTTP server with Range support and injectable faults."""

    def __init__(self):
        self.files, self.cut_after, self.ignore_range, self.log = {}, {}, False, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                path = self.path.lstrip("/")
                rng = self.headers.get("Range")
                outer.log.append((path, rng))
                data = outer.files.get(path)
                if data is None:
                    self.send_error(404)
                    return
                start = 0
                if rng and not outer.ignore_range:
                    start = int(rng.split("=")[1].split("-")[0])
                    if start >= len(data):
                        self.send_error(416)
                        return
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                else:
                    self.send_response(200)
                body = data[start:]
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                cut = outer.cut_after.pop(path, None)  # one-shot fault: drop the connection early
                self.wfile.write(body[:cut] if cut is not None else body)
                outer.log[-1] = (path, rng, len(body[:cut]) if cut is not None else len(body))
                if cut is not None:
                    self.close_connection = True

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}/"

    def publish(self, name, manifest, files):
        """Serve a manifest at NAME/manifest.json and its files relative to it."""
        self.files[f"{name}/manifest.json"] = json.dumps(manifest).encode()
        for path, data in files.items():
            self.files[f"{name}/{path}"] = data
        return f"{self.base}{name}/manifest.json"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


V1 = {"zim/orbit.zim": fake_zim(b"version one " * 40)}
V1_ASSETS = {"media/diagram.png": b"\x89PNG fake image v1"}
V2 = {"zim/orbit.zim": fake_zim(b"version two, a little longer " * 40)}
V3 = {"zim/orbit.zim": fake_zim(b"version three " * 60)}


class Base(unittest.TestCase):
    def setUp(self):
        self.srv = FakeServer()
        self.tmp = Path(tempfile.mkdtemp())
        self.store = PackStore(self.tmp / "store", retries=0, retry_delay=0)
        self.url1 = self.srv.publish("v1", manifest_for("orbit", "1.0.0", V1, V1_ASSETS), {**V1, **V1_ASSETS})
        self.url2 = self.srv.publish("v2", manifest_for("orbit", "2.0.0", V2), V2)

    def tearDown(self):
        self.srv.close()
        shutil.rmtree(self.tmp)

    def install_v1(self):
        s = self.store.install(self.url1, margin=MARGIN)
        self.assertEqual((s.active, s.previous), ("1.0.0", None))

    def assert_v1_still_active(self):
        s = self.store.state("orbit")
        self.assertEqual(s.active, "1.0.0")
        self.assertEqual(self.store.verify("orbit"), [])
        self.assertFalse(self.store.version_dir("orbit", "2.0.0").exists())


class Activation(Base):
    def test_install_places_verified_files_and_activates(self):
        self.install_v1()
        d = self.store.active_dir("orbit")
        self.assertEqual((d / "zim/orbit.zim").read_bytes(), V1["zim/orbit.zim"])
        self.assertEqual((d / "media/diagram.png").read_bytes(), V1_ASSETS["media/diagram.png"])
        self.assertEqual(self.store.active_archives(), [d / "zim/orbit.zim"])
        self.assertEqual(list((self.tmp / "store/staging").iterdir()), [])

    def test_upgrade_keeps_previous_and_rollback_restores_it(self):
        self.install_v1()
        s = self.store.install(self.url2, margin=MARGIN)
        self.assertEqual((s.active, s.previous), ("2.0.0", "1.0.0"))
        s = self.store.rollback("orbit")
        self.assertEqual((s.active, s.previous), ("1.0.0", "2.0.0"))
        self.assertEqual((self.store.active_dir("orbit") / "zim/orbit.zim").read_bytes(), V1["zim/orbit.zim"])
        s = self.store.rollback("orbit")  # and forward again
        self.assertEqual((s.active, s.previous), ("2.0.0", "1.0.0"))

    def test_only_active_and_previous_are_kept(self):
        self.install_v1()
        self.store.install(self.url2, margin=MARGIN)
        url3 = self.srv.publish("v3", manifest_for("orbit", "3.0.0", V3), V3)
        s = self.store.install(url3, margin=MARGIN)
        self.assertEqual((s.active, s.previous), ("3.0.0", "2.0.0"))
        self.assertFalse(self.store.version_dir("orbit", "1.0.0").exists())

    def test_reinstalling_the_active_version_is_a_no_op(self):
        self.install_v1()
        n = len(self.srv.log)
        self.store.install(self.url1, margin=MARGIN)
        self.assertEqual([p for p, *_ in self.srv.log[n:]], ["v1/manifest.json"])

    def test_switch_is_atomic_when_activation_fails(self):
        self.install_v1()
        real_replace = os.replace

        def fail_on_state(src, dst):
            if Path(dst).name == "state.json":
                raise OSError("simulated crash during activation")
            return real_replace(src, dst)
        with mock.patch.object(packs.os, "replace", side_effect=fail_on_state):
            with self.assertRaises(OSError):
                self.store.install(self.url2, margin=MARGIN)
        s = self.store.state("orbit")  # state.json is intact and still names 1.0.0
        self.assertEqual((s.active, s.previous), ("1.0.0", None))
        self.assertEqual((self.store.active_dir("orbit") / "zim/orbit.zim").read_bytes(), V1["zim/orbit.zim"])

    def test_rollback_needs_a_previous_version(self):
        self.install_v1()
        with self.assertRaisesRegex(PackError, "no previous version"):
            self.store.rollback("orbit")

    def test_rollback_refuses_a_corrupted_previous_version(self):
        self.install_v1()
        self.store.install(self.url2, margin=MARGIN)
        f = self.store.version_dir("orbit", "1.0.0") / "zim/orbit.zim"
        data = bytearray(f.read_bytes())
        data[100] ^= 0xFF
        f.write_bytes(bytes(data))
        with self.assertRaisesRegex(IntegrityError, "failed verification"):
            self.store.rollback("orbit")
        self.assertEqual(self.store.state("orbit").active, "2.0.0")

    def test_store_lock(self):
        (self.tmp / "store").mkdir(parents=True)
        (self.tmp / "store/.lock").write_text("123")
        with self.assertRaises(StoreLocked):
            self.store.install(self.url1, margin=MARGIN)


class Resume(Base):
    def test_interrupted_download_resumes_from_partial_file(self):
        self.install_v1()
        size = len(V2["zim/orbit.zim"])
        self.srv.cut_after["v2/zim/orbit.zim"] = 300
        with self.assertRaises(DownloadInterrupted):
            self.store.install(self.url2, margin=MARGIN)
        part = self.tmp / "store/staging" / (hashlib.sha256(V2["zim/orbit.zim"]).hexdigest() + ".part")
        self.assertEqual(part.stat().st_size, 300)
        self.assert_v1_still_active()
        s = self.store.install(self.url2, margin=MARGIN)
        self.assertEqual(s.active, "2.0.0")
        path, rng, sent = self.srv.log[-1]
        self.assertEqual((path, rng, sent), ("v2/zim/orbit.zim", "bytes=300-", size - 300))
        self.assertEqual(self.store.verify("orbit"), [])

    def test_interruption_is_retried_automatically(self):
        store = PackStore(self.tmp / "store", retries=2, retry_delay=0)
        self.srv.cut_after["v1/zim/orbit.zim"] = 50
        s = store.install(self.url1, margin=MARGIN)
        self.assertEqual(s.active, "1.0.0")
        ranges = [rng for path, rng, *_ in self.srv.log if path == "v1/zim/orbit.zim"]
        self.assertEqual(ranges, [None, "bytes=50-"])

    def test_server_without_range_support_restarts_cleanly(self):
        self.srv.ignore_range = True
        self.srv.cut_after["v1/zim/orbit.zim"] = 50
        with self.assertRaises(DownloadInterrupted):
            self.store.install(self.url1, margin=MARGIN)
        s = self.store.install(self.url1, margin=MARGIN)
        self.assertEqual(s.active, "1.0.0")
        self.assertEqual(self.store.verify("orbit"), [])

    def test_preflight_counts_bytes_already_staged(self):
        self.srv.cut_after["v1/zim/orbit.zim"] = 200
        with self.assertRaises(DownloadInterrupted):
            self.store.install(self.url1, margin=MARGIN)
        m = manifest_for("orbit", "1.0.0", V1, V1_ASSETS)
        self.assertEqual(self.store.preflight(m, margin=MARGIN), m["total_bytes"] - 200 + MARGIN)


class Integrity(Base):
    def test_bad_checksum_is_rejected_and_previous_stays_active(self):
        self.install_v1()
        good = V2["zim/orbit.zim"]
        tampered = good[:-1] + bytes([good[-1] ^ 1])  # same size, different bytes
        url = self.srv.publish("bad", manifest_for("orbit", "2.0.0", V2), {"zim/orbit.zim": tampered})
        with self.assertRaisesRegex(IntegrityError, "bad checksum"):
            self.store.install(url, margin=MARGIN)
        self.assert_v1_still_active()
        self.assertEqual(list((self.tmp / "store/staging").iterdir()), [], "bad file must be discarded")

    def test_corrupt_archive_is_rejected_even_when_manifest_hash_matches(self):
        self.install_v1()
        corrupt = bytearray(V2["zim/orbit.zim"])
        corrupt[200] ^= 0xFF  # publisher shipped a damaged ZIM; manifest hash describes the damaged bytes
        corrupt = bytes(corrupt)
        url = self.srv.publish("corrupt", manifest_for("orbit", "2.0.0", {"zim/orbit.zim": corrupt}),
                               {"zim/orbit.zim": corrupt})
        with self.assertRaisesRegex(IntegrityError, "corrupt archive"):
            self.store.install(url, margin=MARGIN)
        self.assert_v1_still_active()

    def test_not_a_zim_is_rejected(self):
        junk = {"zim/orbit.zim": b"<html>not an archive</html>" * 10}
        url = self.srv.publish("junk", manifest_for("orbit", "1.0.0", junk), junk)
        with self.assertRaisesRegex(IntegrityError, "corrupt archive"):
            self.store.install(url, margin=MARGIN)
        self.assertIsNone(self.store.state("orbit").active)

    def test_server_size_mismatch_is_rejected(self):
        self.install_v1()
        url = self.srv.publish("short", manifest_for("orbit", "2.0.0", V2), {"zim/orbit.zim": V2["zim/orbit.zim"][:-10]})
        with self.assertRaisesRegex(IntegrityError, "manifest says"):
            self.store.install(url, margin=MARGIN)
        self.assert_v1_still_active()

    def test_verify_detects_on_disk_corruption(self):
        self.install_v1()
        f = self.store.active_dir("orbit") / "media/diagram.png"
        f.write_bytes(b"x" * len(V1_ASSETS["media/diagram.png"]))
        self.assertEqual(self.store.verify("orbit"), ["media/diagram.png: bad checksum"])

    def test_invalid_manifest_is_rejected_before_download(self):
        m = manifest_for("orbit", "1.0.0", V1)
        m["total_bytes"] += 1
        url = self.srv.publish("invalid", m, V1)
        with self.assertRaisesRegex(InvalidManifest, "total_bytes"):
            self.store.install(url, margin=MARGIN)
        self.assertEqual([p for p, *_ in self.srv.log], ["invalid/manifest.json"])

    def test_only_http_urls(self):
        with self.assertRaisesRegex(PackError, "unsupported URL scheme"):
            self.store.install("file:///etc/passwd", margin=MARGIN)

    def test_real_libzim_fixture_passes_zim_check(self):
        try:
            sys.path.insert(0, str(ROOT / "scripts" / "spike"))
            from build_fixture import build
        except ImportError:
            self.skipTest("python-libzim not installed")
        out = self.tmp / "fixture.zim"
        build(out)
        check_zim(out)
        data = bytearray(out.read_bytes())
        data[len(data) // 2] ^= 0xFF
        out.write_bytes(bytes(data))
        with self.assertRaisesRegex(IntegrityError, "internal ZIM checksum"):
            check_zim(out)


class LowDisk(Base):
    def test_refuses_with_numbers_when_space_is_short(self):
        self.install_v1()
        total = manifest_for("orbit", "2.0.0", V2)["total_bytes"]
        store = PackStore(self.tmp / "store", retries=0, free_space=lambda p: total + MARGIN - 1)
        n = len(self.srv.log)
        with self.assertRaises(InsufficientSpace) as cm:
            store.install(self.url2, margin=MARGIN)
        msg = str(cm.exception)
        for number in (total + MARGIN, total, MARGIN, total + MARGIN - 1):
            self.assertIn(f"{number:,}", msg)
        self.assertEqual([p for p, *_ in self.srv.log[n:]], ["v2/manifest.json"], "nothing downloaded")
        self.assert_v1_still_active()

    def test_exactly_enough_space_is_accepted(self):
        total = manifest_for("orbit", "1.0.0", V1, V1_ASSETS)["total_bytes"]
        store = PackStore(self.tmp / "store", retries=0, free_space=lambda p: total + MARGIN)
        self.assertEqual(store.install(self.url1, margin=MARGIN).active, "1.0.0")

    def test_default_margin(self):
        self.assertEqual(packs.default_margin(1000), packs.DEFAULT_MARGIN_MIN)
        self.assertEqual(packs.default_margin(135 * 10**9), int(135 * 10**9 * 0.05))


class Cli(Base):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "app.packs", "--root", str(self.tmp / "store"), *args],
                              capture_output=True, text=True, cwd=ROOT)

    def test_install_status_verify_rollback(self):
        self.assertEqual(self.run_cli("install", self.url1, "--margin", "0").returncode, 0)
        r = self.run_cli("install", self.url2, "--margin", "0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("orbit: active 2.0.0, previous 1.0.0", r.stdout)
        self.assertIn("orbit: active 2.0.0, previous 1.0.0", self.run_cli("status").stdout)
        self.assertEqual(self.run_cli("verify", "orbit").returncode, 0)
        r = self.run_cli("rollback", "orbit")
        self.assertIn("orbit: active 1.0.0, previous 2.0.0", r.stdout)

    def test_errors_exit_1_without_traceback(self):
        url = self.srv.publish("bad", manifest_for("orbit", "1.0.0", V1), {"zim/orbit.zim": b"x" * len(V1["zim/orbit.zim"])})
        r = self.run_cli("install", url, "--margin", "0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("error:", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
