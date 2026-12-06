"""Tests for skill/mr-engineering/scripts/board.py. Run: python3 -m unittest discover -s tests -v"""
import json
import re
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skill" / "mr-engineering" / "scripts"))
import board  # noqa: E402

NOW = datetime(2026, 12, 5, 14, 32)


def embedded(html: str) -> dict:
    m = re.search(r"window\.BOARD = (.*?);</script>", html, re.S)
    return json.loads(m.group(1))


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.course = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_slug(self):
        self.assertEqual(board.slug("Controlled Rectifiers"), "controlled-rectifiers")
        self.assertEqual(board.slug("Laplace / ODEs"), "laplace-odes")
        self.assertEqual(board.slug("Fourier é"), "fourier-e")
        self.assertEqual(board.slug("  ../.. "), "board")
        self.assertEqual(board.slug(""), "board")
        self.assertEqual(board.board_name("RMS", date(2026, 12, 5)), "2026-12-05-rms")

    def test_add_creates_and_appends(self):
        md = board.add_block(self.course, "Controlled Rectifiers", "Step 1", "$x$", NOW)
        md2 = board.add_block(self.course, "controlled rectifiers", "Step 2", "$y$", NOW)
        self.assertEqual(md, md2)
        self.assertEqual(md, self.course / "notes" / "boards" / "2026-12-05-controlled-rectifiers.md")
        text = md.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Controlled Rectifiers — 2026-12-05\n"))
        self.assertEqual(text.count("\n## "), 2)
        self.assertIn("## Step 1\n<!-- 14:32 -->\n\n$x$\n", text)
        self.assertEqual(board.get_current(self.course), "2026-12-05-controlled-rectifiers")

    def test_html_embeds_source(self):
        tex = r"$$V_{rms} = \frac{V_m}{\sqrt{2}}\sqrt{1 - \frac{\alpha}{\pi}}$$"
        md = board.add_block(self.course, "RMS", "Result", tex, NOW)
        html = md.with_suffix(".html").read_text(encoding="utf-8")
        data = embedded(html)
        self.assertIn(tex, data["source"])
        self.assertEqual(data["name"], "2026-12-05-rms")
        self.assertEqual(data["version"], str(md.stat().st_mtime_ns))
        self.assertIn('href="assets/katex.min.css"', html)
        self.assertIn(f'src="{board.asset_url("board.js")}"', html)
        self.assertIn(f'href="{board.asset_url("board.css")}"', html)

    def test_asset_url_changes_with_content(self):
        # A browser that cached an older board.css must not reuse it with a newer board
        # (the stale copy lacked --hot and left figures dark on dark).
        url = board.asset_url("board.css")
        self.assertRegex(url, r"^assets/board\.css\?v=[0-9a-f]{10}$")
        self.assertEqual(url, board.asset_url("board.css"))
        self.assertNotEqual(url.split("?v=")[1], board.asset_url("board.js").split("?v=")[1])

    SVG = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="4pt" height="4pt">
 <metadata>made with $tool$</metadata>
 <defs><path id="glyph-V" d="M 0 0"/><clipPath id="clip1"><rect width="4"/></clipPath></defs>

 <g style="fill: #010101; stroke: #040404" onclick="alert(1)"><use xlink:href="#glyph-V"/></g>
 <path clip-path="url(#clip1)" style="stroke: #050505"/>
 <script>alert(1)</script>
