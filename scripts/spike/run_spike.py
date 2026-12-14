#!/usr/bin/env python3
"""E02 spike: run kiwix-serve on loopback against the synthetic fixture and record results.

Standard library only. Archive/search HTML is treated as untrusted data: it is measured and
pattern-checked, never executed or followed.

Usage: run_spike.py --zim build/synthetic-fixture.zim [--port 18080] [--out report.md] [--expect-offline]
"""
import argparse
import http.client
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

BOOK = "synthetic-fixture"
HOST = "127.0.0.1"
NON_ASCII = urllib.parse.quote("Zürich_Überflug")


def get(port, path):
    """One GET without following redirects. Returns a result dict."""
    t0 = time.perf_counter()
    conn = http.client.HTTPConnection(HOST, port, timeout=10)
    conn.request("GET", path)
    r = conn.getresponse()
    body = r.read()
    ms = (time.perf_counter() - t0) * 1000
    conn.close()
    return {"path": path, "status": r.status, "type": r.getheader("Content-Type"),
            "bytes": len(body), "ms": round(ms, 1), "location": r.getheader("Location"),
            "body": body}


def listening_sockets(pid):
    """(addr, port) of TCP listeners owned by pid: /proc on Linux, netstat on Windows."""
    res = []
    if Path("/proc/net/tcp").exists():
        inodes = set()
        for fd in Path(f"/proc/{pid}/fd").iterdir():
            m = re.fullmatch(r"socket:\[(\d+)\]", os.readlink(fd))
            if m:
                inodes.add(m.group(1))
        for table, v6 in (("/proc/net/tcp", False), ("/proc/net/tcp6", True)):
            if not Path(table).exists():
                continue
            for line in Path(table).read_text().splitlines()[1:]:
                f = line.split()
                if f[3] != "0A" or f[9] not in inodes:  # 0A = LISTEN
                    continue
                hexaddr, hexport = f[1].split(":")
                raw = bytes.fromhex(hexaddr)
                # kernel prints each 32-bit word little-endian
                raw = b"".join(raw[i:i + 4][::-1] for i in range(0, len(raw), 4))
                res.append((str(ipaddress.ip_address(raw)), int(hexport, 16)))
        return res
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 5 and p[3] == "LISTENING" and p[4] == str(pid):
            addr, _, port = p[1].rpartition(":")
            res.append((addr.strip("[]"), int(port)))
    return res


