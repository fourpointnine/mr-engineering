// Tests for the live-follow behaviour of board-assets/board.js: a tab follows the session to a
// new board, but browsing an older board must not snap back to the current one.
// Run: node tests/test_board_follow.mjs
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const A = new URL("../skill/mr-engineering/board-assets/", import.meta.url);
const katex = require(new URL("katex.min.js", A).pathname);
const marked = require(new URL("marked.umd.js", A).pathname);
const code = readFileSync(new URL("board.js", A), "utf-8");

// Load board.js as a live page showing `name`, with the server reporting `server.current`.
function page(name, server) {
  const el = () => ({ innerHTML: "", textContent: "", className: "", children: [],
    querySelectorAll: () => [], appendChild(c) { this.children.push(c); } });
  const status = el();
  const timers = [];
  const location = { protocol: "http:", href: name + ".html" };
  const ctx = {
    katex, marked, location, URLSearchParams,
    BOARD: { name, version: "1", source: "# t" },
    document: { getElementById: (id) => (id === "status" ? status : el()), createElement: () => el() },
    fetch: async (url) => ({
      json: async () => ({ current: server.current, version: "1" }),
      text: async () => "# t",
    }),
    setTimeout: (fn) => timers.push(fn),
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(code, ctx);
  const tick = async () => { const fn = timers.shift(); assert.ok(fn, "poll stopped"); await fn(); };
  return { location, status, tick };
}

const tests = {
  async "browsing an older board does not snap back to the current one"() {
    const server = { current: "2026-12-06-today" };
    const p = page("2026-12-05-yesterday", server);
    for (let i = 0; i < 3; i++) await p.tick();
    assert.equal(p.location.href, "2026-12-05-yesterday.html");
    assert.equal(p.status.children[0].href, "2026-12-06-today.html"); // a way back to the live board
  },
  async "the current board follows the session to a new board"() {
    const server = { current: "2026-12-06-a" };
    const p = page("2026-12-06-a", server);
    await p.tick();
    assert.equal(p.status.className, "live");
    server.current = "2026-12-06-b";
    await p.tick();
    assert.equal(p.location.href, "2026-12-06-b.html");
  },
  async "an older board still follows when the session moves on"() {
    const server = { current: "2026-12-06-a" };
    const p = page("2026-12-05-old", server);
    await p.tick();
    server.current = "2026-12-06-b";
    await p.tick();
    assert.equal(p.location.href, "2026-12-06-b.html");
  },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try { await fn(); console.log("ok  ", name); }
  catch (e) { failed++; console.log("FAIL", name, "\n     ", e.message); }
}
process.exit(failed ? 1 : 0);
