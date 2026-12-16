# Encarta2027 (working name)

An offline, discovery-first multimedia encyclopedia built on local Wikipedia archives (openZIM/Kiwix), with an atlas, timelines, media, interactive exhibits and an educational adventure. Local-first, no required internet or AI.

**Status:** Phase 0 in progress. E01–E05 are merged: repo scaffold and CI, the kiwix-serve spike, the pack manifest schema, an offline article viewer with an isolated content origin, and search with title suggestions. E06 (pack installer) is in review. Not production-ready: nothing has run on Windows, and untrusted article HTML must not be shown in a production build before the threat model (#7).

- [Project origin](docs/PROJECT_ORIGIN.md)
- [Build plan](docs/BUILD_PLAN.md)
- [ADR 0001 — archive engine](docs/adr/0001-archive-engine.md)
- [Phase 0 spike handoff](docs/PHASE_0_SPIKE.md)
- [Viewer and search](docs/VIEWER.md), [pack manifest](docs/PACK_MANIFEST.md), [pack installer](docs/PACKS.md)
- Backlog: [issues](https://github.com/khantroll/Encarta2027/issues)

## Target

Deluxe edition first: ≤500 GB installed, 1 TB SSD recommended, Windows and Linux, optional household/school LAN mode.

## Notes

"Encarta2027" is a working name. This project is not affiliated with or endorsed by Microsoft, and it does not use proprietary Encarta content or assets.

## License

Software: GPL-3.0-or-later (see [LICENSE](LICENSE)), pending dependency compatibility review in ADR 0001. Content packs carry their own licenses and attribution.
