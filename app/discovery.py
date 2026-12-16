"""E08 UI shell: discovery pages built from clearly labelled MOCK data (issue #8, Workstream B).

Every item here is a placeholder whose name starts with "Mock"; nothing in this module is a fact.
Real content (subjects, atlas, timeline, media, exhibits, adventure) arrives in later phases. The pages
are plain server-rendered HTML in the trusted shell origin: no inline styles or scripts, so the shell
CSP is unchanged. Archive articles stay in the isolated content frame exactly as in E03/E07.
"""
from pathlib import Path
import html



def esc(s) -> str:
    return html.escape(str(s), quote=True)

WIREFRAMES = Path(__file__).resolve().parent.parent / "docs" / "wireframes"

NAV = [("Home", "/"), ("Subjects", "/subjects"), ("Atlas", "/atlas"), ("Timeline", "/timeline"),
       ("Media", "/media"), ("Exhibits", "/exhibits"), ("Adventure", "/adventure"), ("Library", "/library")]

MOCK_NOTE = ('<p class="mock-banner" role="note"><strong>Mock data.</strong> Everything marked '
             '<span class="mock">MOCK</span> on these pages is a placeholder for layout review. '
             'It is not real content and states no facts. '
             '<a href="/wireframes">Wireframes for review (Gate B)</a></p>')


def mock(text="MOCK"):
    return f'<span class="mock">{esc(text)}</span>'


def link(href, label, is_mock=True):
    return f'<a href="{esc(href)}">{esc(label)}</a>' + (" " + mock() if is_mock else "")


# --- mock catalogue -------------------------------------------------------------------------------
# Stable mock IDs link subjects, articles, places and events to each other (Workstream B).
SUBJECTS = {
    "mock-subject-a": {"title": "Mock subject A", "articles": ["mock-article-a1", "mock-article-a2"],
                       "sub": ["Mock sub-subject A1", "Mock sub-subject A2"]},
    "mock-subject-b": {"title": "Mock subject B", "articles": ["mock-article-b1"],
                       "sub": ["Mock sub-subject B1"]},
    "mock-subject-c": {"title": "Mock subject C", "articles": ["mock-article-c1"],
                       "sub": ["Mock sub-subject C1"]},
}
ARTICLES = {
    "mock-article-a1": {"title": "Mock article A1", "subject": "mock-subject-a",
                        "related": ["mock-article-a2", "mock-article-b1"],
                        "places": ["mock-place-a1"], "events": ["mock-event-a1"],
                        "media": ["mock-media-1"], "facts": True},
    "mock-article-a2": {"title": "Mock article A2", "subject": "mock-subject-a",
                        "related": ["mock-article-a1"], "places": [], "events": ["mock-event-a2"],
                        "media": [], "facts": False},  # no places, no media, no facts: modules hidden
    "mock-article-b1": {"title": "Mock article B1", "subject": "mock-subject-b",
                        "related": ["mock-article-a1"], "places": ["mock-place-b1"], "events": [],
                        "media": ["mock-media-2"], "facts": True},
    "mock-article-c1": {"title": "Mock article C1", "subject": "mock-subject-c",
                        "related": [], "places": [], "events": [], "media": [], "facts": False},
}
PLACES = {
    "mock-place-a1": {"title": "Mock place A1", "articles": ["mock-article-a1"], "events": ["mock-event-a1"],
                      },
    "mock-place-b1": {"title": "Mock place B1", "articles": ["mock-article-b1"], "events": [],
                      },
    "mock-place-c1": {"title": "Mock place C1", "articles": [], "events": ["mock-event-a2"],
                      },
}
EVENTS = {
    "mock-event-a1": {"title": "Mock event A1", "when": "Mock date 1", "articles": ["mock-article-a1"],
                      "places": ["mock-place-a1"]},
    "mock-event-a2": {"title": "Mock event A2", "when": "Mock date 2", "articles": ["mock-article-a2"],
                      "places": ["mock-place-c1"]},
    "mock-event-b1": {"title": "Mock event B1", "when": "Mock date 3", "articles": [], "places": []},
}
MEDIA = {f"mock-media-{i}": f"Mock media item {i}" for i in range(1, 7)}
EXHIBITS = {"mock-exhibit-a": {"title": "Mock exhibit A", "articles": ["mock-article-a1", "mock-article-a2"]},
            "mock-exhibit-b": {"title": "Mock exhibit B", "articles": ["mock-article-b1"]}}


def crumbs_html(crumbs):
    """crumbs: list of (label, href or None). Last item is the current page."""
    if not crumbs:
        return ""
    parts = []
    for i, (label, href) in enumerate(crumbs):
        last = i == len(crumbs) - 1
        parts.append(f'<span aria-current="page">{esc(label)}</span>' if last or not href
                     else f'<a href="{esc(href)}">{esc(label)}</a>')
    return '<nav aria-label="Breadcrumb" class="crumbs"><ol>' + "".join(f"<li>{p}</li>" for p in parts) + "</ol></nav>"


