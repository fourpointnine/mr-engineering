# Maths board for mr-engineering: design

## Intent

Claude Code's terminal does not render LaTeX, so during a tutoring session hints, worked steps and
marking appear as raw `$\tfrac{1}{2}(1-\cos 2x)$`. The learner needs maths of every size (a symbol
up to a page of derivation) to read properly while they are learning, without the tool getting in
the way. Each session's board should also be kept, so it can be opened and re-read later.

## Goals

- Typeset maths, from a single symbol to multi-line derivations, matrices and Laplace work, visible
  live while the session runs.
- Hands-off: at most one browser tab opened automatically per session; the learner never runs a
  command, refreshes, or scrolls to find the new bit.
- Every session's board saved in the course folder and openable later by double-click, offline,
  with no server running.
- An index of past boards, so they can be found again.

## Non-goals

- Rendering maths inside the terminal itself.
- Editing on the board, or the learner writing their working on it. They still answer in the terminal.
- Replacing `notes/<topic>.md`. Notes stay as they are (LaTeX in Markdown, rendered by editors).
- Publishing boards anywhere online.

## Anti-goals (failure even if it "works")

- Anything the learner has to babysit: re-running a server, reloading the page, re-opening a tab
  every reply.
- A saved board that only works with internet access or with the server running.
- Every reply pushed to the board, so the board becomes a noisy transcript and the terminal is
  empty. The terminal stays the conversation.

## Approaches considered

1. **Live board in the browser + Unicode in the terminal (chosen).** A local page shows the maths
   typeset and updates itself; the terminal keeps the dialogue with short expressions in readable
   Unicode. Costs a browser tab and ~100–200 lines of new code. Only option that is hands-off and
   handles every size.
2. **Editor Markdown preview** (`notes/_board.md` open in VS Code/Obsidian preview). No new code, but
   depends on the learner's editor being open and the preview doesn't reliably follow the newest
   content.
3. Rejected: Claude artifacts (a publish and reload per update, too slow for back-and-forth) and
   terminal image protocols (Claude Code's interface won't reliably show them).

The learner picked 1.

## Design

### What the learner sees

- At session start the skill opens a browser tab with today's board. Over a session it fills with
  short titled blocks ("Step 3: apply sin² identity", "Your working, line 4", "Problem 2"), newest
  at the bottom, auto-scrolled into view. A small header shows the course, topic and date.
- In the terminal, Claude writes short expressions inline as Unicode (`V_m sin ωt`, `sin²x`,
  `½(1 − cos 2x)`, `∫₀^π`) and sends anything bigger to the board, saying so in a short pointer:
  "→ board: Step 3".

### Files (all in the course folder, so they're the learner's and private)

```
<course>/notes/boards/
  index.html                    list of all boards, newest first (regenerated on each write)
  2026-12-05-controlled-rectifiers.md     source: the blocks, in Markdown + LaTeX
  2026-12-05-controlled-rectifiers.html   the board: self-rendering, opens offline from disk
  assets/                       KaTeX (+ fonts) and a Markdown renderer, copied once per course
```

- The `.md` is the source of truth. It's readable and greppable, and it renders in editors too.
- The `.html` is regenerated from the `.md` on every write. It embeds the Markdown source and
  renders it in the browser with the vendored libraries via relative paths to `assets/`. Opened
  from disk (`file://`) it is a static, complete page. Served over `http://localhost` it also
  polls for changes and re-renders, scrolling to the newest block.
- One board per session per topic. A second session on the same topic on the same day appends to
  that day's board, not a new file. Switching topic mid-session starts a new board, opened
  in the same tab (the server serves whichever board is current).

### The script: `skill/mr-engineering/scripts/board.py` (stdlib only)

- `board.py open <course> <topic>`: creates or reuses today's board, copies `assets/` if they
  are missing, regenerates `index.html`, ensures the local server is running (starts it detached if
  not, reusing it if it is), and opens the browser tab once. Prints the URL and file path.
- `board.py add <course> <topic> --title "<title>"`: reads a Markdown + LaTeX block from stdin,
  appends it to the `.md` with a timestamp, and regenerates the `.html` and `index.html`.
- `board.py serve <course>`: the server, bound to `127.0.0.1` only. It serves `notes/boards/` plus
  a tiny version endpoint the page polls (about 1 s). It exits by itself after a long idle period,
  so nothing is left running for days.

### Vendored libraries

KaTeX (with its auto-render extension and fonts) and a small Markdown renderer, both MIT, are
committed into `skill/mr-engineering/board-assets/`, so installs work offline and nothing is
fetched at runtime. `install.py` already copies the whole skill folder, so it needs no change
beyond checking the assets arrive.

### Skill changes (`SKILL.md`)

- Setup: run `board.py open` once the topic is known.
- A new "Maths output" rule: Unicode inline in the terminal for short expressions; anything with
  stacked fractions, integrals with limits, sums, matrices, multi-line working or more than a
  short expression goes on the board via `board.py add`, with a one-line pointer in the terminal.
  Worked examples, derivations and grading's "first error" line (quoting the learner's working
  typeset) are the typical board items.
- Update the existing LaTeX examples in the teaching loop to follow the rule.
- Notes guidance unchanged.

### Repo housekeeping

- `.gitignore` is an allow-list. Add `!/docs/` so this spec can be committed.
- README: a short "The board" section, plus the `notes/boards/` row in the files table.

## Constraints

- Works on Windows, macOS and Linux (same as `install.py`); no system packages; Python 3.10+.
- Offline at runtime.
- Server only on localhost.

## Left to the builder

- Port choice and how a running server is detected (e.g. a pid/port file in `.mr-cache/`).
- Keeping LaTeX intact through the Markdown renderer (protect `$…$`/`$$…$$` before Markdown
  parsing, or use a KaTeX-aware extension). Underscores and backslashes are the known trap.
- Page styling: readable, light/dark following the system, print-friendly.
- Idle-shutdown timing.
- Tests for `board.py` (append, regenerate, index, LaTeX survives a round-trip).
