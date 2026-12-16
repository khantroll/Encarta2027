# Encarta2027 — Structured build plan
Status: Phase 0 in progress. E01–E06 are merged (scaffold and CI, kiwix-serve spike, offline viewer, search, pack manifest, pack installer); E07 (threat model and HTML isolation) is in review. The roadmap below is still the proposed plan.
Target: offline Deluxe edition, <=500 GB installed, 1 TB recommended SSD, no required AI.

## Product principles
Discovery first; original visual identity; preserve sourced content; accessible and keyboard navigable; offline by default after content installation; modular signed/versioned content packs; independent of SecondStarEd but linkable. Encarta2027 is a working name, not Microsoft affiliation; review trademark before public release. Do not redistribute proprietary Encarta assets.

## Architecture
Start with a local web UI (TypeScript/React candidate), local HTTP service (Rust candidate), libzim adapter behind a narrow content-provider API, SQLite/FTS5 for curated metadata, built-in ZIM search for full reference corpus. Evaluate actual bindings before locking languages. Tauri shell optional after web MVP. MapLibre + local PMTiles/vector tiles; Three.js for selected exhibits. No mandatory remote calls. Separate app, data, editorial pipeline. Serve untrusted article HTML in isolated origin/sandbox with strict CSP, sanitize active content, block remote requests and prevent path traversal. Bind loopback by default; authenticated opt-in LAN with read-only guest access and admin separation.
Data model: ArticleRef(source, archive version, entry path, optional QID); Entity(QID); Topic; Media(asset hash, provenance, license, attribution); Event(date precision, uncertainty, sources); Place(geometry, validity); Exhibit; Question(source references, review status); Pack(manifest, schema version, checksum, dependencies, size). Store stable IDs and source snapshots; no silent rewriting.
Images hosted on other sites: see [ADR 0002](adr/0002-remote-images.md) (adopted 2026-12-16: never fetched by default; local copy, labeled local substitute, or offline placeholder).

Visual direction: see [ADR 0003](adr/0003-visual-direction.md) (2026-12-16: Jeffrey likes the styled home and article mockups; a preference only, not a Gate B approval and not an approval to merge E08).

## Phased roadmap
### P0 — Discovery and reproducibility (1–2 weeks)
- Verify current archive sizes, licenses, actual hardware benchmarks; obtain a small Wikipedia ZIM and English full archive manifest.
- Audit Kiwix/libzim, existing readers, Wikidata subsets, map datasets and simulation licenses. Record ADRs and license matrix.
- Design original discovery-first UI; wireframes for home, article, atlas, timeline, media and game.
- Establish CI, formatting, tests, issue templates, threat model and contribution guidelines.
Exit: documented adapter spike renders a local article and searches a small archive without network; architecture decision and content budget approved.

### P1 — Reference engine (2–4 weeks)
- Archive registry, integrity verification, ZIM article resolution, built-in search, images, redirects, links, citations, history, bookmarks.
- Import manager, resumable downloads, disk preflight, atomic pack activation and rollback; user-supplied ZIM support.
- Responsive shell, full offline test, source attribution and accessible article view.
Exit: full English archive browsable and searchable, no required internet, no broken navigation in representative 100-article fixture; corruption and low-disk cases handled.

### P2 — Encyclopedia experience (3–5 weeks)
- Curated home, subject hierarchy, featured articles, topic hubs, related articles, visual media gallery, random discovery, cross-reference navigation.
- Build deterministic Wikidata mapping for priority topics; 100 reviewed flagship entries, then 1,000 curated entries.
- Dictionary lookup, source-aware search ranking, reading modes and accessibility.
Exit: 12 subject hubs and 100 reviewed rich pages; user can explore from topic to article to media without external network.

### P3 — Atlas and timeline (3–5 weeks)
- Natural Earth base map, offline tiles, place search, map-to-article crosslinks; terrain optional.
- Historical event pipeline with precision/uncertainty, era filters, source citations and date-range queries.
- First 500 reviewed locations/events; explicitly label disputed borders and historical approximations.
Exit: offline atlas/timeline with linked articles and reproducible dataset import; no external tile requests.

