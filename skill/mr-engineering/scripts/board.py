#!/usr/bin/env python3
"""The study site: notes and practice questions in a browser tab, linked to the Claude session.

A project is a folder per module (<project>/notes/boards/); the site is the folder that holds them.

Usage (PY = the skill's Python; <project> is a module folder, <folder> is one or the site folder):
  PY board.py resume <folder>                     open the site at the learner's last page, print its context
  PY board.py where  <folder>                     what the learner is looking at now, with its text
  PY board.py open <project> <topic>              start or reuse today's board and move the tab to it
  PY board.py add  <project> <topic> --title T    append a Markdown + LaTeX block read from stdin
  PY board.py text <project> <topic>              a board as text, without its figures
  PY board.py answers <folder> [<topic>]          print submitted answers that still need marking
  PY board.py wait    <folder> [<topic>]          block until there is one, print it, exit
                                                  (--all: every board of the project, or of every project)
  PY board.py mark    <project> <topic> --id ID --of STAMP --verdict V   feedback on stdin
  PY board.py new     <project> [--title T]       start a project, or rename one
  PY board.py subject <project> <topic> <subject> group a board with others on the same subject
  PY board.py serve <site>                        the live server (started by open/resume, not by hand)

Boards live in <project>/notes/boards/: <date>-<topic>.md is the source, the .html next to it opens
offline from disk, and index.html lists every board. The server only listens on 127.0.0.1 and
stops by itself when no tab has asked for anything for a while.

A line `[answer: q1a | Q1(a)]` in a block (id, optional label) becomes an input box, and makes the
board a Questions board; the others are Notes. What the learner types is saved in <board>.answers.json
(written only by the server) and the marking in <board>.marks.json (written only by `mark`), so the
two never overwrite each other.
"""
import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import sys
import threading
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

ASSETS = Path(__file__).resolve().parent.parent / "board-assets"
NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+$")


# ---------------------------------------------------------------- files

def slug(topic: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", topic).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")
    return s[:60].strip("-") or "board"


def board_name(topic: str, day: date) -> str:
    return f"{day.isoformat()}-{slug(topic)}"


def boards_dir(course: Path) -> Path:
    return course / "notes" / "boards"


def set_current(course: Path, name: str) -> None:
    d = boards_dir(course)
    d.mkdir(parents=True, exist_ok=True)
    (d / ".current").write_text(name, encoding="utf-8")


def get_current(course: Path) -> "str | None":
    try:
        name = (boards_dir(course) / ".current").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return name if NAME_RE.match(name) else None


def sync_assets(course: Path) -> None:
    """Copy the skill's board assets into the course, replacing any that differ (skill updated)."""
    dest_root = boards_dir(course) / "assets"
    for src in ASSETS.rglob("*"):
        if not src.is_file():
            continue
        dest = dest_root / src.relative_to(ASSETS)
        if dest.is_file() and dest.read_bytes() == src.read_bytes():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)


def asset_url(name: str) -> str:
    """assets/<name>?v=<content hash>: a changed asset gets a new URL, so a browser never pairs a
    new board with a stylesheet it cached earlier (that left figures uncoloured: dark on dark)."""
    digest = hashlib.sha1((ASSETS / name).read_bytes()).hexdigest()[:10]
    return f"assets/{name}?v={digest}"


def ensure_board(course: Path, topic: str, day: date) -> Path:
    """Today's board file for this topic, created with its heading if new."""
    d = boards_dir(course)
    d.mkdir(parents=True, exist_ok=True)
    md = d / f"{board_name(topic, day)}.md"
    if not md.exists():
        md.write_text(f"# {topic.strip() or 'Board'} — {day.isoformat()}\n", encoding="utf-8")
    return md


def _title(source: str, fallback: str) -> str:
    for line in source.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


# ---------------------------------------------------------------- projects and subjects

def projects(site: Path) -> "dict[str, Path]":
    """Every module folder of the site: a direct subfolder that has boards."""
    out = {}
    for p in sorted(site.iterdir()):
        try:
            if not p.name.startswith(".") and p.name != "api" and boards_dir(p).is_dir():
                out[p.name] = p
        except OSError:
            continue
    return out


def locate(folder: Path) -> "tuple[Path, Path | None]":
    """(site, project) for a folder that is either; project is None for the site folder itself."""
    if not boards_dir(folder).is_dir() and folder.is_dir() and projects(folder):
        return folder, None
    return folder.parent, folder


def board_files(course: Path) -> "list[Path]":
    return [p for p in sorted(boards_dir(course).glob("*.md")) if NAME_RE.match(p.stem)]


def course_of(md: Path) -> Path:
    return md.parents[2]


def project_title(course: Path) -> str:
    return str(_read_json(course / "notes" / "project.json").get("title", ""))


