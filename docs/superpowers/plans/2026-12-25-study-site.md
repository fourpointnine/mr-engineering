# Study site: implementation plan

**Goal:** turn the per-course board into a small site: projects, Questions and Notes, session resume.
**Spec:** `docs/superpowers/specs/2026-12-25-study-site-design.md`. **Run natively in one session.**

**Constraints:** standard library only; 127.0.0.1 only; writes need a JSON body and our own Host;
only `notes/boards` is served; saved pages open from disk; existing answers, marks and URLs of board
files are unchanged; commit only when the learner asks.

**Review focus** (each has a test): marking key or dotfile requested over HTTP; a project with a space
in its name; typing when the session opens another page; the last page's board was deleted; the port
is taken.

- [x] **1. Files and context** (`board.py`): `locate(folder)`, `projects(site)`, `kind`, `subject_of`,
  `set_subject`, `counts`, `related`, `context`, `plain_text`.
- [x] **2. Pages** (`board.py`): `project_page(course)`, `site_page(site)`, header and body class on boards.
- [x] **3. Server** (`board.py`): one per site, `/<project>/...`, `/api/state|answers|site|ping`,
  `POST /api/answer|here`, fixed port, `listener`, `nav`, `added`.
- [x] **4. Commands:** `resume`, `where`, `text`, `new`, `subject`; `--all` on the site folder.
- [x] **5. Page code** (`site.js`, `board.js`, `board.css`): project menu, listener state, contents list,
  cards, last page, moves only on `open`.
- [x] **6. Migrate** eee5013, docs (`SKILL.md`, `README.md`), browser check.