def nav_html(section):
    items = "".join(
        f'<li><a href="{href}"' + (' aria-current="page"' if label == section else "") + f'>{label}</a></li>'
        for label, href in NAV)
    return f'<nav aria-label="Primary" class="primary"><ul>{items}</ul></nav>'


def card(title, body, href=None, is_mock=True, cls=""):
    t = f'<a href="{esc(href)}">{esc(title)}</a>' if href else esc(title)
    return (f'<div class="wf {cls}"><h3>{t}{" " + mock() if is_mock else ""}</h3>{body}</div>')


def module(title, items, is_mock=True):
    """A side module; hidden (not rendered) when it has no items."""
    if not items:
        return ""
    lis = "".join(f"<li>{i}</li>" for i in items)
    return f'<section class="wf module"><h2>{esc(title)}{" " + mock() if is_mock else ""}</h2><ul>{lis}</ul></section>'


def article_links(ids):
    return [link(f"/mock/article/{i}", ARTICLES[i]["title"]) for i in ids]


def place_links(ids):
    return [link(f"/atlas/{i}", PLACES[i]["title"] + " (Atlas)") for i in ids]


def event_links(ids):
    return [link(f"/timeline/{i}", EVENTS[i]["title"] + " (Timeline)") for i in ids]


# --- pages: each returns (status, title, section, crumbs, body) -------------------------------------
def home(archives_html):
    subjects = "".join(
        f'<li class="wf subject">{link("/subjects/" + sid, s["title"])}</li>' for sid, s in SUBJECTS.items())
    body = (MOCK_NOTE + "<h1>Home</h1>"
            '<div class="cols-2-1">'
            + card("Editorial feature (mock)", "<p>Mock feature title. Placeholder text for the layout; "
                   "not a fact.</p><p class='lines' aria-hidden='true'></p>", "/mock/article/mock-article-a1")
            + card("Exhibit spotlight (mock)", '<p><a href="/exhibits/mock-exhibit-a">Mock exhibit A</a></p>'
                   '<div class="ph">[image placeholder]</div>')
            + "</div>"
            f'<section aria-labelledby="subj"><h2 id="subj">Subject directory</h2><ul class="grid">{subjects}</ul></section>'
            '<div class="cols-2">'
            + card("Discover by map (mock)", '<div class="ph round">map area</div><p>'
                   + link("/atlas", "Open the Atlas") + "</p>")
            + card("Discover by time (mock)", '<div class="ph">timeline strip</div><p>'
                   + link("/timeline", "Open the Timeline") + "</p>")
            + "</div>"
            '<section aria-labelledby="lib"><h2 id="lib">Library</h2>' + archives_html + "</section>")
    return 200, "Home", "Home", [("Home", None)], body


def subjects():
    lis = "".join(f'<li class="wf subject">{link("/subjects/" + sid, s["title"])}<p class="muted">'
                 f'{len(s["articles"])} mock article(s)</p></li>' for sid, s in SUBJECTS.items())
    body = MOCK_NOTE + f'<h1>Subjects</h1><ul class="grid">{lis}</ul>'
    return 200, "Subjects", "Subjects", [("Home", "/"), ("Subjects", None)], body


def subject(sid):
    s = SUBJECTS.get(sid)
    if not s:
        return None
    arts = "".join(f'<li class="wf">{link("/mock/article/" + a, ARTICLES[a]["title"])}'
                  '<p class="muted">one-line mock teaser</p></li>' for a in s["articles"])
    subs = "".join(f'<li class="wf">{esc(x)} {mock()}</li>' for x in s["sub"])
    places = [p for p, v in PLACES.items() if set(v["articles"]) & set(s["articles"])]
    events = [e for e, v in EVENTS.items() if set(v["articles"]) & set(s["articles"])]
    body = (MOCK_NOTE + f'<h1>{esc(s["title"])} {mock()}</h1>'
            '<div class="cols-2-1"><div>'
            + card("Subject summary (mock)", "<p>Placeholder text describing the layout only.</p>")
            + f'<section><h2>Sub-subjects {mock()}</h2><ul class="grid">{subs}</ul></section>'
            + f'<section><h2>Articles in this subject {mock()}</h2><ul class="stack">{arts}</ul></section>'
            "</div><aside>"
            + module("Related places (mock)", place_links(places))
            + module("Related events (mock)", event_links(events))
            + "</aside></div>")
    return 200, s["title"], "Subjects", [("Home", "/"), ("Subjects", "/subjects"), (s["title"], None)], body