def new_project(course: Path, title: str) -> None:
    boards_dir(course).mkdir(parents=True, exist_ok=True)
    if title:
        _replace(course / "notes" / "project.json", json.dumps({"title": title}, ensure_ascii=False))
    refresh(course)


def clean_title(md: Path, source: str) -> str:
    return re.sub(r"\s+—\s+\d{4}-\d{2}-\d{2}$", "", _title(source, md.stem))


def subject_of(md: Path, source: "str | None" = None) -> str:
    """What ties notes and questions together. Stored per topic, so a later day's board inherits it."""
    known = _read_json(md.parent / "subjects.json").get(md.stem[11:])
    if known:
        return str(known)
    title = clean_title(md, md.read_text(encoding="utf-8") if source is None else source)
    return re.sub(r"\s+(exam\s+|practice\s+)?questions$", "", title, flags=re.I)


def set_subject(course: Path, topic: str, subject: str) -> None:
    path = boards_dir(course) / "subjects.json"
    data = _read_json(path)
    data[slug(topic)] = subject.strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    _replace(path, json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))


def kind(source: str) -> str:
    return "questions" if answer_ids(source) else "notes"


def related(md: Path, subject: str) -> "list[dict]":
    """The other boards on this subject, for the links beside a board."""
    out = []
    for other in reversed(board_files(course_of(md))):
        if other != md:
            source = other.read_text(encoding="utf-8")
            if subject_of(other, source).lower() == subject.lower():
                out.append({"name": other.stem, "title": clean_title(other, source), "kind": kind(source)})
    return out


def counts(md: Path, source: str) -> dict:
    """Progress on a Questions board: total, answered (submitted), waiting to be marked, to redo."""
    both = load_answers(md)
    c = {"total": 0, "answered": 0, "waiting": 0, "redo": 0}
    for qid in answer_ids(source):
        c["total"] += 1
        submitted, m = both["answers"].get(qid, {}).get("submitted"), both["marks"].get(qid, {})
        if submitted:
            c["answered"] += 1
            if m.get("of") != submitted:
                c["waiting"] += 1
            elif m.get("verdict") != "correct":
                c["redo"] += 1
    return c


FIGURE_LINE = re.compile(r'^<(?:svg|img) class="figure"[^>]*?(?:aria-label|alt)="([^"]*)".*$', re.M)


def plain_text(md: Path, section: str = "") -> str:
    """A board (or one of its sections) for Claude to read: figures named, not dumped."""
    source = FIGURE_LINE.sub(r"[figure: \1]", md.read_text(encoding="utf-8"))
    source = re.sub(r'^<div class="answer" data-id="([^"]+)" data-label="([^"]*)"></div>$',
                    lambda m: f"[answer box {m.group(1)}: {html.unescape(m.group(2))}]", source, flags=re.M)
    source = re.sub(r"\n{3,}", "\n\n", re.sub(r"^<!-- \d\d:\d\d -->$", "", source, flags=re.M))
    if section:
        for part in re.split(r"^(?=## )", source, flags=re.M)[1:]:
            if part.splitlines()[0][3:].strip() == section:
                return part.strip()
    return source.strip()


def context(md: Path) -> str:
    """Everything a session needs to pick this board up: said once, so no topic has to be asked for."""
    course, source = course_of(md), md.read_text(encoding="utf-8")
    subject = subject_of(md, source)
    key = course / ".mr-cache" / "keys" / f"{md.stem}.md"
    lines = [f"project: {course}", f"subject: {subject}", f"topic: {md.stem[11:]}  ({kind(source)})",
             f"marking key: {key if key.is_file() else 'none'}"]
    lines += [f"same subject: {r['name'][11:]}  ({r['kind']})" for r in related(md, subject)]
    notes = [p.name for p in sorted((course / "notes").glob("*.md"))]
    lines.append(f"notes folder: {course / 'notes'}  ({', '.join(notes) or 'empty'})")
    return "\n".join(lines) + f"\nboard: {md.stem}"


# ---------------------------------------------------------------- answers

ANSWER_LINE = re.compile(r"^\[answer:\s*([^\]|]*?)\s*(?:\|\s*([^\]]*?)\s*)?\]\s*$", re.M)
ANSWER_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MAX_ANSWER = 64 * 1024  # bytes of one POST
VERDICTS = ("correct", "partial", "incorrect")
_answers_lock = threading.Lock()


def answer_ids(source: str) -> "list[str]":
    return re.findall(r'^<div class="answer" data-id="([^"]+)"', source, re.M)


