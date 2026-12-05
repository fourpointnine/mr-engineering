# Maths Board Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A live, self-updating maths board in the browser for mr-engineering sessions, saved per session as offline-openable HTML in the course folder.

**Architecture:** `board.py` (stdlib) appends Markdown+LaTeX blocks to `<course>/notes/boards/<date>-<slug>.md` and regenerates a small `.html` that embeds the source as JSON and renders it client-side with vendored marked + KaTeX (`assets/board.js`). A localhost server serves the folder plus `/api/state`; pages served over http poll it and re-render, pages opened from disk are static.

**Tech Stack:** Python 3.10+ stdlib (`http.server`, `json`, `subprocess`, `webbrowser`), KaTeX 0.16.x, marked 15.x, unittest, node (dev-only test of `board.js` maths protection).

**Spec:** `docs/superpowers/specs/2026-12-05-math-board-design.md`

## Global Constraints

- Python 3.10+, stdlib only in `board.py`; Windows, macOS, Linux.
- Offline at runtime; libraries vendored in `skill/mr-engineering/board-assets/`.
- Server binds `127.0.0.1` only.
- Boards live in `<course>/notes/boards/`; board name `YYYY-MM-DD-<kebab-slug>`.
- `.gitignore` is an allow-list: new top-level folders (`tests/`) must be allowed.

## Review Focus

1. LaTeX containing `_`, `*`, `\\`, `{}` must survive Markdown parsing. Test: node test of `protectMath`/`render` in Task 1.
2. Block text containing `</script>` must not break the page. Test: `test_html_escapes_script_close` in Task 2.
3. Topics with spaces, capitals, unicode, slashes must give a safe filename. Test: `test_slug` in Task 2.
4. Stale server file (dead process, or another course's server on that port) must not be reused. Test: `test_find_server_rejects_other_course` in Task 3.
5. Request paths like `/../x` must not escape `notes/boards/`. Test: `test_no_path_traversal` in Task 3.

---

### Task 1: Vendored libraries and the client page

**Files:**
- Create: `skill/mr-engineering/board-assets/{katex.min.js,katex.min.css,fonts/*.woff2,marked.min.js,board.js,board.css,LICENSES.md}`
- Create: `tests/test_board_js.mjs`

**Interfaces:**
- Produces: `board.js` reads global `window.BOARD = {name: str, source: str}`; exports (for node, via `globalThis.MrBoard`) `protectMath(md) -> {text, maths: [{tex, display}]}` and `render(md) -> html`. In the browser it renders `BOARD.source` into `#board`, scrolls to the last `h2`, and if `location.protocol` starts with `http` polls `/api/state?board=<name>` every 1000 ms: response `{current: str, version: int}`; if `current != name` navigate to `current + ".html"`; if `version` changed, fetch `<name>.md` and re-render.

- [ ] Step 1: Download katex and marked with `npm pack` into the job tmp dir, copy only the min files and woff2 fonts; write LICENSES.md (MIT notices).
- [ ] Step 2: Write `tests/test_board_js.mjs`: `render("$a_1 * b_2$ and $$\\frac{1}{2}$$")` contains two `class="katex"` and no `<em>`; `$5 and $6` (unpaired-looking prices with digits) still handled without throwing; `\\$` renders a literal `$`.
- [ ] Step 3: Run `node tests/test_board_js.mjs` → fails (no board.js).
- [ ] Step 4: Implement `board.js` (math placeholders swapped out before `marked.parse`, back in after, `katex.renderToString(tex, {displayMode, throwOnError:false})`) and `board.css` (readable, `prefers-color-scheme` dark, `@media print`).
- [ ] Step 5: Run node test → PASS. Commit.

### Task 2: Board files (`board.py` core)

**Files:**
- Create: `skill/mr-engineering/scripts/board.py`
- Create: `tests/test_board.py`; Modify `.gitignore` (`!/tests/`)

**Interfaces:**
- Produces: `slug(topic: str) -> str`; `board_name(topic: str, day: date) -> str`; `boards_dir(course: Path) -> Path`; `add_block(course: Path, topic: str, title: str, body: str, now: datetime) -> Path` (creates `.md` with `# <Topic> — <YYYY-MM-DD>` header if missing, appends `## <title>\n<!-- HH:MM -->\n\n<body>`, then calls `write_html` and `write_index`); `write_html(md_path: Path) -> Path`; `write_index(course: Path) -> Path`; `sync_assets(course: Path) -> None` (copies files whose bytes differ); `set_current(course, name)`, `get_current(course) -> str | None` (file `notes/boards/.current`).

- [ ] Step 1: Tests: `test_slug` ("Controlled Rectifiers" → `controlled-rectifiers`; "Laplace / ODEs" → `laplace-odes`; "Fourier é" → `fourier-e`; "" → `board`); `test_add_creates_and_appends` (two adds, same day, same topic → one `.md` with two `## ` blocks); `test_html_embeds_source` (LaTeX `\frac{a_1}{2}` round-trips via JSON in html); `test_html_escapes_script_close`; `test_index_newest_first`; `test_assets_synced`.
- [ ] Step 2: Run `python3 -m unittest tests.test_board -v` → fails.
- [ ] Step 3: Implement. HTML embeds `json.dumps(...)` with `</` → `<\/`, links `assets/` relatively.
- [ ] Step 4: Run → PASS. Commit.

### Task 3: Server and CLI

**Files:** Modify `skill/mr-engineering/scripts/board.py`, `tests/test_board.py`

**Interfaces:**
- Produces: `make_server(course: Path, port: int = 0) -> ThreadingHTTPServer` serving `notes/boards/`, plus `/api/state?board=` → `{current, version}` (version = md `st_mtime_ns`, 0 if missing) and `/api/ping` → `{course: str(resolved), since_poll: float}`; `find_server(course) -> int | None` (reads `<course>/.mr-cache/board-server.json` `{port, course}`, confirms via ping that course matches); `ensure_server(course) -> (port, started: bool)` (spawns `board.py serve` detached, waits ≤5 s). Serve idles out after 10 min without requests or 6 h without a board change.
- CLI: `open <course> <topic>`, `add <course> <topic> --title T` (body from stdin, UTF-8), `serve <course>`. `open` sets current, syncs assets, writes index, ensures the server, opens the browser only if the server was started or `since_poll > 5`; prints URL and file path.

- [ ] Step 1: Tests: `test_state_reports_version_change`; `test_no_path_traversal`; `test_find_server_rejects_other_course`; `test_binds_localhost`.
- [ ] Step 2: Run → fail. Step 3: implement. Step 4: run → PASS.
- [ ] Step 5: Manual: `board.py open` on a temp course, add blocks, check page in a headless fetch. Commit.

### Task 4: Skill, README

**Files:** Modify `skill/mr-engineering/SKILL.md` (setup step, "Maths output" section, examples in teaching loop to Unicode), `README.md` (board section, files table, layout line), `install.py` verification list unchanged.

- [ ] Step 1: Edit; reinstall check `python3 install.py --help` untouched; `git diff` review. Commit.
