# Contributing

Working rules for people and agents.

- One concern per PR, linked to its issue. Keep PRs small enough to review in one sitting.
- Every PR states what was verified and how (commands and results).
- No archives, tiles or bulk data in Git. CI uses small synthetic fixtures only; `scripts/check_repo.py` enforces this.
- No bulk archive downloads, and no corpus-wide AI generation, without an approved budget recorded in an issue.
- Never render untrusted archive HTML in the privileged app origin (see ADR 0001).
- Do not use or recreate proprietary Encarta assets, screens or trade dress. Build an original identity.
- Record every new dependency and content source with version, license and source URL in `docs/LICENSES.md` once it exists (#9).
- Architecture changes go in `docs/adr/`.