def answer_boxes(body: str, taken: "list[str]") -> str:
    """Turn `[answer: id | label]` lines into the placeholders board.js makes into input boxes."""
    seen = set(taken)

    def box(m):
        qid, label = m.group(1), m.group(2) or m.group(1)
        if not ANSWER_ID.match(qid):
            raise ValueError(f"answer id {qid!r}: use lower-case letters, digits and hyphens")
        if qid in seen:
            raise ValueError(f"answer id {qid!r} is already used on this board")
        seen.add(qid)
        label = html.escape(label, quote=True).replace("$", "&#36;")
        return f'\n<div class="answer" data-id="{qid}" data-label="{label}"></div>\n'

    return ANSWER_LINE.sub(box, body)


def _side_file(md: Path, kind: str) -> Path:
    return md.with_name(f"{md.stem}.{kind}.json")


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return data if isinstance(data, dict) else {}


def _replace(path: Path, text: str) -> None:
    """Atomic write; the temporary name is unique, as the server and the CLI may both write."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def load_answers(md: Path) -> dict:
    return {"answers": _read_json(_side_file(md, "answers")), "marks": _read_json(_side_file(md, "marks"))}


def answers_version(md: Path) -> str:
    stamps = []
    for kind in ("answers", "marks"):
        try:
            stamps.append(str(_side_file(md, kind).stat().st_mtime_ns))
        except FileNotFoundError:
            stamps.append("0")
    return "-".join(stamps)


def save_answer(md: Path, qid: str, text: str, submit: bool) -> dict:
    """Store what the learner typed. Submitting freezes a copy, so later edits don't change what is marked."""
    if qid not in answer_ids(md.read_text(encoding="utf-8")):
        raise ValueError(f"no answer box {qid!r} on {md.stem}")
    with _answers_lock:
        path = _side_file(md, "answers")
        data = _read_json(path)
        entry = data.setdefault(qid, {})
        now = datetime.now().isoformat()
        entry.update(text=text, saved=now)
        if submit:
            entry.update(submitted=now, submitted_text=text)
        _replace(path, json.dumps(data, ensure_ascii=False, indent=1))
        write_html(md)  # so the copy opened from disk has the answers too
    return entry


def pending(md: Path) -> dict:
    """Submitted answers whose latest submission has not been marked, in board order."""
    both = load_answers(md)
    out = {}
    for qid in answer_ids(md.read_text(encoding="utf-8")):
        a = both["answers"].get(qid, {})
        if a.get("submitted") and both["marks"].get(qid, {}).get("of") != a["submitted"]:
            out[qid] = a
    return out


def mark_answer(md: Path, qid: str, of: str, verdict: str, feedback: str, score: str = "") -> None:
    a = load_answers(md)["answers"].get(qid, {})
    if not a.get("submitted"):
        raise ValueError(f"{qid!r} has not been submitted on {md.stem}")
    if a["submitted"] != of:
        raise ValueError(f"{qid!r} was resubmitted at {a['submitted']}: read it again before marking")
    path = _side_file(md, "marks")
    data = _read_json(path)
    data[qid] = {"of": of, "text": a["submitted_text"], "verdict": verdict, "score": score,
                 "feedback": feedback.strip(), "marked": datetime.now().isoformat()}
    _replace(path, json.dumps(data, ensure_ascii=False, indent=1))
    write_html(md)


def find_board(course: Path, topic: "str | None") -> Path:
    """The newest board on this topic (it may be from an earlier day), or the current board."""
    d = boards_dir(course)
    if topic is None:
        name = get_current(course)
        found = [d / f"{name}.md"] if name and (d / f"{name}.md").is_file() else []
    else:
        found = sorted(p for p in d.glob("*.md") if NAME_RE.match(p.stem) and p.stem[11:] == slug(topic))
    if not found:
        raise ValueError(f"no board for {topic!r}" if topic else "no current board")
    return found[-1]


def pending_text(md: Path) -> str:
    return "\n".join(f"=== id: {qid}   of: {a['submitted']}\n{a['submitted_text']}\n"
                     for qid, a in pending(md).items())


def pending_boards(course: Path) -> "list[Path]":
    """Every board of the course that has answers to mark, oldest board first."""
    return [md for md in board_files(course) if pending(md)]


def report(mds: "list[Path]") -> str:
    return "\n".join(f"{context(md)}\n{pending_text(md) or 'nothing to mark'}" for md in mds)


def write_html(md: Path) -> Path:
    while True:
        version = md.stat().st_mtime_ns
        out = _write_html(md)
        if md.stat().st_mtime_ns == version:  # else a block was added meanwhile: write it again
            return out


def _page(title: str, body: str, scripts: str, cls: str = "", project: str = "", root: str = "") -> str:
    """One quiet header (project, Questions, Notes, session state) around every page."""
    def tab(k):
        here = ' aria-current="page"' if cls == k else ""
        return f'<a class="tab {k}" href="index.html#{k}"{here}>{k.capitalize()}</a>'

    nav = f'<span id="project">{html.escape(project)}</span>{tab("questions")}{tab("notes")}' if project else \
        '<span id="project">Modules</span>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="stylesheet" href="{root}assets/katex.min.css">
