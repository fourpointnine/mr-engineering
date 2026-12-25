// mr-engineering study site: what every page shares. The header (module menu, whether a session is
// listening) and following the session. Opened from disk there is no server, so it stays static.
(function () {
  "use strict";

  const LISTENER = {
    listening: ["listening", "Claude is listening"],
    marking: ["listening", "Claude is marking"],
    away: ["away", "No session: answers wait for the next one"],
  };
  const el = (id) => document.getElementById(id);
  const live = location.protocol.startsWith("http");
  const project = document.body.dataset.project;
  const status = el("status"), notice = el("notice");
  let seen = null;  // the session's last move and last addition when this page opened

  const urlOf = (p) => "/" + encodeURIComponent(p.project) + "/" +
    (p.board ? encodeURIComponent(p.board) + ".html" : "") + (p.anchor ? "#" + p.anchor : "");

  function make(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  function setStatus(cls, text) {
    status.className = cls;
    if (status.textContent !== text) status.textContent = text;
  }

  function offer(text, target) {
    const a = make("a", "", text);
    a.href = urlOf(target);
    notice.replaceChildren(a);
  }

  // The tab moves only when the session opens a page, and never while an answer is being typed.
  // Something added elsewhere is offered as a link. What was there when the page opened is old news.
  async function follow(state, here, busy, leave) {
    const nav = state.nav || {}, added = state.added || {};
    const elsewhere = (p) => p.project && (p.project !== here.project || (p.board || "") !== here.board);
    const first = seen === null, last = seen || {};
    seen = { nav: nav.at, added: added.at };
    if (!first && nav.at !== last.nav && elsewhere(nav)) {
      if (!busy) { await leave(); location.href = urlOf(nav); return true; }
      offer("Claude opened another page →", nav);
    } else if (!first && added.at !== last.added && elsewhere(added)) {
      offer("New in " + added.title + " →", added);
    }
    setStatus(...(LISTENER[state.listener] || LISTENER.away));
    return false;
  }

  function ended() { setStatus("away", "Site is offline: start a session to reconnect"); }

  globalThis.MrSite = { follow, ended, make };
  if (!live) { setStatus("away", "Saved copy"); return; }

  function menu(site) {
    const box = make("details", "projects"), list = make("ul");
    box.append(make("summary", "", project || "Modules"), list);
    for (const p of site.projects) {
      const li = make("li"), a = make("a", "", p.name);
      a.href = urlOf({ project: p.name });
      if (p.name === project) a.setAttribute("aria-current", "true");
      if (p.title) a.append(make("small", "", p.title));
      li.append(a);
      list.append(li);
    }
    list.append(make("li", "hint", "To add a module, ask Claude to start one."));
    box.addEventListener("keydown", (e) => { if (e.key === "Escape") { box.open = false; box.firstChild.focus(); } });
    document.addEventListener("click", (e) => { if (!box.contains(e.target)) box.open = false; });
    el("project").replaceWith(box);
  }

  async function start() {
    try {
      const site = await (await fetch("/api/site", { cache: "no-store" })).json();
      menu(site);
      const line = el("continue");
      if (line && site.here.board && site.here.project === project) {
        const a = make("a", "", "Continue: " + site.here.subject + (site.here.section ? ", " + site.here.section : ""));
        a.href = urlOf(site.here);
        line.append(a);
        line.hidden = false;
      }
    } catch (e) { ended(); }
  }
  start();
  if (globalThis.BOARD) return;  // board.js polls for itself

  let version = null;
  async function poll() {
    try {
      const r = await fetch("/api/state?project=" + encodeURIComponent(project), { cache: "no-store" });
      const state = await r.json();
      if (await follow(state, { project, board: "" }, false, async () => {})) return;
      if (version !== null && state.version !== version) { location.reload(); return; }
      version = state.version;
    } catch (e) { ended(); }
    setTimeout(poll, 1000);
  }
  poll();
})();
