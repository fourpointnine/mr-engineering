// Tests for board-assets/board.js: LaTeX must survive Markdown parsing.
// Run: node tests/test_board_js.mjs
import { createRequire } from "node:module";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const A = "../skill/mr-engineering/board-assets/";
globalThis.katex = require(A + "katex.min.js");
globalThis.marked = require(A + "marked.umd.js");
require(A + "board.js");
const { render, protectMath } = globalThis.MrBoard;

const count = (s, sub) => s.split(sub).length - 1;
const tests = {
  "inline and display maths both typeset, no emphasis leak"() {
    const html = render("$a_1 * b_2$ and $$\\frac{1}{2}$$ and *c*");
    assert.equal(count(html, 'class="katex"'), 2);
    assert.equal(count(html, 'class="katex-display"'), 1);
    assert.equal(count(html, "<em>"), 1); // only the real *c*
  },
  "multi-line display maths"() {
    const html = render("Then\n\n$$\n\\int_0^{\\pi} V_m \\sin\\omega t \\, d(\\omega t)\n$$\n");
    assert.equal(count(html, 'class="katex-display"'), 1);
    assert.ok(!html.includes("katex-error"));
  },
  "prices are not maths"() {
    const html = render("costs $5 and $6 today");
    assert.equal(count(html, 'class="katex"'), 0);
    assert.ok(html.includes("$5 and $6"));
  },
  "escaped dollar is literal"() {
    const html = render("a \\$3 fee");
    assert.ok(html.includes("$3"));
    assert.ok(!html.includes("\\$"));
  },
  "backslashes and underscores reach KaTeX untouched"() {
    const { maths } = protectMath("x $\\alpha_{1}\\\\\\beta$ y");
    assert.deepEqual(maths, [{ tex: "\\alpha_{1}\\\\\\beta", display: false }]);
  },
  "embedded image passes through next to maths"() {
    const img = '<img alt="buck" style="max-width:100%" src="data:image/svg+xml;base64,PHN2Zy8+">';
    const html = render("Buck, $v_L = V_{in} - V_{out}$:\n\n" + img + "\n");
    assert.equal(count(html, "<img "), 1);
    assert.equal(count(html, "&lt;img"), 0);
    assert.equal(count(html, 'class="katex"'), 1);
  },
  "inline SVG figure passes through as markup"() {
    const svg = '<svg class="figure" role="img" aria-label="buck" viewBox="0 0 4 4"> <g style="fill: var(--fg)"><path d="M 0 0 L 4 4"/></g> </svg>';
    const html = render("Text $x_1$\n\n" + svg + "\n\nMore *text*.");
    assert.equal(count(html, '<svg class="figure"'), 1);
    assert.equal(count(html, "&lt;svg"), 0);
    assert.equal(count(html, "<em>"), 1);
  },
  "bad LaTeX does not throw"() {
    const html = render("$\\frac{1}{$");
    assert.ok(html.length > 0);
  },
  "maths inside code is left alone"() {
    const html = render("use `$x$` literally");
    assert.equal(count(html, 'class="katex"'), 0);
    assert.ok(html.includes("<code>$x$</code>"));
  },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { failed++; console.log("FAIL " + name + "\n     " + e.message); }
}
console.log(failed ? `${failed} failed` : "all passed");
process.exit(failed ? 1 : 0);
