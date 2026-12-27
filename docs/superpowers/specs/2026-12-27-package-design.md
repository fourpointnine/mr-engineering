# Moving to another PC: design

Approved in conversation, 2026-12-27.

**Why.** Start on another PC without losing anything. `git clone` brings only the tool; courses are
deliberately kept out of git.

**Goals**
- One command writes one file; one command on the new PC restores it and installs the skill.
- The tutor does both itself when asked. The new PC needs only Python 3.10+ and Claude Code.
- Nothing already on the target PC is overwritten unless the learner says so.

**Not goals.** Two-way sync, merging edits made on two PCs, encryption, past Claude conversations.

**Approaches.** (1) *Chosen:* a zip Python can run (`.pyz`): it carries its own importer. (2) A plain
zip: misses Claude's memory and leaves setup to the learner. (3) A private git repo or cloud sync:
suits using two PCs at once, but is not a single file.

**Contents**
- `files/`: the study folder. Left out: `.venv`, `__pycache__`, `.mr-cache/pages` (re-rendered on
  demand), `.mr-site/server.json` and `listener.json` (this PC's processes), `.claude/worktrees`,
  earlier packages.
- `files/.git/`: a fresh single-branch clone when the folder is a git repo, so other branches,
  worktrees and any password in the remote URL stay behind. Uncommitted work travels as files.
- `memory/`: Claude's memory for the folder and its modules, placed under the new path's name.
- `tool/`: the skill, agent and installer, so it works whether or not the study folder is the repo.
- `manifest.json`: checksum, mtime and mode of each file. The original mtimes keep `sync.py` fast.

**Import.** Verify every checksum, then compare with what is there, and only then write. Identical
files are skipped, so it can be re-run. Any differing file stops it with a list; `--overwrite`
replaces them. An existing `.git` is always kept. The skill is installed if missing.

**Windows.** `sync.py` keyed documents by the system's path style, so digests could be lost in a move.
It now always uses forward slashes.