<link rel="stylesheet" href="{root}{asset_url("board.css")}">
</head>
<body class="{cls}" data-project="{html.escape(project, quote=True)}">
<header class="bar"><nav aria-label="Site">{nav}</nav><span id="notice"></span><span id="status" role="status"></span></header>
{body}
{scripts}<script src="{root}{asset_url("site.js")}"></script>
</body>
</html>
"""


def _write_html(md: Path) -> Path:
    version = str(md.stat().st_mtime_ns)
    source = md.read_text(encoding="utf-8")
    subject, k, project = subject_of(md, source), kind(source), course_of(md).resolve().name
    data = {"name": md.stem, "version": version, "source": source, "project": project, "kind": k,
            "subject": subject, "related": related(md, subject),
            "answersVersion": answers_version(md), **load_answers(md)}
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = _page(f"{clean_title(md, source)} · {project}", f"""<div class="page">
<nav id="contents" aria-label="On this page"></nav>
<main><article id="board"><noscript><pre>{html.escape(source)}</pre></noscript></article></main>
</div>""", f"""<script>window.BOARD = {payload};</script>
<script src="assets/katex.min.js"></script>
<script src="assets/marked.umd.js"></script>
<script src="{asset_url("board.js")}"></script>
""", k, project)
    out = md.with_suffix(".html")
    _replace(out, page)  # atomic, so a tab never loads half a page
    return out


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def project_page(course: Path) -> str:
    """A module's front page: its questions with progress, its notes by subject."""
    questions, notes, name = [], {}, course.resolve().name
    boards = []
    for md in board_files(course):
        source = md.read_text(encoding="utf-8")
        boards.append((md, source, subject_of(md, source)))
    for md, source, subject in boards:
        href = html.escape(md.stem, quote=True) + ".html"
        if kind(source) == "notes":
            notes.setdefault(subject, []).append(
                f'<li><a href="{href}"><span class="name">{html.escape(clean_title(md, source))}</span>'
                f'<span class="aside">{date.fromisoformat(md.stem[:10]):%d %b}</span></a></li>')
            continue
        c = counts(md, source)
        alone = sum(1 for _, s, other in boards if other == subject and kind(s) == "questions") == 1
        extra = " · ".join(t for t in (f"{c['redo']} to redo" if c["redo"] else "",
                                       f"{c['waiting']} waiting to be marked" if c["waiting"] else "") if t)
        questions.append((subject.lower(), md.stem, f'<li><a href="{href}">'
                          f'<span class="name">{html.escape(subject if alone else clean_title(md, source))}</span>'
                          f'<progress value="{c["answered"]}" max="{c["total"]}" aria-label="answered"></progress>'
                          f'<span class="aside">{c["answered"]} / {c["total"]}</span>'
                          f'<span class="extra">{extra}</span></a></li>'))
    q = "\n".join(row for *_, row in sorted(questions))
    n = "\n".join(f"<h2>{html.escape(sub)}</h2>\n<ul class=\"list\">" + "\n".join(reversed(rows)) + "</ul>"
                  for sub, rows in sorted(notes.items(), key=lambda kv: kv[0].lower()))
    title = project_title(course)
    return _page(name, f"""<main class="home">
<p class="module">{html.escape(title)}</p>
<p id="continue" hidden></p>
<section id="questions"><h1>Questions</h1>
<ul class="list">{q or '<li class="empty">No questions yet. Ask Claude for some on any topic.</li>'}</ul></section>
<section id="notes"><h1>Notes</h1>
{n or '<p class="empty">No notes yet. Ask Claude to explain something and it appears here.</p>'}</section>
</main>""", "", "home", name)


def site_page(site: Path) -> str:
    found = projects(site)
    rows = "\n".join(f'<li><a href="/{quote(name)}/"><span class="name">{html.escape(name)}</span>'
                     f'<span class="extra">{html.escape(project_title(p))}</span></a></li>' for name, p in found.items())
    root = f"/{quote(next(iter(found)))}/" if found else "/"
    return _page("Modules", f'<main class="home"><h1>Modules</h1><ul class="list">{rows}</ul></main>', "", "site", root=root)


def write_index(course: Path) -> Path:
    out = boards_dir(course) / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    _replace(out, project_page(course))
    return out


def refresh(course: Path) -> None:
    """Rewrite every page of a project: links between boards and the page code may have changed."""
    sync_assets(course)
    for md in board_files(course):
        write_html(md)
    write_index(course)


IMAGE_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
               ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


