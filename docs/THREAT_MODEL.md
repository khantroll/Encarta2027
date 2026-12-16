# Threat model (E07)

Scope: the Phase 0/1 application as built on main: the loopback shell and content servers (`app/server.py`), the kiwix-serve provider (`app/provider.py`), the HTML/CSS sanitiser (`app/sanitize.py`) and the pack installer (`app/packs.py`). Later features (atlas, exhibits, adventure, LAN mode, desktop shell) must extend this file before they ship.

## Assets
- **The user's machine:** files, other local services, the browser profile. Nothing in an archive or pack may read, write or reach them.
- **The app shell origin** (`http://127.0.0.1:8700`): our own HTML/JS. It is trusted and must never run archive code.
- **Privacy:** what the user reads stays local. No request should tell a third party which article is open, including DNS lookups.
- **Installed packs:** their integrity, and the guarantee that a bad update never replaces a working pack.
- **Availability:** a hostile or broken archive should give an error, not hang or crash the app.

## Trust boundaries
| # | Boundary | Untrusted side | Trusted side |
|---|---|---|---|
| B1 | Archive content → browser | every byte from a ZIM: HTML, CSS, SVG, images, titles, search snippets | shell origin, user's browser |
| B2 | Pack source → store | manifest and files from a pack URL | pack store, active pack |
| B3 | kiwix-serve sidecar ↔ app | sidecar responses (archive data) | provider, servers |
| B4 | Network/LAN clients → servers | any other process or host | loopback servers |
| B5 | Content origin ↔ shell origin | archive pages in the iframe | shell UI and its state |

## Threats and mitigations
Status: **done** means implemented and tested on main or in this change; **planned** means a later issue owns it.

| Threat | Boundary | Mitigation | Status / test |
|---|---|---|---|
| Archive script runs (inline, `src`, handler, `javascript:` URL, SVG script) | B1 | (1) iframe `sandbox=""` with no allow flags; (2) content CSP `default-src 'none'`, `script-src 'none'` and `sandbox`; (3) sanitiser drops `script`, `on*` attributes, `svg`, `template`, frames and plugins, and drops `javascript:`/`data:` URLs even when obfuscated with entities, tabs or control characters | done: `test_sanitize`, `test_isolation`, `test_isolation_browser.test_hostile_page_is_inert`, `test_viewer_browser` |
| Archive page reaches the network (images, CSS, fonts, `@import`, `srcset`, inline `style` URLs) | B1 | CSP allows only `img-src 'self'` and `style-src 'self' 'unsafe-inline'`; the sanitiser removes remote `src`/`srcset`/`url()`, `@import`, `image-set()`, `@font-face` and CSS escape tricks, so nothing is even attempted | done: the browser test asserts no non-loopback request is attempted |
| DNS/connection hints leak reading activity (`dns-prefetch`, `preconnect`, `prefetch`, `preload`, `prerender`) | B1 | CSP does not cover these, so the sanitiser keeps only `<link rel="stylesheet">` with a same-origin `href` and drops every other `<link>`. `X-DNS-Prefetch-Control: off` is also sent | done: `test_connection_hints_removed_stylesheet_kept`, browser DOM check |
| Remote links leak on click or navigate away | B1, B5 | Remote `<a href>` becomes inert text with class `external-link` and a title showing the web address (other schemes are not echoed); `target`, `ping` and `rel` are dropped; the shell's `frame-src` and the sandbox (no top navigation or popups) block navigation anyway | done: browser test clicks `target=_top` and obfuscated links |
| `<base href>` or `<meta http-equiv=refresh>` redirects the page | B1 | Sanitiser drops all `base` and `meta`; CSP `base-uri 'none'` | done |
| Forms post data | B1 | Sanitiser drops `form`, `input`, `button`, `select` and `textarea`; CSP `form-action 'none'`; sandbox has no `allow-forms` | done |
| Archive content runs in or reads the shell origin | B5 | Separate origin (different port), sandboxed frame with an opaque origin, `frame-ancestors` limited to the shell, COOP `same-origin`; archive HTML is never inlined in shell pages (titles and snippets are escaped text) | done: `test_viewer`, `test_search` (hostile titles) |
| Path traversal or encoded paths reach files or other endpoints | B1, B3 | The content origin serves only `/a/BOOK/PATH` through the provider; there is no filesystem access. Paths with `..`/`.` segments, backslashes, control characters or anything still percent-encoded after one decode (`%2e`, `%2f`, `%5c`, `%00`, `%25`) are rejected (400). Book names match `[A-Za-z0-9._-]`. In-page `../` links resolve on the content origin and 404 | done: `test_isolation.test_encoded_and_traversal_paths_rejected`, `test_dot_dot_paths_stay_on_the_content_origin` |
| MIME confusion (HTML served as an image, plugin types) | B1 | Allowlist of MIME types (HTML, CSS, PNG, JPEG, GIF, WebP, SVG), otherwise 415; `nosniff`; HTML and CSS are re-serialised | done: `test_mime_allowlist` |
| Oversized entries exhaust memory or CPU | B1, B3 | Provider caps every entry at 20 MB and 8 concurrent upstream calls; content origin caps HTML at 8 MB and CSS at 1 MB (413); sanitiser is a single linear pass | done: `test_size_limits` |
| SVG with script or remote references | B1 | SVG is served only as `image/svg+xml` under the same CSP and `sandbox`, so scripts cannot run and remote fetches are blocked even if it is opened directly; inline `<svg>` in HTML is removed | done (CSP); SVG is not rewritten, see residual risks |
| Browser features abused (camera, clipboard, fullscreen, payment and others) | B1 | `Permissions-Policy` disables them on the content origin; sandbox has no allow flags | done |
| DNS rebinding or another site talking to the loopback servers | B4 | Both servers answer only when `Host` is `127.0.0.1:<port>` (421 otherwise), and are read-only (405 for writes) | done: `test_dns_rebinding_and_methods` |
| Another host on the LAN reaches the servers or the sidecar | B4, B3 | Everything binds `127.0.0.1`; kiwix-serve gets `-i 127.0.0.1` and an explicit port; the provider refuses non-loopback upstreams | done: `test_servers_bind_loopback_only`, E02 loopback proof |
| Tampered, truncated or corrupt pack replaces a working one | B2 | SHA-256 per file, size checks, ZIM structure and MD5 check, atomic `state.json` switch, previous version kept for rollback (E06) | done: `tests/test_packs.py` |
| Malicious manifest paths write outside the store | B2 | Schema forbids absolute, `..` and backslash paths; installer resolves every path inside the version directory | done (E05/E06) |
| Unsigned manifest from a spoofed source | B2 | Trust currently rests on the manifest URL (HTTPS recommended) | planned: signing decision (PACK_MANIFEST follow-up) |

