# Phase 0 implementation handoff
Status: Workstream A steps 1–3 done on Linux (E02, docs/spikes/E02-kiwix-serve.md); viewer and search done (E03, E04). E05–E07 and ADR 0002 are merged. Workstream B wireframes and UI shell (E08, docs/UI_SHELL.md) are in review; Gate B needs the owner's approval. Outstanding: Windows run, benchmarks (E10). Read ADR 0001 first.

## Workstream A: runnable spike
1. Install pinned kiwix-tools for Windows and Linux from official releases; record version and SHA256. Use an original synthetic ZIM fixture (two linked HTML articles, redirect, image, CSS, non-ASCII path, malicious script/remote URL test); generate with official libzim writer and indexed search enabled. Add a small licensed topic archive only after recording URL, bytes, hash and license.
2. Run kiwix-serve --help, then launch on 127.0.0.1 with an explicit port using the supported bind flag; never expose to LAN in the spike.
3. Exercise catalog, metadata, entry retrieval and search. Example requests (replace BOOK and PATH with fixture values): GET /catalog/v2/entries; GET /raw/BOOK/content/PATH; GET /search?books.name=BOOK&pattern=orbit. Record status, content type, elapsed time, bytes, redirects, and output. Check documented API against installed version.
4. Build a minimal local TypeScript shell with search, home, article, back/forward; use a provider interface and isolated article origin. For production compare direct Python and Node libzim access with identical fixtures; do not build Rust FFI until justified.
5. Test cold/warm article reads, title and full-text search, relative links, images, redirects, missing entries, unicode, absent index, malformed archive, script suppression and offline operation. Record CPU/RAM and p50/p95 over >=100 measured requests. CI uses only synthetic fixtures; no full archive downloads.
6. Verify official English maxi manifest from https://library.kiwix.org and https://download.kiwix.org/zim/wikipedia/; record exact byte size, snapshot date, source and checksum. Full archive benchmark requires approved local disk/network; no bulk archive in Git.

## Workstream B: discovery UI
Original visual identity: warm neutral reading canvas, restrained color-coded subject areas, atlas imagery, clear typography, no generic admin-dashboard cards everywhere. Desktop-first but responsive; persistent navigation Home, Subjects, Atlas, Timeline, Media, Exhibits, Adventure, Library; global search, breadcrumbs, back/forward and offline pack state. Home: editorial feature, subject directory, discover-by-map/time, exhibit spotlight. Article: content, contextual facts, source and snapshot attribution, media strip, related topics, map/timeline links; hide empty modules. Atlas and timeline crosslink stable entity IDs. Create low-fidelity wireframes before styling; keyboard-first navigation, accessible contrast, reduced motion; no proprietary Encarta assets or copied screens. Do not invent factual material for mockups.

## Gates
- A: same fixture works on Windows and Linux, outbound network blocked after install, no privileged script execution, documented performance and version report.
- B: home -> subject -> article -> related place/event flow demonstrated with mock data clearly marked, original responsive wireframes approved.
- C: license matrix with exact dependency versions and separate content licenses; verify distribution obligations before shipping.
- D: architecture ADR updated with benchmark results, chosen backend, verified archive size and package requirements.
Only then mark Phase 0 complete. Gates A–D are not met yet: no Windows run, no real archive download and no performance benchmark have happened.
