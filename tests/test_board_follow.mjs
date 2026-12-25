// Tests for how a tab follows the session: it moves only when the session opens a page, never on
// load, never while an answer is being typed, and additions elsewhere are only offered as a link.
// Run: node tests/test_board_follow.mjs
import { readFileSync } from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";

const A = new URL("../skill/mr-engineering/board-assets/", import.meta.url);
const code = readFileSync(new URL("site.js", A), "utf-8");

// Load site.js on a live board page; `at` is what the server would report.
function page() {
  const el = () => ({ textContent: "", className: "", children: [], append() {}, addEventListener() {},
    replaceWith() {}, setAttribute() {}, replaceChildren(...c) { this.children = c; } });
  const byId = { status: el(), notice: el(), project: el() };
  const location = { protocol: "http:", href: "start" };
  const ctx = {
    location, BOARD: { name: "a" }, setTimeout() {}, console,
    document: { getElementById: (id) => byId[id] || null, createElement: () => el(), addEventListener() {},
      body: { dataset: { project: "eee5013" } } },
    fetch: async () => ({ json: async () => ({ projects: [], here: {} }) }),
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(code, ctx);
  let saved = 0;
  const here = { project: "eee5013", board: "a" };
  const follow = (state, typing) => ctx.MrSite.follow({ listener: "listening", ...state }, here, typing, async () => { saved++; });
  return { location, follow, status: byId.status, notice: byId.notice, saved: () => saved };
}

const nav = (board, at, project = "eee5013") => ({ nav: { project, board, at } });

const tests = {
  async "opening a page does not snap back to where the session was"() {
    const p = page();
    for (let i = 0; i < 3; i++) assert.equal(await p.follow(nav("b", "1")), false);
    assert.equal(p.location.href, "start");
    assert.equal(p.status.className, "listening");
  },
  async "the tab follows when the session opens a page, saving drafts first"() {
    const p = page();
    await p.follow(nav("a", "1"));
    assert.equal(await p.follow(nav("b", "2")), true);
    assert.equal(p.location.href, "/eee5013/b.html");
    assert.equal(p.saved(), 1);
  },
  async "it follows into another project"() {
    const p = page();
    await p.follow(nav("a", "1"));
    await p.follow(nav("a", "2", "eee 5014"));
    assert.equal(p.location.href, "/eee%205014/a.html");
  },
  async "typing holds the page and leaves a link"() {
    const p = page();
    await p.follow(nav("a", "1"));
    assert.equal(await p.follow(nav("b", "2"), true), false);
    assert.equal(p.location.href, "start");
    assert.equal(p.notice.children[0].href, "/eee5013/b.html");
  },
  async "something added elsewhere is offered, not opened"() {
    const p = page();
    await p.follow({ added: { project: "eee5013", board: "a", title: "A", at: "1" } });
    await p.follow({ added: { project: "eee5013", board: "n", title: "Notes", at: "2" } });
    assert.equal(p.location.href, "start");
    assert.equal(p.notice.children[0].href, "/eee5013/n.html");
  },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try { await fn(); console.log("ok  ", name); }
  catch (e) { failed++; console.log("FAIL", name, "\n     ", e.message); }
}
process.exit(failed ? 1 : 0);
