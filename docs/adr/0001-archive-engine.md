# ADR 0001 — Reuse the openZIM ecosystem
Date: 2026-12-09. Status: proposed. Live spike done on Linux (E02, docs/spikes/E02-kiwix-serve.md); benchmark and backend choice pending (E10, Gate D).

## Findings
- libzim is the C++ reference reader/writer; Xapian support is required for its search APIs. Do not rebuild the compressor or index.
- kiwix-serve provides HTTP access to local archives. Public endpoints include /catalog/v2/entries (OPDS), /raw/{book}/content/{path}, /raw/{book}/meta/{key}, /search (HTML results). /content and /random are private interfaces, not stable contracts. Search supports books.id or books.name, pattern, pagination. Treat result HTML as untrusted.
- libkiwix provides catalog/server functionality; Kiwix Desktop and Kiwix JS are useful reference implementations, not a preferred fork: the product must support maps, exhibits, games and curated navigation beyond a reader.
- Official Python bindings expose Archive and Searcher, useful for editorial ETL and candidate production backend. Official Node bindings provide Archive, Searcher and SuggestionSearcher, but Windows requires separately installed libzim according to upstream README. Rust FFI is not yet justified.
- GPL obligations: kiwix-tools, Kiwix Desktop and Node bindings GPLv3 or later; libzim repository identifies GPL-2.0; verify exact version clauses and all transitive licenses at pinned revisions. Recommend GPL-3.0-or-later application subject to compatibility review; separate software and content licensing. Do not assume process separation automatically resolves licensing.
- English maxi includes images but excludes audio/video; official catalog is source of truth. Exact current archive size and checksum not verified: directory listing did not expose matching entries in retrieved view. Keep 135 GB planning cap provisional. Use a small synthetic fixture first, then topic archive, then full English maxi only on approved host.

## Decision
Phase 0 use kiwix-serve as loopback-only sidecar to prove archive browsing. Define provider interface independent of backend: list archives, metadata, get entry (bytes, MIME, canonical path), search (structured hit list), title suggestions, capabilities. For production prefer direct libzim via Python or Node if cross-platform benchmarks and packaging succeed; compare Rust only if evidence supports it. Do not scrape search HTML as a permanent contract. UI remains TypeScript candidate. No fork of Kiwix needed.

## Security
Never render raw archive HTML in privileged app origin. Dedicated content origin; sandbox without scripts, forms, popups or top navigation; deny remote network, validate encoded paths, enforce MIME and size policies; never expose arbitrary filesystem access or allow user-supplied upstream URLs. Test relative links/images/CSS, redirects and blocked active content. Review sidecar binding and authentication before LAN deployment.

## Sources
- https://github.com/openzim/libzim
- https://kiwix-tools.readthedocs.io/en/latest/kiwix-serve.html
- https://github.com/kiwix/kiwix-tools
- https://github.com/kiwix/libkiwix
- https://github.com/kiwix/kiwix-desktop
- https://github.com/kiwix/kiwix-js
- https://github.com/openzim/python-libzim
- https://github.com/openzim/node-libzim
- https://get.kiwix.org/en/faq/
- https://download.kiwix.org/zim/wikipedia/