</svg>
"""

    def test_svg_is_inlined_and_themed(self):
        svg = self.course / "buck on.svg"
        svg.write_text(self.SVG, encoding="utf-8")
        tag = board.image_tag(svg)
        self.assertTrue(tag.startswith('<svg class="figure" role="img" aria-label="buck on" '))
        self.assertNotIn("\n", tag)  # one line, so marked keeps it as a single HTML block
        self.assertNotIn("$", tag)   # nothing the maths protector could grab
        for gone in ("<?xml", "<!DOCTYPE", "<metadata", "<script", "onclick"):
            self.assertNotIn(gone, tag)
        # placeholder colours become the board's theme variables
        self.assertIn("fill: var(--fg); stroke: var(--hot)", tag)
        self.assertIn("stroke: var(--accent)", tag)
        # ids and their references get the same per-figure prefix, so two figures can't clash
        prefix = re.search(r'id="(f[0-9a-f]{8})-glyph-V"', tag).group(1)
        self.assertIn(f'xlink:href="#{prefix}-glyph-V"', tag)
        self.assertIn(f'url(#{prefix}-clip1)', tag)

    def test_image_tag_png_and_unknown_type(self):
        png = self.course / "w.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        tag = board.image_tag(png)
        self.assertTrue(tag.startswith('<img class="figure" alt="w" '))
        self.assertIn('src="data:image/png;base64,', tag)
        bad = self.course / "w.pdf"
        bad.write_bytes(b"%PDF")
        with self.assertRaises(ValueError):
            board.image_tag(bad)

    def test_add_block_with_images(self):
        svg = self.course / "fig.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        md = board.add_block(self.course, "Choppers", "Buck", "Text first.", NOW, images=[svg])
        text = md.read_text(encoding="utf-8")
        self.assertIn('Text first.\n\n<svg class="figure" ', text)
        md = board.add_block(self.course, "Choppers", "Only a figure", "", NOW, images=[svg])
        self.assertIn("## Only a figure\n<!-- 14:32 -->\n\n<svg ", md.read_text(encoding="utf-8"))

    def test_html_escapes_script_close(self):
        md = board.add_block(self.course, "T", "Odd", "text </script><script>alert(1)</script>", NOW)
        html = md.with_suffix(".html").read_text(encoding="utf-8")
        self.assertEqual(html.count("</script>"), 4)  # BOARD + three library tags, none from content
        self.assertIn("</script><script>alert(1)", embedded(html)["source"])

    def test_index_newest_first(self):
        board.add_block(self.course, "Old topic", "a", "x", datetime(2026, 11, 1, 9, 0))
        board.add_block(self.course, "New topic", "a", "x", NOW)
        board.add_block(self.course, "New topic", "b", "y", NOW)
        index = (self.course / "notes" / "boards" / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index("2026-12-05-new-topic.html"), index.index("2026-11-01-old-topic.html"))
        self.assertIn("New topic", index)
        self.assertIn("2 blocks", index)

    def test_assets_synced(self):
        board.add_block(self.course, "T", "a", "x", NOW)
        assets = self.course / "notes" / "boards" / "assets"
        for f in ("katex.min.js", "katex.min.css", "marked.umd.js", "board.js", "board.css"):
            self.assertTrue((assets / f).is_file(), f)
        self.assertTrue(list((assets / "fonts").glob("*.woff2")))
        (assets / "board.js").write_text("stale", encoding="utf-8")
        board.sync_assets(self.course)
        self.assertEqual((assets / "board.js").read_bytes(), (board.ASSETS / "board.js").read_bytes())


class Server(unittest.TestCase):
    def setUp(self):
        import threading

        self.tmp = tempfile.TemporaryDirectory()
        self.course = Path(self.tmp.name)
        board.add_block(self.course, "RMS", "Step 1", "$x$", NOW)
        (self.course / "secret.txt").write_text("private", encoding="utf-8")
        self.srv = board.make_server(self.course)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def get(self, path):
        import urllib.error
        import urllib.request

        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, b""

    def test_binds_localhost(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def test_serves_board_page(self):
        status, body = self.get("/2026-12-05-rms.html")
        self.assertEqual(status, 200)
        self.assertIn(b"window.BOARD", body)

    def test_assets_revalidated_and_versioned_url_served(self):
        import urllib.request

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/{board.asset_url('board.css')}", timeout=3) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers["Cache-Control"], "no-cache")
            self.assertIn(b"--hot", r.read())
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/2026-12-05-rms.html", timeout=3) as r:
            self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_state_reports_version_change(self):
        _, raw = self.get("/api/state?board=2026-12-05-rms")
        before = json.loads(raw)
        self.assertEqual(before["current"], "2026-12-05-rms")
        import time

        time.sleep(0.01)
        board.add_block(self.course, "RMS", "Step 2", "$y$", NOW)
        after = json.loads(self.get("/api/state?board=2026-12-05-rms")[1])
        self.assertNotEqual(before["version"], after["version"])
        missing = json.loads(self.get("/api/state?board=../secret")[1])
        self.assertEqual(missing["version"], "0")

    def test_no_path_traversal(self):
        for p in ("/../secret.txt", "/..%2fsecret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
            status, body = self.get(p)
            self.assertNotIn(b"private", body, p)

    def test_ping_identifies_course(self):
        data = json.loads(self.get("/api/ping")[1])
        self.assertEqual(data["course"], str(self.course.resolve()))

    def test_find_server_rejects_other_course(self):
        other = tempfile.TemporaryDirectory()
        try:
            o = Path(other.name)
            (o / ".mr-cache").mkdir()
            (o / ".mr-cache" / "board-server.json").write_text(json.dumps({"port": self.port}))
            self.assertIsNone(board.find_server(o))  # port is alive but serves another course
            (self.course / ".mr-cache").mkdir(exist_ok=True)
            (self.course / ".mr-cache" / "board-server.json").write_text(json.dumps({"port": self.port}))
            found = board.find_server(self.course)
            self.assertEqual(found[0], self.port)
            (o / ".mr-cache" / "board-server.json").write_text(json.dumps({"port": 1}))
            self.assertIsNone(board.find_server(o))  # nothing listening
        finally:
            other.cleanup()


if __name__ == "__main__":
    unittest.main()
