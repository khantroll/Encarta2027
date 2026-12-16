# UI shell and discovery wireframes (E08)

Low-fidelity, original wireframes and a navigable UI shell for the discovery pages, built on the E03 viewer. Issue #8, Workstream B of [PHASE_0_SPIKE.md](PHASE_0_SPIKE.md).

**Gate B status: open.** The wireframes need the owner's approval. Nothing here marks Gate B as passed.

## Wireframes
Committed as SVG source in [wireframes/](wireframes/): home, subject, article, atlas, timeline, media, exhibit, adventure. They are greyscale boxes with plain labels, drawn for this project; no proprietary Encarta screens, assets or trade dress. Every mock item carries a MOCK badge. The running app shows them at `/wireframes`.

## Shell
Code: [`app/discovery.py`](../app/discovery.py) (pages and mock catalogue), `ShellHandler.page` in [`app/server.py`](../app/server.py) (shared frame), [`app/static/shell.css`](../app/static/shell.css). Python standard library and plain HTML/CSS; the only script is the existing shell script for back/forward and search suggestions. No Node toolchain.

On every page:
- **Persistent navigation:** Home, Subjects, Atlas, Timeline, Media, Exhibits, Adventure, Library. The current section has `aria-current="page"`.
- **Global search:** the existing E04 search box with title suggestions, in the top bar.
- **Back / Forward** buttons, breadcrumbs (`nav` labelled "Breadcrumb"), and a skip link to the main content.
- **Offline pack state:** "Offline · N archives installed", counted from the archives the server can read.

| Path | Page |
|---|---|
| `/` | Home: editorial feature, subject directory, discover by map / time, exhibit spotlight, installed archives |
| `/subjects`, `/subjects/<id>` | Subject directory and a subject with its articles, related places and events |
| `/mock/article/<id>` | Mock article: content area, contextual facts, source and snapshot, media strip, related topics, map/timeline links |
| `/atlas`, `/atlas/<id>` | Atlas with place list, map area and selected place linked to articles and events |
| `/timeline`, `/timeline/<id>` | Timeline with events linked to articles and places |
| `/media`, `/exhibits`, `/exhibits/<id>`, `/adventure` | Media gallery, exhibits, adventure entry |
| `/library` | Installed archives (the old home list) |
| `/wireframes`, `/wireframes/<name>.svg` | Wireframes for Gate B review |
| `/read/...`, `/search`, `/suggest` | Unchanged E03/E04 viewer and search |

Demo flow: Home → Mock subject A → Mock article A1 → Mock place A1 (Atlas) or Mock event A1 (Timeline), and back to the article from either.

## Mock data
Every discovery item is a placeholder named "Mock …" and carries a visible MOCK badge; each discovery page also shows a "Mock data" banner. No invented facts are presented as real. Side modules with nothing to show are left out (for example Mock article A2 has no places, media or facts). Stable mock IDs link subjects, articles, places and events.

## Accessibility
- Keyboard-first: every control is a native link, button or form field in DOM order; visible focus outline; skip link.
- Contrast: text colours meet WCAG AA (4.5:1) against their backgrounds; checked in `tests/test_discovery_browser.py`.
- Reduced motion: the existing `prefers-reduced-motion: reduce` rule turns off animation and transitions; nothing animates by default.
- Responsive: columns stack below 800 px; no horizontal scrolling at 400 px wide.

## Isolation
The shell pages are our own HTML in the shell origin. No inline styles or scripts, so the shell CSP is unchanged. Archive articles still open at `/read/...` inside `<iframe sandbox="">` on the separate content origin, sanitised as in E07. Neither the sanitiser nor either CSP was changed.

## Tests
`tests/test_discovery.py` (HTTP: nav, current section, breadcrumbs, pack state, flow links, mock labels, hidden modules, 404s, wireframes, isolation) and `tests/test_discovery_browser.py` (Chromium: keyboard-only flow, focus outline, skip link, reduced motion, narrow layout, contrast, no request leaves loopback).

## Not in this change
- Real subjects, atlas, timeline, media, exhibits or adventure content; real map rendering.
- Gate B approval (owner).
- Windows run.