def local_non_loopback_ips():
    """Non-loopback IPv4 addresses of this host (best effort, stdlib only)."""
    ips = set()
    if shutil.which("ip"):
        out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True).stdout
        ips.update(m.group(1) for m in re.finditer(r"inet (\d+\.\d+\.\d+\.\d+)", out))
    try:
        ips.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def refused(ip, port):
    try:
        socket.create_connection((ip, port), timeout=3).close()
        return False
    except OSError:
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zim", required=True)
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--kiwix-serve", default="kiwix-serve")
    ap.add_argument("--out", default=None, help="write a markdown report here")
    ap.add_argument("--expect-offline", action="store_true",
                    help="assert that an outbound connection fails (CI runs this with no route out)")
    a = ap.parse_args()

    failures = []

    def check(ok, msg):
        print(("PASS " if ok else "FAIL ") + msg)
        if not ok:
            failures.append(msg)

    version = subprocess.run([a.kiwix_serve, "--version"], capture_output=True, text=True).stdout.strip()
    proc = subprocess.Popen([a.kiwix_serve, "-i", HOST, "-p", str(a.port), a.zim],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection((HOST, a.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            sys.exit("kiwix-serve did not start")

        rows = []
        def rec(label, path, expect_status=200, expect_type=None, expect_in=None, expect_loc=None):
            r = get(a.port, path)
            rows.append((label, r))
            ok = r["status"] == expect_status
            if expect_type:
                ok &= (r["type"] or "").startswith(expect_type)
            if expect_in:
                ok &= expect_in.encode() in r["body"]
            if expect_loc:
                ok &= r["location"] == expect_loc
            check(ok, f"{label}: {path} -> {r['status']} {r['type']} {r['bytes']}B {r['ms']}ms")
            return r

        cat = rec("catalog", "/catalog/v2/entries", expect_type="application/atom+xml",
                  expect_in=f"<name>{BOOK}</name>")
        for key, want in [("Title", "Synthetic Orbit Fixture"), ("Language", "eng"), ("Creator", "Encarta2027")]:
            rec(f"meta {key}", f"/raw/{BOOK}/meta/{key}", expect_in=want)
        rec("meta missing", f"/raw/{BOOK}/meta/NoSuchKey", expect_status=404)
        rec("content article", f"/raw/{BOOK}/content/index", expect_type="text/html", expect_in="Orbit Primer")
        rec("content article 2", f"/raw/{BOOK}/content/satellite", expect_type="text/html")
        rec("content redirect (sputnik -> satellite)", f"/raw/{BOOK}/content/sputnik", expect_status=302, expect_loc=f"/content/{BOOK}/satellite")
        rec("content non-ASCII", f"/raw/{BOOK}/content/{NON_ASCII}", expect_type="text/html", expect_in="Überflug")
        rec("content image", f"/raw/{BOOK}/content/diagram.png", expect_type="image/png")
        rec("content css", f"/raw/{BOOK}/content/style.css", expect_type="text/css")
        mal = rec("content malicious (raw bytes)", f"/raw/{BOOK}/content/malicious", expect_type="text/html",
                  expect_in="<script>")
        rec("content missing", f"/raw/{BOOK}/content/nope", expect_status=404)
        s = rec("search orbit", f"/search?books.name={BOOK}&pattern=orbit", expect_type="text/html")
        hits = set(re.findall(rb'href="/content/%s/([^"?#]+)"' % BOOK.encode(), s["body"]))
        want = {b"index", b"satellite", b"malicious", urllib.parse.quote("Zürich_Überflug").encode()}
        check(hits == want, f"search 'orbit' hits are exactly the 4 expected pages (got {sorted(hits)})")
        rec("search no match", f"/search?books.name={BOOK}&pattern=zzzqqq", expect_type="text/html")
        check(b"https://evil.example" in mal["body"],
              "malicious page served verbatim: the server does not sanitize, the app must (ADR 0001)")

        # Loopback-only proof
        socks = listening_sockets(proc.pid)
        print("listening sockets for kiwix-serve:", socks)
        check(bool(socks) and all(h == HOST and p == a.port for h, p in socks),
              f"kiwix-serve listens only on {HOST}:{a.port}")
        others = local_non_loopback_ips()
        for ip in others:
            check(refused(ip, a.port), f"connect to {ip}:{a.port} is refused")
        if not others:
            print("NOTE no non-loopback address on this host to probe")

        if a.expect_offline:
            check(refused("1.1.1.1", 443), "outbound connection to 1.1.1.1:443 fails (network blocked)")
    finally:
        proc.terminate()
        proc.wait(timeout=10)

    # Negative control: without -i the server must show up as non-loopback, or the proof proves nothing.
    ctl = subprocess.Popen([a.kiwix_serve, "-p", str(a.port + 1), a.zim],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        csocks = []
        for _ in range(50):
            csocks = listening_sockets(ctl.pid)
            if csocks:
                break
            time.sleep(0.1)
        check(any(h not in (HOST, "::1") for h, _ in csocks),
              f"detector flags a server started without -i (saw {csocks})")
    finally:
        ctl.terminate()
        ctl.wait(timeout=10)

    if a.out:
        lines = [f"# kiwix-serve spike results", "",
                 f"- `{(version.splitlines() or ['unknown'])[0]}`; launched `kiwix-serve -i {HOST} -p {a.port} <fixture.zim>`",
                 f"- listening sockets: `{socks}`", f"- non-loopback addresses probed (all refused): `{others}`", "",
                 "| Request | Status | Content-Type | Bytes | ms | Location |", "|---|---|---|---|---|---|"]
        for label, r in rows:
            lines.append(f"| {label}: `{r['path']}` | {r['status']} | {r['type']} | {r['bytes']} | {r['ms']} | {r['location'] or ''} |")
        Path(a.out).write_text("\n".join(lines) + "\n")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