def article(aid):
    a = ARTICLES.get(aid)
    if not a:
        return None
    s = SUBJECTS[a["subject"]]
    facts = (["<span>Mock field: mock value</span>"] * 3) if a["facts"] else []
    side = (module("Contextual facts (mock)", facts)
            + '<section class="wf module"><h2>Source and snapshot ' + mock() + '</h2>'
              '<p class="muted">Mock archive name · mock snapshot date. Real attribution comes with '
              'the provenance work (E09).</p></section>'
            + module("Media strip (mock)", [f'{esc(MEDIA[m])} {mock()}' for m in a["media"]])
            + module("Related topics (mock)", article_links(a["related"]))
            + module("Map and timeline links (mock)", place_links(a["places"]) + event_links(a["events"])))
    body = (MOCK_NOTE + f'<h1>{esc(a["title"])} {mock()}</h1>'
            '<div class="cols-2-1"><article class="wf content" aria-label="Mock article content">'
            '<h2>Article content ' + mock() + '</h2>'
            '<p>Placeholder paragraphs for layout only. This mock article states no facts. A real '
            'archive article is shown in the isolated content frame instead '
            '(<a href="/library">open one from the Library</a>).</p>'
            '<p class="lines" aria-hidden="true"></p><div class="ph">[image / offline placeholder]</div>'
            '<p class="lines" aria-hidden="true"></p></article>'
            f'<aside aria-label="Article modules">{side}</aside></div>')
    crumbs = [("Home", "/"), ("Subjects", "/subjects"), (s["title"], "/subjects/" + a["subject"]),
              (a["title"], None)]
    return 200, a["title"], "Subjects", crumbs, body


def atlas(pid=None):
    sel = PLACES.get(pid) if pid else None
    if pid and not sel:
        return None
    lis = "".join(
        '<li' + (' aria-current="true"' if p == pid else "") + '>' + link(f"/atlas/{p}", v["title"]) + "</li>"
        for p, v in PLACES.items())
    pins = "".join(
        f'<li class="{"sel" if p == pid else ""}">'
        f'<a href="/atlas/{p}">{esc(v["title"])}</a> {mock()}</li>' for p, v in PLACES.items())
    detail = ""
    if sel:
        detail = (f'<section class="wf module"><h2>{esc(sel["title"])} {mock()}</h2>'
                  '<p class="muted">Placeholder text for the selected place.</p></section>'
                  + module("Articles (stable IDs, mock)", article_links(sel["articles"]))
                  + module("Events here (mock)", event_links(sel["events"])))
    else:
        detail = '<section class="wf module"><h2>Selected place</h2><p>Choose a mock place from the list or map.</p></section>'
    body = (MOCK_NOTE + f'<h1>Atlas {mock()}</h1><div class="cols-atlas">'
            f'<section class="wf"><h2>Place list {mock()}</h2><ul class="stack plain">{lis}</ul></section>'
            f'<section class="ph map" aria-label="Offline map area (mock)"><ul class="pins">{pins}</ul>'
            '<p class="muted">offline map area (mock)</p></section>'
            f'<aside aria-label="Selected place">{detail}</aside></div>')
    crumbs = [("Home", "/"), ("Atlas", "/atlas" if sel else None)] + ([(sel["title"], None)] if sel else [])
    return 200, "Atlas", "Atlas", crumbs, body


def timeline(eid=None):
    sel = EVENTS.get(eid) if eid else None
    if eid and not sel:
        return None
    marks = "".join(
        f'<li{" class=sel" if e == eid else ""}>{link(f"/timeline/{e}", v["title"])}'
        f'<span class="muted"> {esc(v["when"])}</span></li>' for e, v in EVENTS.items())
    if sel:
        detail = (f'<section class="wf module"><h2>{esc(sel["title"])} {mock()}</h2>'
                  f'<p class="muted">{esc(sel["when"])} (mock label)</p></section>'
                  + module("Linked by stable ID (mock)",
                           article_links(sel["articles"]) + place_links(sel["places"])))
    else:
        detail = '<section class="wf module"><h2>Selected event</h2><p>Choose a mock event on the timeline.</p></section>'
    body = (MOCK_NOTE + f'<h1>Timeline {mock()}</h1>'
            f'<section class="wf"><h2>Events {mock()}</h2><ol class="timeline">{marks}</ol></section>'
            f'<div class="cols-2">{detail}</div>')
    crumbs = [("Home", "/"), ("Timeline", "/timeline" if sel else None)] + ([(sel["title"], None)] if sel else [])
    return 200, "Timeline", "Timeline", crumbs, body


def media():
    items = "".join(
        f'<li class="wf"><div class="ph">[media placeholder]</div><h3>{esc(m)} {mock()}</h3>'
        '<p class="muted">source · license · credit (mock)</p></li>' for m in MEDIA.values())
    body = MOCK_NOTE + f'<h1>Media {mock()}</h1><ul class="grid">{items}</ul>'
    return 200, "Media", "Media", [("Home", "/"), ("Media", None)], body


