# Study site: design

Approved in conversation, 2026-12-25. Extends the maths board (`2026-12-05-math-board-design.md`).

**Why.** A Claude session and the page the learner has open are one thing: whatever they are looking
at or answering is the context Claude studies, explains and marks in. That has to survive closing the
session, and it has to work for more than one module.

**Goals**
- Questions and Notes are separate, selectable and look different. Kind is automatic: a board with
  answer boxes is Questions, any other is Notes.
- Projects: one folder per module. Boards, answers, marks, keys and progress never mix.
- A new session reopens the site at the learner's last page, and every submission reaches Claude with
  its project, subject, marking key, related notes and progress file.
- Quiet UI: one header line, one slim contents list, the content.

**Not goals.** Marking without a session; accounts; access from other machines; a web framework.

**Approaches.** (1) *Chosen:* extend the board server: keeps every answer and mark, still opens
offline, no new dependencies. (2) Static pages: cannot save answers. (3) A web framework: more to
install and maintain for no gain on a local single-user site.

**Design**
- *Site folder* = the folder that holds the project folders. A project is a direct subfolder with
  `notes/boards/`. Private site state lives in `<site>/.mr-site/`: `server.json`, `here.json` (last
  page), `nav.json` (where the session last sent the tab), `listener.json` (is Claude listening).
- *One server per site*, 127.0.0.1 only, on a fixed port (8713; any free one if taken). URLs:
  `/<project>/` and `/<project>/<board>.html`. Only `notes/boards` is served, so marking keys in
  `.mr-cache` stay unreachable. Relative links keep the saved files working from disk.
- *Subjects* tie notes to questions ("Op-amps"). Stored per topic in `notes/boards/subjects.json`,
  default: the topic without "exam questions".
- *Project page:* Questions tab (subject, progress bar, n / total, how many to redo) and Notes tab
  (grouped by subject), plus "Continue" with the last page.
- *Board page:* contents list with a state per section, question sections as cards, links to the same
  subject's other boards.
- *The tab moves only when the session runs `open`.* `add` to another page shows a link instead, so
  marking or explaining never pulls the learner off a question.
- *Commands:* `resume`, `where`, `new`, `subject`; `answers`/`wait --all` accept the site folder and
  print the context for each board. `wait` keeps the listener state fresh.