# figure.py draws in these placeholder colours. An inlined SVG gets them swapped for the board's
# CSS variables, so a figure follows the page's light or dark theme instead of sitting in a white box.
THEME = {"ink": ("#010101", "var(--fg)"), "muted": ("#020202", "var(--muted)"),
         "rule": ("#030303", "var(--rule)"), "hot": ("#040404", "var(--hot)"),
         "wave": ("#050505", "var(--accent)")}


def svg_inline(path: Path) -> str:
    """An SVG as one line of inline markup: themed colours, ids made unique, no scripts or `$`."""
    svg = path.read_text(encoding="utf-8")
    svg = re.sub(r"<\?xml.*?\?>|<!DOCTYPE.*?>|<metadata>.*?</metadata>|<!--.*?-->", "", svg, flags=re.S)
    svg = re.sub(r"<script\b.*?</script>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"""\son\w+\s*=\s*("[^"]*"|'[^']*')""", "", svg, flags=re.I)
    uid = "f" + hashlib.sha1(svg.encode("utf-8")).hexdigest()[:8]
    svg = re.sub(r'\bid="([^"]+)"', rf'id="{uid}-\1"', svg)
    svg = re.sub(r"url\(#([^)]+)\)", rf"url(#{uid}-\1)", svg)
    svg = re.sub(r'href="#([^"]+)"', rf'href="#{uid}-\1"', svg)
    for placeholder, var in THEME.values():
        svg = re.sub(placeholder, var, svg, flags=re.I)
    svg = svg.replace("$", "&#36;")  # keep the maths protector off it
    svg = " ".join(svg.split())      # one line, so marked keeps it as a single HTML block
    alt = html.escape(path.stem, quote=True)
    return re.sub(r"<svg\b", f'<svg class="figure" role="img" aria-label="{alt}"', svg, count=1)


def image_tag(path: Path) -> str:
    """A figure as one line of HTML: SVG inlined and themed, other images embedded as a data URI."""
    kind = IMAGE_TYPES.get(path.suffix.lower())
    if kind is None:
        raise ValueError(f"{path.name}: images must be one of {', '.join(sorted(IMAGE_TYPES))}")
    if path.suffix.lower() == ".svg":
        return svg_inline(path)
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    alt = html.escape(path.stem, quote=True)
    return f'<img class="figure" alt="{alt}" src="data:{kind};base64,{data}">'


def add_block(course: Path, topic: str, title: str, body: str, now: datetime,
              images: "list[Path] | None" = None) -> Path:
    figures = [image_tag(p) for p in images or []]
    known = set(board_files(course))
    md = ensure_board(course, topic, now.date())
    text = answer_boxes(body.strip(), answer_ids(md.read_text(encoding="utf-8")))
    if figures and "[figure]" in text.splitlines():  # place the figures inside the text
        joined = "\n\n".join(figures)
        text = re.sub(r"^\[figure\]$", lambda m: f"\n{joined}\n", text, count=1, flags=re.M)
        figures = []
    parts = ([text.strip()] if text.strip() else []) + figures
    with md.open("a", encoding="utf-8") as f:
        f.write(f"\n## {title.strip()}\n<!-- {now:%H:%M} -->\n\n" + "\n\n".join(parts) + "\n")
    set_current(course, md.stem)
    write_site(course.resolve().parent, "added", {"project": course.resolve().name, "board": md.stem,
                                                  "title": clean_title(md, md.read_text(encoding="utf-8"))})
    if md in known:
        sync_assets(course)
        write_html(md)
        write_index(course)
    else:
        refresh(course)  # a new board: the others on its subject link to it
    return md


# ---------------------------------------------------------------- live server

PROTOCOL = 3  # raise when the server's API changes, so an older running server isn't reused
PORT = 8713   # fixed, so the site keeps its address and an open tab recovers after a restart
IDLE_NO_REQUESTS = 12 * 60 * 60  # seconds without any request (no tab open) before the server stops
LISTENING_FOR = 20   # a `wait` renews the listener state every few seconds
MARKING_FOR = 600    # after `wait` hands over a submission


def _site_file(site: Path, name: str) -> Path:
    return site / ".mr-site" / f"{name}.json"


def write_site(site: Path, name: str, data: dict) -> None:
    path = _site_file(site, name)
    path.parent.mkdir(exist_ok=True)
    _replace(path, json.dumps({**data, "at": datetime.now().isoformat()}, ensure_ascii=False))


def read_site(site: Path, name: str) -> dict:
    try:
        return _read_json(_site_file(site, name))
    except (OSError, ValueError):
        return {}


def listener(site: Path) -> str:
    """Whether a session is there to mark: listening, marking or away."""
    data = read_site(site, "listener")
    try:
        age = (datetime.now() - datetime.fromisoformat(data["at"])).total_seconds()
    except (KeyError, ValueError):
        return "away"
    limit = {"listening": LISTENING_FOR, "marking": MARKING_FOR}.get(data.get("state"), 0)
    return data["state"] if age < limit else "away"