def exhibits(xid=None):
    if xid is None:
        lis = "".join(f'<li class="wf">{link("/exhibits/" + x, v["title"])}</li>' for x, v in EXHIBITS.items())
        body = MOCK_NOTE + f'<h1>Exhibits {mock()}</h1><ul class="grid">{lis}</ul>'
        return 200, "Exhibits", "Exhibits", [("Home", "/"), ("Exhibits", None)], body
    x = EXHIBITS.get(xid)
    if not x:
        return None
    steps = "".join(f'<li class="ph">Step {i}</li>' for i in range(1, 5))
    others = [link("/exhibits/" + o, v["title"]) for o, v in EXHIBITS.items() if o != xid]
    body = (MOCK_NOTE + f'<h1>{esc(x["title"])} {mock()}</h1><div class="cols-2-1"><div>'
            f'<section class="wf"><h2>Interactive exhibit area {mock()}</h2>'
            '<p class="muted">Step by step; every step is reachable by keyboard and nothing moves '
            'on its own.</p>'
            f'<ol class="steps">{steps}</ol>'
            '<p><button type="button">Previous step</button> <button type="button">Next step</button></p>'
            f'<section class="wf"><h3>Text alternative {mock()}</h3><p>The same mock content as plain text.</p>'
            '</section></section></div><aside>'
            + card("About this exhibit (mock)", "<p>Placeholder text.</p>")
            + module("Related articles (mock)", article_links(x["articles"]))
            + "</aside></div>" + module("Other exhibits (mock)", others))
    return 200, x["title"], "Exhibits", [("Home", "/"), ("Exhibits", "/exhibits"), (x["title"], None)], body


def adventure():
    paths = "".join(f'<li class="wf">Mock path {i} {mock()}</li>' for i in range(1, 4))
    chapters = "".join(f'<li class="ph">Mock chapter {i}</li>' for i in range(1, 5))
    body = (MOCK_NOTE + f'<h1>Adventure {mock()}</h1><div class="cols-2-1"><div>'
            + card("Adventure introduction (mock)", '<p>Placeholder text only; no invented story.</p>'
                   '<p><button type="button">Start (mock)</button> <button type="button">Continue (mock)</button></p>')
            + f'</div><aside><section class="wf"><h2>Choose a path {mock()}</h2><ul class="stack">{paths}</ul>'
            '</section></aside></div>'
            f'<section class="wf"><h2>Progress and saved state {mock()}</h2><p class="muted">Local only.</p>'
            f'<ul class="grid">{chapters}</ul></section>')
    return 200, "Adventure", "Adventure", [("Home", "/"), ("Adventure", None)], body


def library(archives_html):
    body = ('<h1>Library</h1><p>Installed archives. Articles open in the isolated content frame.</p>'
            + archives_html)
    return 200, "Library", "Library", [("Home", "/"), ("Library", None)], body


WIREFRAME_PAGES = ["home", "subject", "article", "atlas", "timeline", "media", "exhibit", "adventure"]


def wireframes():
    figs = "".join(
        f'<figure class="wf"><figcaption><a href="/wireframes/{n}.svg">{n.capitalize()} wireframe</a></figcaption>'
        f'<a href="/wireframes/{n}.svg"><img src="/wireframes/{n}.svg" alt="Low-fidelity {n} wireframe with '
        f'mock items" width="1200" height="800"></a></figure>' for n in WIREFRAME_PAGES)
    body = ('<h1>Wireframes (E08)</h1><p class="notice" role="status">Gate B: these wireframes need the '
            'owner\'s approval. They are not approved yet.</p>' + figs)
    return 200, "Wireframes", None, [("Home", "/"), ("Wireframes", None)], body


def route(path, archives_html):
    """Return a page tuple for a discovery path, or None if this module does not own it."""
    parts = [p for p in path.split("/") if p]
    if not parts:
        return home(archives_html)
    head, rest = parts[0], parts[1:]
    if head == "mock":
        if len(parts) == 3 and parts[1] == "article":
            return article(parts[2]) or "missing"
        return None
    if len(rest) > 1:
        return None
    arg = rest[0] if rest else None
    table = {
        "subjects": (subjects, subject), "mock": (None, None), "atlas": (lambda: atlas(), atlas),
        "timeline": (lambda: timeline(), timeline), "media": (media, None),
        "exhibits": (lambda: exhibits(), exhibits), "adventure": (adventure, None),
        "library": (lambda: library(archives_html), None), "wireframes": (wireframes, None),
    }
    if head not in table:
        return None
    index, detail = table[head]
    if arg is None:
        return index() if index else None
    if detail is None:
        return None
    return detail(arg) or "missing"
