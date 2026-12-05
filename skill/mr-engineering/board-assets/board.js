// mr-engineering maths board: renders Markdown + LaTeX with marked and KaTeX.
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
  const status = document.getElementById("status");

  function show(source, scroll) {
    out.innerHTML = render(source);
    const blocks = out.querySelectorAll("h2");
    if (scroll && blocks.length) blocks[blocks.length - 1].scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function setStatus(text, cls) {
    if (!status) return;
    status.textContent = text;
    status.className = cls;
  }

  show(board.source, live);
  if (!live) { setStatus("saved board", "saved"); return; }

  async function poll() {
    try {
      const r = await fetch("/api/state?board=" + encodeURIComponent(board.name), { cache: "no-store" });
      const state = await r.json();
      setStatus("live", "live");
      if (state.current && state.current !== board.name) {
        location.href = encodeURIComponent(state.current) + ".html";
        return;
      }
      if (state.version !== board.version) {
        const md = await fetch(encodeURIComponent(board.name) + ".md", { cache: "no-store" });
        board.source = await md.text();
        board.version = state.version;
        show(board.source, true);
      }
    } catch (e) {
      setStatus("session ended: this is the saved board", "saved");
    }
    setTimeout(poll, 1000);
  }
  setTimeout(poll, 1000);
})();
