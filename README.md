# Mr Engineering

A Socratic engineering and maths tutor for [Claude Code](https://claude.com/claude-code). It teaches from
**your own course material** (lecture notes, tutorial sheets, textbooks), checks every result it
gives you with real maths software, marks your working rather than just your answer, and keeps track
of what you need to review. It's built to stay cheap. A small, fast model (Claude Haiku) reads your
documents once and keeps the summaries, so the main tutor never wastes context re-reading PDFs.

It covers engineering and engineering maths: calculus, linear algebra, ODEs, Laplace and Fourier,
circuits, power electronics, signals, control, statics, dynamics, thermodynamics, fluids and materials.

## How a session goes

1. **Warm-up.** It asks one quick question on a topic you're due to review (spaced repetition).
2. **Prerequisite check.** Instead of asking "do you know RMS?", it asks you to *work one out*,
   then fills only the gap it finds.
3. **Teaching.** Intuition first (the physical picture), then the formal maths with every step and
   the rule it uses, then a worked example with sanity checks: units and limiting cases.
4. **Verification.** Every non-trivial result is checked with SymPy, NumPy or SciPy before you see it.
   Waveforms and graphs are plotted for real.
5. **Practice.** It sets you 1–2 problems, ideally from your own tutorial sheets, and waits.
6. **Marking.** You get a verdict, your *first* error quoted and named (sign, units, concept…),
   one thing you did well, and what to do next. When you're stuck, hints come in steps.
   It doesn't hand over a full solution until you ask after trying.
7. **The study site.** The terminal can't show real equations, so a small local site opens beside it.
   Each module has two tabs: **Questions**, with boxes you type answers into and your progress, and
   **Notes**, where explanations appear typeset with circuits and simulated waveforms. Notes and
   questions on the same subject link to each other. The page you have open *is* the context: Claude
   knows which question you're on, marks what you submit there, and a new session picks up at the page
   you left. The header shows whether a session is listening. Without one you can still read and
   answer, and it is marked next time. Everything is saved in `notes/boards/` and opens offline too.
   **Several modules:** keep each in its own folder side by side (`eee5013/`, `eee5014/`) and switch
   with the menu at the top left. Ask Claude to start a new one.
8. **Notes.** It writes LaTeX notes per topic into `notes/` (they render in VS Code, Obsidian, GitHub…)
   and keeps `notes/_progress.md` with your confidence and review dates.

## Requirements

- [Claude Code](https://claude.com/claude-code), with a Claude subscription or an API key
- Python 3.10 or newer (`python --version`; on Windows, `py --version`)
- git, to download and update this repo

No other system packages are needed. PDF handling and the maths libraries are installed
automatically into a private environment.

## Install

```bash
git clone <this-repo-url> mr-engineering
cd mr-engineering
python install.py          # Windows: py install.py
```

This copies the skill to `~/.claude/skills/mr-engineering/` and the document-reader agent to
`~/.claude/agents/course-reader.md`. It then sets up the skill's Python environment (SymPy, NumPy,
SciPy, Matplotlib, Schemdraw, pypdfium2), which takes a minute or two the first time. Restart Claude Code afterwards.

## Use

Put each course's documents in its own folder (subfolders are fine):

```
my-studies/
  signals-201/
    lecture-notes.pdf
    tutorials/sheet-1.pdf
    tutorials/sheet-2.pdf
```

Then:

```bash
cd my-studies/signals-201
claude
```

and type `/mr-engineering`, or just ask, e.g. *"teach me convolution"*, *"quiz me on tutorial sheet 2"*
or *"mark my answer to Q3"*. Sending a photo of handwritten working is fine too.

The first time, it reads your documents with Claude Haiku. That takes a few seconds per document and
happens once.

### What it creates in your course folder

| Path | What it is | Keep? |
|---|---|---|
| `notes/<topic>.md` | your LaTeX notes, plus `notes/figures/` | yes, they're yours |
| `notes/_progress.md` | topics, confidence, review dates, misconceptions | yes |
| `notes/boards/` | the site's pages (`<date>-<topic>.html` + `.md` source), your answers and marks (`.json`); `index.html` is the front page | yes, open them any time |
| `.mr-cache/digests/` | Haiku's summary of each document | yes, they cost a little to regenerate |
| `.mr-cache/text/`, `pages/`, `manifest.json`, `INDEX.md` | extracted text, page images, change tracking | rebuilt automatically, safe to delete |

Adding, changing, renaming or deleting documents is handled automatically. Every session starts by
checking file fingerprints, which takes milliseconds. Only new or changed documents are read again,
and summaries of deleted documents are removed.

## Moving to another PC

Ask Claude to *"export my courses"*, or run it yourself on the folder that holds your modules:

```bash
python skill/mr-engineering/scripts/package.py export path/to/my-studies
```

That writes one file, `mr-engineering-<date>.pyz`, beside the folder. Copy it to the other PC, install Python 3.10+
and Claude Code there, and run:

```bash
python mr-engineering-<date>.pyz      # Windows: py mr-engineering-<date>.pyz
```

It restores your documents, notes, progress, boards, answers, marks, digests and Claude's memory into a folder with
the original name (`--to FOLDER` to choose another), then installs the skill. Files are checked before anything is
written. If a different version of a file is already there it stops and lists them; `--overwrite` replaces them.

- Not included: past Claude conversations, page images and the Python environment (both rebuilt automatically).
- The file is **not encrypted** and holds your course documents and work. Move it by USB stick or private storage.
- Importing runs the installer inside the file, so only import packages you made yourself.

## Updating and uninstalling

```bash
git pull && python install.py      # update
python install.py --uninstall      # remove the skill, agent and environment (your course folders are left alone)
```

To edit the skill yourself, install with `python install.py --link`. Your installed copy then links to
this repo, so edits take effect straight away. On Windows that needs Developer Mode for symlinks;
without it the installer falls back to copying.

## Good to know

- **Privacy.** Your files stay on your machine, but whatever Claude reads (documents, your working) is
  sent to Anthropic to be processed, like any Claude Code session. Don't add documents your
  institution forbids sharing with AI tools.
- **Academic integrity.** It's designed to make *you* do the thinking. Check your course's rules
  before using any AI tool on assessed work.
- **Copyright.** Course PDFs and their summaries usually belong to your lecturer or university.
  Don't publish them, for example in a public git repo.
- **The site's server** listens only on your own machine (`127.0.0.1`, normally port 8713) and stops by
  itself 12 hours after the last tab closes. It starts again with your next session. The folder above
  your modules gets a small `.mr-site/` folder that remembers your last page.
- **Scanned PDFs** without a text layer give little text. The reader can still look at the pages as
  images, but PDFs with selectable text work much better.
- **"Agent type 'course-reader' not found"** means Claude Code was already running when you installed.
  Restart it.

## How it keeps costs down

| Step | Who does it | How often |
|---|---|---|
| Detect changed documents | `sync.py` (size + mtime, BLAKE2b hash only when they differ) | every session, ~30 ms |
| Extract text | `sync.py` (pypdfium2) | once per document version |
| Summarise each document (formulas, notation, every problem in full, figure descriptions) | `course-reader` on Claude Haiku | once per document version |
| Look up a detail not in the summary | `course-reader` on Claude Haiku | only when needed |
| Teach, verify, mark | your main Claude model, reading only the index and the relevant summary | — |

## Layout of this repo

```
install.py                       installer / updater / uninstaller
skill/mr-engineering/SKILL.md    the tutor's instructions
skill/mr-engineering/scripts/    sync.py (document cache), render.py (page → PNG for figures),
                                 board.py (the study site: pages, answers, localhost server),
                                 figure.py (theme-aware circuit diagrams and waveform plots),
                                 package.py (export and import a study folder as one file)
skill/mr-engineering/board-assets/  page code (site.js, board.js, board.css) + vendored KaTeX and marked (MIT, see LICENSES.md)
tests/                           python3 -m unittest discover -s tests ; node tests/test_board_js.mjs ; node tests/test_board_follow.mjs
agents/course-reader.md          the Haiku document reader
```

## License

MIT. See [LICENSE](LICENSE).