### P4 — Multimedia and reference library (3–5 weeks)
- License-aware Commons asset selection, transcoding, deduplication, captions, alt text, audio/video player, dictionary and public-domain documents.
- Pack selection by topic, storage cap and quality tier. Preserve asset attribution; reject unknown rights; review regional public-domain differences.
Exit: 1,000 licensed supplemental assets and initial literature pack, complete provenance and offline playback.

### P5 — Interactive exhibits and adventure (4–8 weeks)
- Exhibit SDK with local sandbox, versioned manifest and accessibility fallback.
- First five original or license-compatible exhibits: solar system, human anatomy, plate tectonics, four-stroke engine, simple circuits.
- Original educational adventure inspired by MindMaze, question bank with source-linked answers, difficulty tiers, progress saved locally.
Exit: five working exhibits, one playable adventure with 200 reviewed questions, keyboard controls and offline tests.

### P6 — Deluxe integration and packaging (3–5 weeks)
- Windows/Linux desktop and local server installer; macOS build contingent on test/signing capability.
- Pack manager, optional LAN mode, backup/export settings, update rollback, offline docs, accessibility and security review.
- Full content budget validation and low-spec performance test.
Exit: release candidate on clean Windows/Linux systems; installed packs <=500 GB; no mandatory AI or network; known limitations published.

### P7 — Post-release optional research features
- Local LLM with retrieval and citations, explicit uncertainty, no unsourced claims presented as reference facts, no network by default.
- Enrichment pilot 100 articles, then 1,000; measure accuracy, cost and editorial workload before scaling to 50k–100k.
- SecondStarEd integration via stable article/entity/exhibit URLs and optional read-only API. No coupling to student accounts.

## Storage allocation (GB, decimal, planning caps)
Wikipedia 135; metadata/search 20; dictionary 5; atlas 40; timelines 10; supplemental images 50; audio 20; video 100; exhibits/games 10; application 5; literature 25; optional AI 20; reserve 60. Total 500. Staging/rollback may need additional free space; preflight based on actual pack sizes. Default packs need not use whole budget.

## Performance and quality targets (to benchmark, not claims)
Reference 4-core/8 GB, recommended 8-core/16 GB, integrated GPU; SSD. Warm article p95 <=1 s, search p95 <=2 s on reference hardware; idle server RAM <=1 GB excluding OS/cache; atlas usable at 30 fps on reference graphics with fallback. Record cold/warm metrics, exact hardware and corpus versions. All core workflows tested with outbound network blocked; keyboard navigation and WCAG 2.2 AA target; no critical known security defects. 100% of distributed supplemental assets have provenance/license/attribution; editorial review gate for curated claims and quiz answers. Validate updates, interrupted download, bad checksums, corrupt archives and low disk. No raw data in Git.

## Suggested repository layout
```
apps/web/           # UI
apps/desktop/       # optional Tauri shell
services/catalog/   # local API, pack manager
packages/content/   # libzim adapter interfaces
packages/atlas/
packages/timeline/
packages/exhibits/
packages/adventure/
pipelines/          # reproducible data preparation
content/manifests/  # metadata only, no bulk datasets
tests/fixtures/
docs/adr/
docs/PROJECT_ORIGIN.md
docs/BUILD_PLAN.md
```

## First implementation backlog
E01 repo scaffold + CI + license decision; E02 libzim spike; E03 offline article viewer; E04 search and routing; E05 pack manifest schema and test fixture; E06 integrity/downloader; E07 threat model + HTML isolation; E08 UI shell and wireframes; E09 provenance schema; E10 full archive benchmark. Dependencies: E02→E03/E04; E05→E06; E07 before rendering untrusted HTML in production; E03/E04/E06→E10. Each issue should include acceptance tests, dependencies and explicit non-goals. Agents should submit small PRs; no autonomous bulk data download or corpus-wide AI generation without budget approval.

## Schedule and risk
Sequential P0–P6 planning range 20–34 weeks, dependent on staffing and content review; parallel UI/data work can shorten calendar time. First reference MVP after P1 (3–6 weeks indicative, not commitment). Main risks: libzim integration, licensing, corpus size/update overhead, editorial accuracy, historical map provenance, UI cohesion and cross-platform packaging. Mitigate via early spikes, small reproducible fixtures, staged packs and reviewed pilot datasets. Avoid full Wikimedia Commons/OSM mirrors, mandatory LLM, proprietary Encarta cloning and building a custom browser or full Wikipedia renderer.
