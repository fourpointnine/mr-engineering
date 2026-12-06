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
import base64
import hashlib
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
<link rel="stylesheet" href="{asset_url("board.css")}">
</head>
<body>
<header class="bar"><a href="index.html">All boards</a><span id="status"></span></header>
<main><article id="board"><noscript><pre>{html.escape(source)}</pre></noscript></article></main>
<script>window.BOARD = {payload};</script>
<script src="assets/katex.min.js"></script>
<script src="assets/marked.umd.js"></script>
<script src="{asset_url("board.js")}"></script>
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
<link rel="stylesheet" href="{asset_url("board.css")}">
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
    parts = [body.strip()] if body.strip() else []
    parts += [image_tag(p) for p in images or []]
    md = ensure_board(course, topic, now.date())
    with md.open("a", encoding="utf-8") as f:
        f.write(f"\n## {title.strip()}\n<!-- {now:%H:%M} -->\n\n" + "\n\n".join(parts) + "\n")
    set_current(course, md.stem)
    sync_assets(course)
    write_html(md)
    write_index(course)
    return md


# ---------------------------------------------------------------- live server

IDLE_NO_REQUESTS = 10 * 60      # seconds without any request (no tab open) before the server stops
IDLE_NO_CHANGES = 6 * 60 * 60   # seconds without a board change before it stops anyway


def _server_file(course: Path) -> Path:
    return course / ".mr-cache" / "board-server.json"


def make_server(course: Path, port: int = 0):
    """A localhost-only HTTP server for <course>/notes/boards plus /api/state and /api/ping."""
    import time
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlsplit

    course = course.resolve()
    root = boards_dir(course)
    root.mkdir(parents=True, exist_ok=True)

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):
            self.server.last_request = time.time()
            url = urlsplit(self.path)
            if url.path == "/api/state":
                self.server.last_poll = time.time()
                name = parse_qs(url.query).get("board", [""])[0]
                md = root / f"{name}.md"
                version = str(md.stat().st_mtime_ns) if NAME_RE.match(name) and md.is_file() else "0"
                return self._json({"current": get_current(course), "version": version})
            if url.path == "/api/ping":
                return self._json({"course": str(course), "since_poll": time.time() - self.server.last_poll})
            if url.path == "/":
                current = get_current(course)
                self.send_response(302)
                self.send_header("Location", f"/{current}.html" if current else "/index.html")
                self.end_headers()
                return
            return super().do_GET()

        def _json(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def end_headers(self):
            # Assets may be cached but must be revalidated (cheap on localhost): an updated skill
            # ships a new board.css, and a stale cached copy would break the figure colours.
            self.send_header("Cache-Control", "no-cache" if self.path.startswith("/assets/") else "no-store")
            super().end_headers()

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(root)))
    srv.daemon_threads = True
    srv.last_request = time.time()
    srv.last_poll = 0.0
    return srv


def find_server(course: Path):
    """(port, seconds since a tab last polled) of this course's running server, or None."""
    import urllib.request

    try:
        port = int(json.loads(_server_file(course).read_text(encoding="utf-8"))["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.5) as r:
            data = json.loads(r.read())
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if data.get("course") != str(course.resolve()):
        return None
    return port, float(data.get("since_poll", 1e9))


def ensure_server(course: Path):
    """Reuse this course's server or start one detached. Returns (port, since_poll, started)."""
    import os
    import subprocess
    import time

    found = find_server(course)
    if found:
        return found[0], found[1], False
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "serve", str(course)], **kwargs)
    deadline = time.time() + 5
    while time.time() < deadline:
        time.sleep(0.1)
        found = find_server(course)
        if found:
            return found[0], found[1], True
    sys.exit("could not start the board server; the saved board still opens from disk")


def serve(course: Path) -> None:
    import os
    import time

    course = course.resolve()
    srv = make_server(course)
    port = srv.server_address[1]
    info = _server_file(course)
    info.parent.mkdir(parents=True, exist_ok=True)
    info.write_text(json.dumps({"port": port, "pid": os.getpid(), "course": str(course)}), encoding="utf-8")
    srv.timeout = 1.0
    try:
        while True:
            srv.handle_request()
            now = time.time()
            mds = list(boards_dir(course).glob("*.md"))
            last_change = max((p.stat().st_mtime for p in mds), default=now)
            if now - srv.last_request > IDLE_NO_REQUESTS or now - last_change > IDLE_NO_CHANGES:
                break
    finally:
        srv.server_close()
        try:
            if json.loads(info.read_text(encoding="utf-8")).get("pid") == os.getpid():
                info.unlink()
        except (OSError, ValueError):
            pass


# ---------------------------------------------------------------- command line

def open_board(course: Path, topic: str) -> None:
    import webbrowser

    md = ensure_board(course, topic, date.today())
    set_current(course, md.stem)
    sync_assets(course)
    write_html(md)
    write_index(course)
    port, since_poll, started = ensure_server(course)
    url = f"http://127.0.0.1:{port}/{md.stem}.html"
    if started or since_poll > 5:  # no tab is following the session yet
        webbrowser.open(url)
        print(f"opened {url}")
    else:
        print(f"tab already open, switched to {url}")
    print(f"saved board: {md.with_suffix('.html')}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("open", "add"):
        p = sub.add_parser(name)
        p.add_argument("course", type=Path)
        p.add_argument("topic")
        if name == "add":
            p.add_argument("--title", required=True)
            p.add_argument("--image", type=Path, action="append", default=[], metavar="FILE",
                           help="embed an SVG/PNG/JPG figure after the text (repeatable)")
    sub.add_parser("serve").add_argument("course", type=Path)
    args = ap.parse_args()
    course = args.course.expanduser().resolve()

    if args.cmd == "open":
        open_board(course, args.topic)
    elif args.cmd == "add":
        body = "" if args.image and sys.stdin.isatty() else sys.stdin.buffer.read().decode("utf-8")
        if not body.strip() and not args.image:
            sys.exit("nothing on stdin: pass the block's Markdown + LaTeX on stdin, or --image FILE")
        for p in args.image:
            if not p.expanduser().is_file():
                sys.exit(f"no such image: {p}")
        try:
            md = add_block(course, args.topic, args.title, body, datetime.now(),
                           images=[p.expanduser() for p in args.image])
        except ValueError as e:
            sys.exit(str(e))
        print(f"added to {md.with_suffix('.html').name}")
    else:
        serve(course)


if __name__ == "__main__":
    main()