def here_board(site: Path) -> "tuple[dict, Path | None]":
    """The page the learner last looked at, if its board still exists."""
    here = read_site(site, "here")
    course, name = projects(site).get(here.get("project", "")), here.get("board", "")
    if course and NAME_RE.match(name) and (boards_dir(course) / f"{name}.md").is_file():
        return here, boards_dir(course) / f"{name}.md"
    return {}, None


def index_version(course: Path) -> str:
    files = [p for p in boards_dir(course).iterdir() if p.suffix in (".md", ".json")]
    return f"{len(files)}-{max((p.stat().st_mtime_ns for p in files), default=0)}"


def make_server(site: Path, port: int = 0):
    """A localhost-only HTTP server for every project's notes/boards plus the /api/ endpoints."""
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    site = site.resolve()

    def board_path(project, name):
        course = projects(site).get(project)
        md = boards_dir(course) / f"{name}.md" if course and NAME_RE.match(name) else None
        return md if md and md.is_file() else None

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):
            self.server.last_request = time.time()
            url = urlsplit(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            project, name = query.get("project", ""), query.get("board", "")
            if url.path == "/api/state":
                self.server.last_poll = time.time()
                md, course = board_path(project, name), projects(site).get(project)
                version = str(md.stat().st_mtime_ns) if md else "0"
                if not name and course:
                    version = index_version(course)
                return self._json({"nav": read_site(site, "nav"), "added": read_site(site, "added"),
                                   "listener": listener(site), "version": version,
                                   "answers": answers_version(md) if md else "0"})
            if url.path == "/api/answers":
                md = board_path(project, name)
                return self._json(load_answers(md) if md else {})
            if url.path == "/api/site":
                here, md = here_board(site)
                if md:
                    here["subject"] = subject_of(md)
                return self._json({"projects": [{"name": n, "title": project_title(p)}
                                                for n, p in projects(site).items()], "here": here})
            if url.path == "/api/ping":
                return self._json({"site": str(site), "protocol": PROTOCOL,
                                   "since_poll": time.time() - self.server.last_poll})
            found = projects(site)
            parts = unquote(url.path).split("/")[1:]
            if parts == [""]:
                return self._redirect(next(iter(found))) if len(found) == 1 else self._html(site_page(site))
            if parts[0] in found and len(parts) == 1:
                return self._redirect(parts[0])
            if parts[0] in found and parts[1:] in ([""], ["index.html"]):
                return self._html(project_page(found[parts[0]]))
            return super().do_GET()

        def translate_path(self, path):
            """/<project>/<file> inside that project's notes/boards; anything else doesn't exist."""
            parts = unquote(urlsplit(path).path).split("/")[1:]
            course = projects(site).get(parts[0])
            if not course or any(not p or p.startswith(".") or re.search(r"[\\:\0]", p) for p in parts):
                return str(site / ".mr-site" / "no-such-file")
            return str(boards_dir(course).joinpath(*parts[1:]))

        def list_directory(self, path):
            self.send_error(404)

        def _redirect(self, project):
            self.send_response(302)
            self.send_header("Location", f"/{quote(project)}/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _html(self, page):
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.server.last_request = time.time()
            self.close_connection = True
            route = urlsplit(self.path).path
            if route not in ("/api/answer", "/api/here"):
                return self._json({"error": "not found"}, 404)
            # Only our own page may write: a JSON body forces other sites into a CORS preflight,
            # which we never grant, and the Host check stops DNS rebinding.
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}") or \
                    self.headers.get_content_type() != "application/json":
                return self._json({"error": "forbidden"}, 403)
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_ANSWER:
                return self._json({"error": "answer too long"}, 413)
            try:
                data = json.loads(self.rfile.read(length))
                md = board_path(data["project"], data["board"])
                if md is None:
                    raise ValueError("no such board")
                fields = ("section", "anchor", "box") if route == "/api/here" else ("id", "text")
                if not all(isinstance(data[f], str) for f in fields):
                    raise ValueError(f"{', '.join(fields)} must be strings")
                if route == "/api/here":
                    write_site(site, "here", {k: data[k][:300] for k in ("project", "board", *fields)})
                    return self._json({})
                entry = save_answer(md, data["id"], data["text"], data.get("submit") is True)
                if data.get("submit") is True:
                    write_index(course_of(md))
            except (ValueError, KeyError, TypeError) as e:
                return self._json({"error": str(e)}, 400)
            return self._json(entry)

        def _json(self, data, status=200):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def end_headers(self):
            # Assets may be cached but must be revalidated (cheap on localhost): an updated skill
            # ships a new board.css, and a stale cached copy would break the figure colours.
            asset = urlsplit(self.path).path.split("/")[2:3] == ["assets"]
            self.send_header("Cache-Control", "no-cache" if asset else "no-store")
            super().end_headers()

        def log_message(self, *args):
            pass

    class Server(ThreadingHTTPServer):
        allow_reuse_address = os.name != "nt"  # on Windows it would let two servers share the port
        daemon_threads = True

    srv = Server(("127.0.0.1", port), Handler)
    srv.last_request = time.time()
    srv.last_poll = 0.0
    return srv


def find_server(site: Path):
    """(port, seconds since a tab last polled) of this site's running server, or None."""
    import urllib.request

    try:
        port = int(read_site(site, "server")["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.5) as r:
            data = json.loads(r.read())
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if data.get("site") != str(site.resolve()) or data.get("protocol") != PROTOCOL:
        return None
    return port, float(data.get("since_poll", 1e9))


def ensure_server(site: Path):
    """Reuse this site's server or start one detached. Returns (port, since_poll, started)."""
    import subprocess

    found = find_server(site)
    if found:
        return found[0], found[1], False
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "serve", str(site)], **kwargs)
    deadline = time.time() + 5
    while time.time() < deadline:
        time.sleep(0.1)
        found = find_server(site)
        if found:
            return found[0], found[1], True
    sys.exit("could not start the site's server; the saved pages still open from disk")


def serve(site: Path) -> None:
    site = site.resolve()
    try:
        srv = make_server(site, PORT)
    except OSError:
        srv = make_server(site)  # the port is taken: another site, or another program
    write_site(site, "server", {"port": srv.server_address[1], "pid": os.getpid()})
    srv.timeout = 1.0
    try:
        while time.time() - srv.last_request < IDLE_NO_REQUESTS:
            srv.handle_request()
    finally:
        srv.server_close()
        if read_site(site, "server").get("pid") == os.getpid():
            _site_file(site, "server").unlink(missing_ok=True)


# ---------------------------------------------------------------- command line

def show_page(course: Path, board: str, anchor: str = "") -> None:
    """Bring the learner's tab to a page: move the open tab, or open one."""
    import webbrowser

    course = course.resolve()
    site = course.parent
    port, since_poll, started = ensure_server(site)
    page = f"{board}.html" if board else ""
    url = f"http://127.0.0.1:{port}/{quote(course.name)}/{page}{'#' + quote(anchor) if anchor else ''}"
    write_site(site, "nav", {"project": course.name, "board": board, "anchor": anchor})
    if started:  # a tab left open from before reconnects by itself within a poll or two
        time.sleep(2.5)
        since_poll = (find_server(site) or (port, 1e9))[1]
    if since_poll > 5:
        webbrowser.open(url)
        print(f"opened {url}")
    else:
        print(f"tab already open, moved to {url}")


def open_board(course: Path, topic: str, resume: bool = False) -> None:
    md = find_board(course, topic) if resume else ensure_board(course, topic, date.today())
    set_current(course, md.stem)
    refresh(course)
    show_page(course, md.stem)
    print(context(md))


def where(folder: Path) -> str:
    """The learner's page: context, the section in view, and what they have typed in it."""
    site, course = locate(folder)
    here, md = here_board(site)
    if md is None:
        return "no page visited yet"
    lines = [context(md), f"last seen: {here['at'][:16]}"]
    if here.get("box"):
        lines.append(f"answer box in use: {here['box']}")
    text = plain_text(md, here.get("section", "")) if here.get("section") else ""
    if text:
        lines.append(f"--- section in view ---\n{text}")
    answers = load_answers(md)
    for qid in re.findall(r"^\[answer box ([^:]+):", text, re.M):
        a, m = answers["answers"].get(qid), answers["marks"].get(qid)
        if a:
            lines.append(f"--- typed in {qid} ({'submitted' if a.get('submitted') else 'not submitted'}) ---\n{a['text']}")
        if m:
            lines.append(f"--- marked {m['verdict']} {m.get('score', '')} ---\n{m['feedback']}")
    return "\n".join(lines)


def resume_site(folder: Path) -> None:
    site, course = locate(folder)
    here, md = here_board(site)
    if course and md and course_of(md) != course:
        here, md = {}, None  # this session is in another module
    found = projects(site)
    course = course or (course_of(md) if md else next(iter(found.values()), None))
    if course is None:
        raise ValueError(f"no projects in {site}")
    for p in {**found, course.name: course}.values():
        refresh(p)
    show_page(course, md.stem if md else "", here.get("anchor", ""))
    print(f"site: {site}\nprojects: {', '.join(projects(site))}")
    print(where(folder) if md else f"project: {course}\nno page visited yet in this project")
    waiting = [b for p in projects(site).values() for b in pending_boards(p)]
    if waiting:
        print(f"\n=== waiting to be marked ===\n{report(waiting)}")


def wait_for(site: Path, find, timeout: float) -> "list[Path]":
    """Poll until `find()` returns boards to mark, telling the page that a session is listening."""
    deadline, renewed = time.time() + timeout, 0.0
    try:
        while not (found := find()) and time.time() < deadline:
            if time.time() - renewed > LISTENING_FOR / 4:
                write_site(site, "listener", {"state": "listening"})
                renewed = time.time()
            time.sleep(1)
    except BaseException:
        write_site(site, "listener", {"state": "away"})
        raise
    write_site(site, "listener", {"state": "marking" if found else "away"})
    return found


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("open", "add"):
        p = sub.add_parser(name)
        p.add_argument("course", type=Path)
        p.add_argument("topic")
        p.add_argument("--subject", help="group it with other boards on this subject")
        if name == "open":
            p.add_argument("--resume", action="store_true",
                           help="reopen the newest board on this topic instead of starting today's")
        if name == "add":
            p.add_argument("--title", required=True)
            p.add_argument("--image", type=Path, action="append", default=[], metavar="FILE",
                           help="embed an SVG/PNG/JPG figure after the text (repeatable)")
    for name in ("answers", "wait"):
        p = sub.add_parser(name)
        p.add_argument("course", type=Path)
        p.add_argument("topic", nargs="?")
        p.add_argument("--all", action="store_true", help="every board of the project (or of every project)")
        if name == "wait":
            p.add_argument("--timeout", type=float, default=3 * 3600, help="seconds (default 3 hours)")
    p = sub.add_parser("mark")
    p.add_argument("course", type=Path)
    p.add_argument("topic")
    p.add_argument("--id", required=True)
    p.add_argument("--of", required=True, metavar="STAMP", help="the submission time `answers` printed")
    p.add_argument("--verdict", required=True, choices=VERDICTS)
    p.add_argument("--score", default="", help="e.g. 4/5")
    for name in ("serve", "resume", "where"):
        sub.add_parser(name).add_argument("course", type=Path)
    p = sub.add_parser("text")
    p.add_argument("course", type=Path)
    p.add_argument("topic")
    p = sub.add_parser("new")
    p.add_argument("course", type=Path)
    p.add_argument("--title", default="", help="the module's full name")
    p = sub.add_parser("subject")
    p.add_argument("course", type=Path)
    p.add_argument("topic")
    p.add_argument("subject")
    args = ap.parse_args()
    course = args.course.expanduser().resolve()

    try:
        run(args, course)
    except ValueError as e:
        sys.exit(str(e))


def run(args, course: Path) -> None:
    if args.cmd in ("open", "add") and args.subject:
        set_subject(course, args.topic, args.subject)
    if args.cmd == "open":
        open_board(course, args.topic, args.resume)
    elif args.cmd == "resume":
        resume_site(course)
    elif args.cmd == "where":
        print(where(course))
    elif args.cmd == "text":
        print(plain_text(find_board(course, args.topic)))
    elif args.cmd == "new":
        new_project(course, args.title)
        print(f"project ready: {course}")
    elif args.cmd == "subject":
        find_board(course, args.topic)
        set_subject(course, args.topic, args.subject)
        refresh(course)
        print(f"{slug(args.topic)}: {args.subject}")
    elif args.cmd == "add":
        body = "" if args.image and sys.stdin.isatty() else sys.stdin.buffer.read().decode("utf-8")
        if not body.strip() and not args.image:
            sys.exit("nothing on stdin: pass the block's Markdown + LaTeX on stdin, or --image FILE")
        for p in args.image:
            if not p.expanduser().is_file():
                sys.exit(f"no such image: {p}")
        md = add_block(course, args.topic, args.title, body, datetime.now(),
                       images=[p.expanduser() for p in args.image])
        print(f"added to {md.with_suffix('.html').name}")
    elif args.cmd == "mark":
        md = find_board(course, args.topic)
        mark_answer(md, args.id, args.of, args.verdict, sys.stdin.buffer.read().decode("utf-8"), args.score)
        write_index(course)
        print(f"marked {args.id} on {md.stem}")
    elif args.cmd in ("answers", "wait"):
        site, only = locate(course)
        if args.all or only is None:
            def find():
                return [md for p in ([only] if only else projects(site).values()) for md in pending_boards(p)]
        else:
            md = find_board(course, args.topic)

            def find():
                return [md] if pending(md) else []
        found = wait_for(site, find, args.timeout) if args.cmd == "wait" else find()
        print(report(found) if found else "nothing to mark")
    else:
        serve(course)


if __name__ == "__main__":
    main()
