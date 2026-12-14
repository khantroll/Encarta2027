# E02: kiwix-serve spike on a synthetic fixture

Implements Workstream A steps 1-3 of `docs/PHASE_0_SPIKE.md`. Closes #2.

## What exists
- `scripts/spike/build_fixture.py`: builds `build/synthetic-fixture.zim` with python-libzim 3.8.0 (official writer), full-text and title index on. Contents: two linked articles, redirect, PNG, CSS, non-ASCII path (`Zürich_Überflug`), malicious page (inline script, remote URL, `javascript:` link). All text original. `build/` and `*.zim` are git-ignored.
- `scripts/spike/run_spike.py`: launches `kiwix-serve -i 127.0.0.1 -p 18080`, exercises the endpoints, proves loopback-only, writes the table below. Stdlib only.
- `docs/spikes/kiwix-tools.pin.json`: pinned kiwix-tools, source URL, SHA256.
- CI job `kiwix-spike`: installs pins and checks library versions against the pin (network on), then runs the spike as an unprivileged user inside a fresh network namespace with no route out (`unshare -n` + `setpriv`). The report is uploaded even on failure.

## Version check against `--help`
`kiwix-serve --version` (upstream static build): kiwix-tools 3.5.0, libkiwix 12.1.0, libzim 8.2.1, libmicrohttpd 0.9.76. The Ubuntu 24.04 package (libkiwix 12.1.1) gave identical responses in the first run. `--help` documents `-i/--address` (listen on one IP; default is all) and `-p/--port` (default 80). The spike always passes both. Python-libzim 3.8.0 writes archives that libzim 8.2.1 reads without problems.

## Loopback proof
1. Listening sockets of the kiwix-serve pid, read from `/proc/net/tcp{,6}`: only `127.0.0.1:18080`.
2. A connect to a non-loopback local address (`10.99.0.1:18080`, added on `lo` in the CI namespace) is refused.
3. Negative control: the same detector run against a server started without `-i` reports `0.0.0.0`, so the check can fail.

## Recorded results (upstream kiwix-tools 3.5.0-2 linux-x86_64, run in a network namespace with no outbound route)
| Request | Status | Content-Type | Bytes | ms | Location |
|---|---|---|---|---|---|
| catalog: `/catalog/v2/entries` | 200 | application/atom+xml;profile=opds-catalog;kind=acquisition;charset=utf-8 | 1705 | 1.8 |  |
| meta Title: `/raw/synthetic-fixture/meta/Title` | 200 | text/plain;charset=UTF-8 | 23 | 0.9 |  |
| meta Language: `/raw/synthetic-fixture/meta/Language` | 200 | text/plain;charset=UTF-8 | 3 | 0.5 |  |
| meta Creator: `/raw/synthetic-fixture/meta/Creator` | 200 | text/plain;charset=UTF-8 | 11 | 0.4 |  |
| meta missing: `/raw/synthetic-fixture/meta/NoSuchKey` | 404 | text/html; charset=utf-8 | 407 | 0.9 |  |
| content article: `/raw/synthetic-fixture/content/index` | 200 | text/html | 372 | 2.4 |  |
| content article 2: `/raw/synthetic-fixture/content/satellite` | 200 | text/html | 313 | 0.5 |  |
| content redirect (sputnik -> satellite): `/raw/synthetic-fixture/content/sputnik` | 302 | None | 0 | 0.4 | /content/synthetic-fixture/satellite |
| content non-ASCII: `/raw/synthetic-fixture/content/Z%C3%BCrich_%C3%9Cberflug` | 200 | text/html | 250 | 0.4 |  |
| content image: `/raw/synthetic-fixture/content/diagram.png` | 200 | image/png | 74 | 0.7 |  |
| content css: `/raw/synthetic-fixture/content/style.css` | 200 | text/css | 42 | 0.7 |  |
| content malicious (raw bytes): `/raw/synthetic-fixture/content/malicious` | 200 | text/html | 397 | 0.3 |  |
| content missing: `/raw/synthetic-fixture/content/nope` | 404 | text/html; charset=utf-8 | 403 | 0.7 |  |
| search orbit: `/search?books.name=synthetic-fixture&pattern=orbit` | 200 | text/html; charset=utf-8 | 3540 | 2.0 |  |
| search no match: `/search?books.name=synthetic-fixture&pattern=zzzqqq` | 200 | text/html; charset=utf-8 | 1884 | 0.8 |  |

Elapsed times are single cold requests on a small fixture; they are not benchmarks (benchmarks are a later step).

## Findings
- `/raw/BOOK/content/PATH` does not resolve redirects: it returns `302` to `/content/BOOK/PATH`, a private interface per ADR 0001. A provider must resolve redirects itself (libzim) or follow once.
- Search results are HTML with `/content/BOOK/PATH` links. Hits for `orbit` matched exactly the four expected pages. Per ADR 0001 this is not a stable contract.
- Archive HTML is served verbatim: the malicious page arrives with its `<script>` and `https://evil.example` references intact. Sanitising and origin isolation are the app's job.
- Missing entry or metadata key: `404 text/html`.
- Book name for `/raw` and `/search` is the ZIM `Name` metadata (`synthetic-fixture`), not the file name.

## Platform notes
Pins: `docs/spikes/kiwix-tools.pin.json`. Upstream publishes only MD5 files; SHA256 below was computed locally and each file's MD5 matches upstream's.

| Item | Linux x86_64 | Windows |
|---|---|---|
| python-libzim 3.8.0 | installed and used | `libzim-3.8.0-cp312-cp312-win_amd64.whl` exists on PyPI (16 MB, sha256 `60861787d709cb64d5b158ee120fd2af5bcd263a0b963da9434fa903cd51d496`); **not executed** |
| kiwix-tools 3.5.0-2 | `kiwix-tools_linux-x86_64-3.5.0-2.tar.gz`, sha256 `9d5be2a0...22fc1d1`, run in CI | `kiwix-tools_win-i686-3.5.0-2.zip` (32-bit; no x64 build is published), sha256 `cfeff9de...7037750`; **not executed** |

Remaining for the manual Windows gate: run `build_fixture.py` and `run_spike.py --kiwix-serve <path>\kiwix-serve.exe` on Windows. The `netstat` loopback branch has never run.

## Known limits
- Upstream publishes no SHA256, so integrity rests on our locally computed hash plus upstream's MD5.
- The `netstat` branch of the loopback proof is untested.
- Windows kiwix-tools is 32-bit only; the Windows hash is recorded but the binary has not run.
