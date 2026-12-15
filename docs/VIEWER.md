# Offline article viewer and search (E03, E04)

Minimal local shell that shows archive articles through a provider interface, in an isolated content origin. **Not for production rendering until the threat model in #7 is done.**

## Run
```bash
pip install -r tests/requirements.txt
python scripts/spike/build_fixture.py build/synthetic-fixture.zim
python -m app.server --zim build/synthetic-fixture.zim
```
Open the printed `http://127.0.0.1:8700/`. Everything binds to `127.0.0.1`.

## Design
- `app/provider.py`: backend-independent `Provider` protocol (`list_archives`, `metadata`, `main_path`, `get_entry`, `search`, `suggest`, `capabilities`) and `KiwixServeProvider`. `get_entry` returns bytes, MIME and the canonical path (redirects resolved). Entry paths and archive names are validated (no `..`, backslashes, control characters). The upstream must be loopback; no user-supplied URLs. The only HTML parsing is of kiwix-serve search results, behind the interface, and is temporary (ADR 0001). Private kiwix-serve paths (`/content/BOOK`) are used only to find the main page, in one place.
- `app/server.py`: two loopback servers. The **shell origin** (`:8700`) serves our own HTML/JS. The **content origin** (`:8701`, a different origin because the port differs) serves archive bytes only.
- Isolation: the shell embeds each article in `<iframe sandbox="">` (no scripts, forms, popups, top navigation). The content origin also sends `Content-Security-Policy: default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; sandbox; form-action 'none'; frame-ancestors <shell>`, `nosniff`, `no-referrer`. Only an allowlist of MIME types is served (others get 415). Fonts are not served: the sandboxed frame has an opaque origin, so font loads would need CORS. Both servers check the `Host` header (DNS rebinding) and are read-only.
- No TypeScript or Node toolchain yet: the shell is Python stdlib plus one small script (`app/static/shell.js`, back/forward and the search box), so there is nothing to install beyond pip packages. The provider interface is what a later UI or backend choice has to keep.

## Search and routing (E04)
- Routes on the shell origin, all plain GET URLs so reload, back and forward work: `/` (home), `/search?book=B&q=...&start=N&n=PAGE` (server-rendered results, page size `n` default 10, max 50), `/read/B/PATH` (article), and `/suggest?book=B&term=...` (JSON for the box).
- `provider.search` returns structured hits (`title`, `path`, plain-text `snippet`) in a `SearchPage` (`has_more`, `mode`). The only HTML parsing is of kiwix-serve's results list inside `KiwixServeProvider` and is marked temporary there. kiwix-serve counts `start` from 1; the provider takes a 0-based start.
- Typing in the search box shows title suggestions (`/suggest`, debounced). Enter opens the top suggestion; Arrow keys move; the last item, "All results", and the Search button open the results page. With no title match Enter submits the form. Without JavaScript the form still goes to `/search`. Suggestion labels are set with `textContent` only.
- An archive without a full-text index (`capabilities.fulltext_search` false) falls back to title matches and the results page shows a visible notice. Tests use a second fixture built with `build(..., indexed=False)`.
- Unicode queries work in the URL, in suggestions and in full-text search (`Überflug`, `zürich`).

## Known limits
- CSP does not govern DNS/connection hints (`<link rel=dns-prefetch|preconnect>`). `X-DNS-Prefetch-Control: off` is sent, but a hostile page might still cause a DNS lookup of a hostname it chooses. No such lookup was reproduced in tests; closing this for good needs HTML sanitising (#7).
- Upstream calls are capped at 8 concurrent and each entry at 20 MB, but the servers are otherwise unbounded threaded loopback servers for one local user. The shell fetches an entry once to check it exists and the frame fetches it again.
- The shell only answers to `127.0.0.1:<port>`; `localhost` is refused because origins are pinned to the IP.
- Following a link inside an article navigates the iframe, not the shell, so the shell URL does not change and reloading the shell page returns to the article it was opened with. Home, search and article routes opened from the shell are fully routed; only in-article link following is not. Browser back/forward (and the shell Back/Forward buttons) still work through the joint session history. Fixing this needs link rewriting, which is out of scope here.
- `style-src 'unsafe-inline'` is allowed on the content origin so articles keep their inline styles; scripts are never allowed.

## Tests
```bash
python -m unittest discover -s tests
```
`tests/test_viewer.py` covers the provider, headers, redirects, errors, path traversal, host checks. `tests/test_search.py` and `tests/test_search_browser.py` cover E04 (hits, paging, Unicode, no-index notice, suggestions, Enter, routing across reload/back/forward). `tests/test_viewer_browser.py` runs Chromium (Playwright): the malicious fixture page executes nothing and no request leaves loopback (CSP blocks the remote image: request failure `csp`; the sandbox blocks the script), images/CSS/relative links/non-ASCII/redirects work, back/forward and keyboard navigation work. CI runs both with the network blocked after setup.
