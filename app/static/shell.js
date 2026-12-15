// Shell-only script (trusted, served from the shell origin). Archive content never runs scripts.
document.getElementById("back").addEventListener("click", () => history.back());
document.getElementById("forward").addEventListener("click", () => history.forward());

// Title suggestions while typing. Enter opens the top suggestion; "All results" (or the Search
// button) opens the full-text results page. Without this script the form still works.
const form = document.getElementById("search");
if (form) {
  const input = form.elements.q, list = document.getElementById("suggestions");
  let items = [], active = -1, seq = 0, timer = null, stale = false, ctl = null;
  const book = () => form.elements.book.value;
  const hide = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; input.removeAttribute("aria-activedescendant"); };
  const go = (i) => { location.href = items[i].href; };
  const mark = (i) => {
    active = i;
    [...list.children].forEach((li, j) => li.setAttribute("aria-selected", String(j === i)));
    if (i >= 0) input.setAttribute("aria-activedescendant", list.children[i].id); else input.removeAttribute("aria-activedescendant");
  };
  const show = (found, term) => {
    items = found.map((s) => ({ label: s.title, href: "/read/" + encodeURIComponent(book()) + "/" + s.path.split("/").map(encodeURIComponent).join("/") }));
    items.push({ label: "All results for “" + term + "”", href: "/search?book=" + encodeURIComponent(book()) + "&q=" + encodeURIComponent(term), all: true });
    list.replaceChildren(...items.map((it, i) => {
      const li = document.createElement("li");
      li.id = "sug-" + i; li.setAttribute("role", "option"); li.setAttribute("aria-selected", "false");
      li.textContent = it.label;  // textContent only: titles come from untrusted archives
      li.addEventListener("mousedown", (e) => { e.preventDefault(); go(i); });
      return li;
    }));
    stale = false;
    list.hidden = false; input.setAttribute("aria-expanded", "true"); mark(-1);
  };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    seq++; stale = true;  // anything on screen or in flight belongs to older text
    if (ctl) ctl.abort();
    const term = input.value.trim();
    if (!term) { hide(); return; }
    timer = setTimeout(async () => {
      const mine = seq;
      ctl = new AbortController();
      try {
        const r = await fetch("/suggest?book=" + encodeURIComponent(book()) + "&term=" + encodeURIComponent(term), { signal: ctl.signal });
        if (mine !== seq) return;
        if (!r.ok) { hide(); return; }  // failed: fall back to plain form behaviour
        show(await r.json(), term);
      } catch (e) { if (mine === seq) hide(); }
    }, 120);
  });
  form.elements.book.addEventListener("change", () => { seq++; if (ctl) ctl.abort(); hide(); });
  input.addEventListener("keydown", (e) => {
    if (e.isComposing || e.keyCode === 229) return;  // IME: Enter confirms the composition, not the search
    if (list.hidden) return;
    if (e.key === "ArrowDown") { e.preventDefault(); mark((active + 1) % items.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); mark((active - 1 + items.length) % items.length); }
    else if (e.key === "Escape") { hide(); }
    else if (e.key === "Enter" && !e.shiftKey) {
      const i = active >= 0 ? active : 0;
      // A list for older text, or no title hit: let the form submit the current text.
      if (!stale && items.length && !(items.length === 1 && items[0].all)) { e.preventDefault(); go(i); }
    }
  });
  input.addEventListener("blur", () => setTimeout(hide, 100));
}