Images hosted on other sites: remote images stay blocked and are never fetched; what replaces them (local copy, labeled local substitute, or offline placeholder) is decided in [ADR 0002](adr/0002-remote-images.md).

## Decision: archives that rely on small scripts
Archive JavaScript never runs: not in the sandbox, not through CSP, and the sanitiser removes it. No allow-list of "safe" archive scripts will be added.
- **What breaks:** anything that needs a script. Sections that start hidden (for example `style="display:none"`) and are revealed by a click handler stay hidden. Script-built widgets, maps, galleries or search boxes inside article pages do nothing. The fixture page `collapsible` pins this: its script-revealed section stays hidden (`test_isolation_browser.test_script_dependent_section_stays_hidden_details_still_work`).
- **What keeps working:** `<details>/<summary>`, which the browser opens without scripts (pinned by the same test), plus links, images, tables, CSS and `<noscript>` fallback content, which is shown.
- **Follow-up:** check how real MWoffliner archives mark collapsible sections when E10 has an approved archive on disk. If needed, add archive-specific CSS overrides that expand them. The fix should be CSS, never script.

## Sidecar binding requirements (kiwix-serve or a later libzim backend)
1. Bind to `127.0.0.1` (or `::1`) only, with an explicit port. The app passes `-i 127.0.0.1 -p PORT` and checks the listener (E02 proof).
2. The provider talks only to a loopback upstream and never takes a user-supplied upstream URL.
3. Sidecar responses are untrusted data (B3). They are size-capped, and HTML never reaches the browser unsanitised.
4. Private kiwix-serve endpoints (`/content`, `/random`) may be used only behind the provider interface, and are never exposed to the browser.
5. Even when LAN mode exists, the sidecar stays on loopback behind the app and is never exposed directly.

## LAN mode requirements (not implemented; LAN mode is out of scope for E07)
1. Off by default. Turning it on is an explicit admin action, shown in the UI.
2. The app server, not kiwix-serve, is the only listener on the LAN interface. The sidecar stays on loopback.
3. Authentication is required for every request. Read-only guest access uses a per-installation secret or a pairing code. Admin actions (installing or removing packs, settings) need a separate admin credential and work only from the host machine by default.
4. Sessions use HttpOnly, SameSite=Strict cookies, and every state-changing request needs CSRF protection. The `Host` check is updated to the configured LAN name or address.
5. Shell and content stay on separate origins with the same CSP, sandbox and sanitiser. The content origin must not share cookies with the shell (different port or host).
6. Rate limits on login and on the content origin, plus request logging without article contents.
7. TLS is recommended on shared networks. Without it, the UI warns that traffic is readable on the LAN.
8. LAN mode gets a threat-model update and its own tests before it ships.

## Residual risks and open items
- `style-src 'unsafe-inline'` stays, so articles keep their inline styles. CSS cannot run script here, and remote fetches are blocked by CSP and removed by the sanitiser. The remaining risk is visual spoofing inside the frame.
- The sanitiser parses with `html.parser`, which differs from the browser's parser in edge cases. The output is re-serialised from an allowlist and is still covered by the sandbox and CSP, so a parser difference cannot add script or remote requests. At worst it changes layout.
- SVG files are served as-is (CSP and sandbox apply). Rewriting SVG is deferred until real archives show whether it is needed.
- Following a link inside an article does not update the shell URL (docs/VIEWER.md).
- Nothing has run on Windows yet, which the Phase 0 gate A requires.
