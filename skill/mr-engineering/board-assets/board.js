// mr-engineering study site, one board: renders Markdown + LaTeX with marked and KaTeX.
// Opened from disk it is a static page; served by board.py it follows the session live.
(function () {
  "use strict";

  // Code spans/blocks (kept as they are), an escaped dollar (left for marked), display maths,
  // inline maths. Inline follows pandoc's rule: no space just inside the dollars and no digit
  // right after the closing one, so "$5 and $6" stays text.
  const TOKENS = /(```[\s\S]*?```|`[^`\n]*`)|\\\$|\$\$([\s\S]+?)\$\$|\$(?=\S)((?:\\.|[^$\\\n])+?)(?<=\S)\$(?!\d)/g;
  const SLOT = /MRBMATH(\d+)Z/g;

  function protectMath(md) {
    const maths = [];
    const text = md.replace(TOKENS, (m, code, display, inline) => {
      if (code !== undefined || (display === undefined && inline === undefined)) return m;
      maths.push({ tex: display !== undefined ? display.trim() : inline, display: display !== undefined });
      return "MRBMATH" + (maths.length - 1) + "Z";
    });
    return { text, maths };
  }

  function render(md) {
    const { text, maths } = protectMath(md);
    const html = marked.parse(text, { gfm: true });
    return html.replace(SLOT, (m, i) => {
      const { tex, display } = maths[Number(i)];
      return katex.renderToString(tex, { displayMode: display, throwOnError: false });
    });
  }

  globalThis.MrBoard = { protectMath, render };

  if (typeof document === "undefined" || !globalThis.BOARD) return;

  const board = globalThis.BOARD;
  const live = location.protocol.startsWith("http");
  const out = document.getElementById("board");
  const contents = document.getElementById("contents");

  // ---- answer boxes: saved as the learner types, frozen for marking on Submit

  const VERDICT = { correct: "✓ Correct", partial: "~ Partly right", incorrect: "✗ Not yet" };
  let answers = board.answers || {};
  let marks = board.marks || {};
  const drafts = {};  // id -> text typed but not saved yet
  const timers = {};
  const boxes = {};   // id -> its elements

  function make(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  const clock = (iso) => (iso || "").slice(11, 16);

  function stateText(id) {
    const a = answers[id] || {}, m = marks[id];
    if (id in drafts) return "typing…";
    if (!a.text && !a.submitted) return "";
    if (!a.submitted) return "saved " + clock(a.saved) + ", not submitted";
    if (a.text !== a.submitted_text) return "changes saved, not submitted";
    if (!m || m.of !== a.submitted) return "submitted " + clock(a.submitted) + ", waiting to be marked";
    return "marked " + clock(m.marked);
  }

  // ---- sections: each "## " block becomes one, listed beside the board with its state

  const STATES = { fresh: ["○", "not started"], started: ["–", "started"], waiting: ["…", "waiting to be marked"],
                   redo: ["↻", "to redo"], right: ["✓", "right"] };
  let sections = [];  // { el, title, ids, link, sign }

  function answerState(id) {
    const a = answers[id] || {}, m = marks[id];
    if (!a.submitted) return a.text || id in drafts ? "started" : "fresh";
    if (!m || m.of !== a.submitted) return "waiting";
    return m.verdict === "correct" ? "right" : "redo";
  }

  function sectionState(ids) {
    const all = ids.map(answerState);
    if (all.includes("waiting")) return "waiting";
    if (all.includes("redo")) return "redo";
    if (all.every((x) => x === all[0])) return all[0];
    return "started";
  }

  function refreshContents() {
    for (const s of sections) {
      if (!s.ids.length || !s.sign) continue;
      const state = sectionState(s.ids);
      s.sign.className = "sign " + state;
      s.sign.textContent = STATES[state][0];
      s.sign.setAttribute("aria-label", STATES[state][1]);
      s.sign.title = STATES[state][1];
    }
  }

  function titleOf(h2) {
    const copy = h2.cloneNode(true);
    copy.querySelectorAll(".katex-mathml").forEach((e) => e.remove());
    return copy.textContent.trim();
  }

  function layout() {
    const used = {};
    sections = [];
    const sources = [...board.source.matchAll(/^## (.*)$/gm)].map((m) => m[1].trim());
    out.querySelectorAll(":scope > h2").forEach((h2, i) => {
      const el = make("section", "block"), title = titleOf(h2);
      let anchor = "s-" + (title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "part");
      used[anchor] = (used[anchor] || 0) + 1;
      if (used[anchor] > 1) anchor += "-" + used[anchor];
      el.id = anchor;
      h2.before(el);
      let node = h2;
      do { const next = node.nextSibling; el.append(node); node = next; }
      while (node && node.nodeName !== "H2");
      const ids = [...el.querySelectorAll(".answer")].map((a) => a.dataset.id);
      sections.push({ el, title, source: sources[i] || title, ids });
    });
    if (!contents) return;
    const list = make("ol");
    for (const s of sections) {
      const li = make("li"), a = make("a");
      a.href = "#" + s.el.id;
      if (board.kind === "questions") {
        s.sign = make("span", "sign");
        if (s.ids.length) s.sign.setAttribute("role", "img");
        a.append(s.sign);
      }
      a.append(make("span", "", s.title));
      s.link = a;
      li.append(a);
      list.append(li);
    }
    const box = make("details"), others = make("div", "related");
    box.open = globalThis.matchMedia("(min-width: 64rem)").matches;
    box.append(make("summary", "", "On this page"), list);
    for (const [kind, heading] of [["questions", "Questions on this"], ["notes", "Notes on this"]]) {
      const found = (board.related || []).filter((r) => r.kind === kind);
      if (!found.length) continue;
      others.append(make("h2", kind, heading));
      for (const r of found) {
        const a = make("a", "", r.title);
        a.href = encodeURIComponent(r.name) + ".html";
        others.append(a);
      }
    }
    contents.replaceChildren(box, others);
    refreshContents();
    follow();
  }

  // ---- tell the session what is on screen, so it knows the context without being told

  let current = null, box = "", sent = "", timer;

  function follow() {
    let now = sections[0];
    for (const s of sections) if (s.el.getBoundingClientRect().top < 160) now = s;
    if (now && now !== current) {
      if (current && !now.ids.includes(box)) box = "";
      sections.forEach((s) => s.link && s.link.removeAttribute("aria-current"));
      if (now.link) now.link.setAttribute("aria-current", "true");
      current = now;
    }
    clearTimeout(timer);
    if (live) timer = setTimeout(here, 700);
  }

  function here(again) {
    if (document.visibilityState !== "visible") return;
    const body = JSON.stringify({ project: board.project, board: board.name, box,
      section: current ? current.source : "", anchor: current ? current.el.id : "" });
    if (body === sent && again !== true) return;
    sent = body;
    fetch("/api/here", { method: "POST", headers: { "Content-Type": "application/json" }, body })
      .catch(() => { sent = ""; });
  }

  function refresh(id) {
    refreshContents();
    const b = boxes[id], a = answers[id] || {}, m = marks[id];
    if (!b) return;
    if (!(id in drafts) && b.input.value !== (a.text || "")) b.input.value = a.text || "";
    b.state.textContent = stateText(id);
    b.mark.className = "mark" + (m ? " " + m.verdict : "");
    b.mark.hidden = !m;
    if (!m) return;
    b.mark.innerHTML = render(m.feedback || "");
    const old = m.text !== (id in drafts ? drafts[id] : a.text) ? " (for your earlier answer)" : "";
    b.mark.prepend(make("strong", "", VERDICT[m.verdict] + (m.score ? " · " + m.score : "") + old));
  }

  async function save(id, submit, leaving) {
    clearTimeout(timers[id]);
    const text = id in drafts ? drafts[id] : (answers[id] || {}).text || "";
    try {
      const r = await fetch("/api/answer", { method: "POST", keepalive: !!leaving,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project: board.project, board: board.name, id, text, submit: !!submit }) });
      const entry = await r.json();
      if (!r.ok) throw new Error(entry.error);
      const known = answers[id] || {};
      if (!known.saved || entry.saved >= known.saved) answers[id] = entry;
      if (drafts[id] === text) delete drafts[id];
      refresh(id);
    } catch (e) {
      if (boxes[id]) boxes[id].state.textContent = "NOT saved (" + e.message + "). Keep this tab open.";
    }
  }

  function mountAnswers() {
    for (const id of Object.keys(boxes)) delete boxes[id];
    for (const el of out.querySelectorAll(".answer")) {
      const id = el.dataset.id;
      const label = make("label", "", "Your answer: " + el.dataset.label);
      const input = make("textarea");
      const row = make("div", "row"), button = make("button", "", "Submit for marking");
      const state = make("span"), mark = make("div", "mark");
      input.id = "answer-" + id;
      label.htmlFor = input.id;
      input.rows = 6;
      input.maxLength = 10000;
      input.value = id in drafts ? drafts[id] : (answers[id] || {}).text || "";
      input.readOnly = !live;
      button.type = "button";
      button.hidden = !live;
      state.setAttribute("role", "status");
      input.addEventListener("input", () => {
        drafts[id] = input.value;
        clearTimeout(timers[id]);
        timers[id] = setTimeout(() => save(id), 800);
        refresh(id);
      });
      input.addEventListener("focus", () => { box = id; follow(); });
      button.addEventListener("click", () => {
        if (input.value.trim()) save(id, true);
        else state.textContent = "write something first";
      });
      row.append(button, state);
      el.append(label, input, row, mark);
      boxes[id] = { input, state, mark };
      refresh(id);
    }
  }

  const typingIn = () => Object.keys(boxes).find((id) => boxes[id].input === document.activeElement);
  const saveDrafts = (leaving) => Promise.all(Object.keys(drafts).map((id) => save(id, false, leaving)));
  if (live && globalThis.addEventListener) globalThis.addEventListener("pagehide", () => saveDrafts(true));

  function show(source, scroll) {
    const id = typingIn();
    const at = id && [boxes[id].input.selectionStart, boxes[id].input.selectionEnd];
    // the heading carries the day it was made, which the Notes list already shows
    out.innerHTML = render(source.replace(/^(# .*) — \d{4}-\d\d-\d\d$/m, "$1"));
    current = null;
    layout();
    mountAnswers();
    if (id && boxes[id]) {  // the learner is mid-answer: give the cursor back, don't scroll away
      boxes[id].input.focus({ preventScroll: true });
      boxes[id].input.setSelectionRange(at[0], at[1]);
      return;
    }
    const last = sections[sections.length - 1];
    if (scroll && last) last.el.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  show(board.source, false);
  const target = globalThis.location.hash && document.getElementById(location.hash.slice(1));
  if (target) target.scrollIntoView();
  if (globalThis.addEventListener) globalThis.addEventListener("scroll", follow, { passive: true });
  if (!live) return;
  document.addEventListener("visibilitychange", () => here(true));

  const query = "project=" + encodeURIComponent(board.project) + "&board=" + encodeURIComponent(board.name);
  board.page = { project: board.project, board: board.name };

  async function poll() {
    try {
      const r = await fetch("/api/state?" + query, { cache: "no-store" });
      const state = await r.json();
      if (await MrSite.follow(state, board.page, typingIn(), saveDrafts)) return;
      if (state.version !== board.version) {
        const md = await fetch(encodeURIComponent(board.name) + ".md", { cache: "no-store" });
        board.source = await md.text();
        board.version = state.version;
        show(board.source, board.kind === "notes");  // new questions wait below; new notes are being taught
      }
      if (state.answers && state.answers !== board.answersVersion) {
        const r = await fetch("/api/answers?" + query, { cache: "no-store" });
        ({ answers, marks } = await r.json());
        board.answersVersion = state.answers;
        Object.keys(boxes).forEach(refresh);
      }
    } catch (e) {
      MrSite.ended();
    }
    setTimeout(poll, 1000);
  }
  setTimeout(poll, 1000);
})();
