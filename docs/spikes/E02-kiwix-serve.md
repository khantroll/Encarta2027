# E02: kiwix-serve spike on a synthetic fixture

Implements Workstream A steps 1-3 of `docs/PHASE_0_SPIKE.md`. Closes #2.

## What exists
- `scripts/spike/build_fixture.py`: builds `build/synthetic-fixture.zim` with python-libzim 3.8.0 (official writer), full-text and title index on. Contents: two linked articles, redirect, PNG, CSS, non-ASCII path (`Zürich_Überflug`), malicious page (inline script, remote URL, `javascript:` link). All text original. `build/` and `*.zim` are git-ignored.
- `scripts/spike/run_spike.py`: launches `kiwix-serve -i 127.0.0.1 -p 18080`, exercises the endpoints, proves loopback-only, writes the table below. Stdlib only.
- `docs/spikes/kiwix-tools.pin.json`: pinned kiwix-tools, source URL, SHA256.
- CI job `kiwix-spike`: installs pins and checks library versions against the pin (network on), then runs the spike as an unprivileged user inside a fresh network namespace with no route out (`unshare -n` + `setpriv`). The report is uploaded even on failure.

## Version check against `--help`
`kiwix-serve --version`: kiwix-tools 3.5.0, libkiwix 12.1.1, libzim 8.2.1. `--help` documents `-i/--address` (listen on one IP; default is all) and `-p/--port` (default 80). The spike always passes both. Python-libzim 3.8.0 writes archives that libzim 8.2.1 reads without problems.

## Loopback proof
1. Listening sockets of the kiwix-serve pid, read from `/proc/net/tcp{,6}`: only `127.0.0.1:18080`.
2. A connect to a non-loopback local address (`10.99.0.1:18080`, added on `lo` in the CI namespace) is refused.
3. Negative control: the same detector run against a server started without `-i` reports `0.0.0.0`, so the check can fail.

## Recorded results (kiwix-tools 3.5.0, run in a network namespace with no outbound route)
| Request | Status | Content-Type | Bytes | ms | Location |
|---|---|---|---|---|---|
| catalog: `/catalog/v2/entries` | 200 | application/atom+xml;profile=opds-catalog;kind=acquisition;charset=utf-8 | 1705 | 1.1 |  |
| meta Title: `/raw/synthetic-fixture/meta/Title` | 200 | text/plain;charset=UTF-8 | 23 | 0.8 |  |
| meta Language: `/raw/synthetic-fixture/meta/Language` | 200 | text/plain;charset=UTF-8 | 3 | 0.7 |  |
| meta Creator: `/raw/synthetic-fixture/meta/Creator` | 200 | text/plain;charset=UTF-8 | 11 | 0.3 |  |
| meta missing: `/raw/synthetic-fixture/meta/NoSuchKey` | 404 | text/html; charset=utf-8 | 407 | 0.8 |  |
| content article: `/raw/synthetic-fixture/content/index` | 200 | text/html | 372 | 0.6 |  |
| content article 2: `/raw/synthetic-fixture/content/satellite` | 200 | text/html | 313 | 0.4 |  |
| content redirect (sputnik -> satellite): `/raw/synthetic-fixture/content/sputnik` | 302 | None | 0 | 0.5 | /content/synthetic-fixture/satellite |
| content non-ASCII: `/raw/synthetic-fixture/content/Z%C3%BCrich_%C3%9Cberflug` | 200 | text/html | 250 | 0.5 |  |
| content image: `/raw/synthetic-fixture/content/diagram.png` | 200 | image/png | 74 | 0.8 |  |
| content css: `/raw/synthetic-fixture/content/style.css` | 200 | text/css | 42 | 0.5 |  |
| content malicious (raw bytes): `/raw/synthetic-fixture/content/malicious` | 200 | text/html | 397 | 0.4 |  |
| content missing: `/raw/synthetic-fixture/content/nope` | 404 | text/html; charset=utf-8 | 403 | 0.4 |  |
| search orbit: `/search?books.name=synthetic-fixture&pattern=orbit` | 200 | text/html; charset=utf-8 | 3540 | 1.7 |  |
| search no match: `/search?books.name=synthetic-fixture&pattern=zzzqqq` | 200 | text/html; charset=utf-8 | 1884 | 0.6 |  |

Elapsed times are single cold requests on a small fixture; they are not benchmarks (benchmarks are a later step).

## Findings
- `/raw/BOOK/content/PATH` does not resolve redirects: it returns `302` to `/content/BOOK/PATH`, a private interface per ADR 0001. A provider must resolve redirects itself (libzim) or follow once.
- Search results are HTML with `/content/BOOK/PATH` links. Hits for `orbit` matched exactly the four expected pages. Per ADR 0001 this is not a stable contract.
- Archive HTML is served verbatim: the malicious page arrives with its `<script>` and `https://evil.example` references intact. Sanitising and origin isolation are the app's job.
- Missing entry or metadata key: `404 text/html`.
- Book name for `/raw` and `/search` is the ZIM `Name` metadata (`synthetic-fixture`), not the file name.

## Platform notes
| Item | Linux x86_64 | Windows |
|---|---|---|
| python-libzim 3.8.0 | installed and used | `libzim-3.8.0-cp312-cp312-win_amd64.whl` exists on PyPI (16 MB, sha256 `60861787d709cb64d5b158ee120fd2af5bcd263a0b963da9434fa903cd51d496`); **not executed** |
| kiwix-tools 3.5.0 | Ubuntu 24.04 `.deb`, SHA256 pinned, CI-verified | **unverified**: `download.kiwix.org` is not reachable from the E02 sandbox, so no upstream zip URL or hash is recorded |

Remaining for the manual Windows gate: download the official Windows kiwix-tools 3.5.0 zip, record URL and SHA256, run `build_fixture.py` and `run_spike.py` (the script has a `netstat` path for the loopback proof that has never been run).

## Known limits
- The pin is the Ubuntu package, not the upstream release tarball, because upstream was unreachable. The Ubuntu pool URL may disappear when noble supersedes the build; the SHA256 check will then fail loudly.
- The `netstat` branch of the loopback proof is untested.
