#!/usr/bin/env python3
"""The maths board: typeset maths in a browser tab beside the terminal, saved per session.

Usage (PY = the skill's Python):
  PY board.py open <course> <topic>               start or reuse today's board, open the tab once
  PY board.py add  <course> <topic> --title T     append a Markdown + LaTeX block read from stdin
  PY board.py serve <course>                      the live server (started by `open`, not by hand)

Boards live in <course>/notes/boards/: <date>-<topic>.md is the source, the .html next to it opens
offline from disk, and index.html lists every board. The server only listens on 127.0.0.1 and
stops by itself when no tab has asked for anything for a while.
"""
import argparse
import html
import json
import re
import shutil
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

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


def write_html(md: Path) -> Path:
    source = md.read_text(encoding="utf-8")
    data = {"name": md.stem, "version": str(md.stat().st_mtime_ns), "source": source}
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(_title(source, md.stem))
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="assets/katex.min.css">
<link rel="stylesheet" href="assets/board.css">
</head>
<body>
<header class="bar"><a href="index.html">All boards</a><span id="status"></span></header>
<main><article id="board"><noscript><pre>{html.escape(source)}</pre></noscript></article></main>
<script>window.BOARD = {payload};</script>
<script src="assets/katex.min.js"></script>
<script src="assets/marked.umd.js"></script>
<script src="assets/board.js"></script>
</body>
</html>
"""
    out = md.with_suffix(".html")
    tmp = out.with_suffix(".html.tmp")
    tmp.write_text(page, encoding="utf-8")
    tmp.replace(out)  # atomic, so a tab never loads half a page
    return out


def write_index(course: Path) -> Path:
    d = boards_dir(course)
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for md in sorted(d.glob("*.md"), key=lambda p: (p.stem[:10], p.stat().st_mtime), reverse=True):
        if not NAME_RE.match(md.stem):
            continue
        source = md.read_text(encoding="utf-8")
        n = sum(1 for line in source.splitlines() if line.startswith("## "))
        rows.append(
            f'<li><a href="{html.escape(md.stem)}.html">{html.escape(_title(source, md.stem))}</a>'
            f"<span>{n} block{'s' if n != 1 else ''}</span></li>"
        )
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Boards — {html.escape(course.resolve().name)}</title>
<link rel="stylesheet" href="assets/board.css">
</head>
<body>
<main><article id="board"><h1>Boards — {html.escape(course.resolve().name)}</h1>
<ul class="boards">
{chr(10).join(rows) or "<li>No boards yet.</li>"}
</ul></article></main>
</body>
</html>
"""
    out = d / "index.html"
    out.write_text(page, encoding="utf-8")
    return out


def add_block(course: Path, topic: str, title: str, body: str, now: datetime) -> Path:
    md = ensure_board(course, topic, now.date())
    with md.open("a", encoding="utf-8") as f:
        f.write(f"\n## {title.strip()}\n<!-- {now:%H:%M} -->\n\n{body.strip()}\n")
    set_current(course, md.stem)
    sync_assets(course)
    write_html(md)
    write_index(course)
    return md
