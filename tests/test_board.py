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
        self.course = Path(self.tmp.name) / "eee 5013"
        self.course.mkdir()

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
        self.assertEqual(html.count("</script>"), 5)  # BOARD + four script tags, none from content
        self.assertIn("</script><script>alert(1)", embedded(html)["source"])

    def test_project_page_separates_questions_and_notes(self):
        board.add_block(self.course, "Op-amps", "a", "x", NOW)
        md = board.add_block(self.course, "Op-amp exam questions", "Q1", "[answer: a]\n[answer: b]", NOW)
        board.set_subject(self.course, "Op-amp exam questions", "Op-amps")
        first = board.save_answer(md, "a", "1", True)["submitted"]
        board.mark_answer(md, "a", first, "partial", "sign")
        page = board.project_page(self.course)
        questions, notes = page.split('<section id="notes">')
        self.assertIn("2026-12-05-op-amp-exam-questions.html", questions)
        self.assertNotIn("2026-12-05-op-amps.html", questions)
        self.assertIn("2026-12-05-op-amps.html", notes)
        self.assertIn("1 / 2", questions)
        self.assertIn("1 to redo", questions)

    def test_same_subject_boards_link_to_each_other(self):
        notes = board.add_block(self.course, "Choppers", "a", "x", NOW)
        md = board.add_block(self.course, "Choppers exam questions", "Q", "[answer: a]", NOW)
        for page, other, kind in ((notes, md, "notes"), (md, notes, "questions")):
            data = embedded(page.with_suffix(".html").read_text(encoding="utf-8"))
            self.assertEqual((data["kind"], data["subject"]), (kind, "Choppers"))
            self.assertEqual([r["name"] for r in data["related"]], [other.stem])

    def test_plain_text_names_figures_and_boxes(self):
        svg = self.course / "buck.svg"
        svg.write_text("<svg/>", encoding="utf-8")
        md = board.add_block(self.course, "T", "Q1", "Find $x$\n[answer: a | Q1(a)]", NOW, images=[svg])
        board.add_block(self.course, "T", "Q2", "other", NOW)
        text = board.plain_text(md, "Q1")
        self.assertIn("[figure: buck]", text)
        self.assertIn("[answer box a: Q1(a)]", text)
        self.assertNotIn("other", text)

    def test_locate_site_and_projects(self):
        board.new_project(self.course, "Power")
        other = self.course.parent / "eee5014"
        site = self.course.parent
        self.assertEqual(board.locate(site), (site, None))
        self.assertEqual(board.locate(self.course), (site, self.course))
        self.assertEqual(board.locate(other), (site, other))  # not started yet
        board.new_project(other, "")
        self.assertEqual(list(board.projects(site)), ["eee 5013", "eee5014"])
        self.assertIn("Power", board.site_page(site))

    def test_where_gives_section_and_draft_and_survives_a_deleted_board(self):
        md = board.add_block(self.course, "Exam", "Q1", "Why?\n[answer: a]", NOW)
        site = self.course.parent
        self.assertEqual(board.where(site), "no page visited yet")
        board.save_answer(md, "a", "my try", False)
        board.write_site(site, "here", {"project": "eee 5013", "board": md.stem, "section": "Q1", "anchor": "s-q1", "box": "a"})
        text = board.where(site)
        for part in ("subject: Exam", "Why?", "my try", "answer box in use: a"):
            self.assertIn(part, text)
        md.unlink()
        self.assertEqual(board.where(site), "no page visited yet")

    def test_listener_state(self):
        site = self.course.parent
        self.assertEqual(board.listener(site), "away")
        self.assertEqual(board.wait_for(site, lambda: ["x"], 1), ["x"])
        self.assertEqual(board.listener(site), "marking")
        board.write_site(site, "listener", {"state": "listening"})
        self.assertEqual(board.listener(site), "listening")
        self.assertEqual(board.wait_for(site, list, 0), [])
        self.assertEqual(board.listener(site), "away")

    def test_assets_synced(self):
        board.add_block(self.course, "T", "a", "x", NOW)
        assets = self.course / "notes" / "boards" / "assets"
        for f in ("katex.min.js", "katex.min.css", "marked.umd.js", "board.js", "site.js", "board.css"):
            self.assertTrue((assets / f).is_file(), f)
        self.assertTrue(list((assets / "fonts").glob("*.woff2")))
        (assets / "board.js").write_text("stale", encoding="utf-8")
        board.sync_assets(self.course)
        self.assertEqual((assets / "board.js").read_bytes(), (board.ASSETS / "board.js").read_bytes())


class Answers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.course = Path(self.tmp.name) / "eee 5013"
        self.course.mkdir()
        self.md = board.add_block(self.course, "Exam", "Q1", "Why?\n[answer: q1a | Q1(a)]\nNext", NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def test_line_becomes_a_box(self):
        text = self.md.read_text(encoding="utf-8")
        self.assertIn('\n\n<div class="answer" data-id="q1a" data-label="Q1(a)"></div>\n\n', text)
        self.assertEqual(board.answer_ids(text), ["q1a"])

    def test_bad_or_duplicate_ids_add_nothing(self):
        before = self.md.read_text(encoding="utf-8")
        for line in ("[answer: q1a]", "[answer: Q 1]", "[answer: x]\n[answer: x]"):
            with self.assertRaises(ValueError):
                board.add_block(self.course, "Exam", "Q2", line, NOW)
        self.assertEqual(self.md.read_text(encoding="utf-8"), before)

    def test_submit_mark_resubmit(self):
        board.save_answer(self.md, "q1a", "draft", False)
        self.assertEqual(board.pending(self.md), {})
        first = board.save_answer(self.md, "q1a", "V = 1", True)["submitted"]
        board.save_answer(self.md, "q1a", "V = 1, edited", False)
        self.assertEqual(board.pending(self.md)["q1a"]["submitted_text"], "V = 1")
        board.mark_answer(self.md, "q1a", first, "partial", "Sign? $-1$", "2/5")
        self.assertEqual(board.pending(self.md), {})
        page = embedded(self.md.with_suffix(".html").read_text(encoding="utf-8"))
        self.assertEqual(page["marks"]["q1a"]["verdict"], "partial")
        self.assertEqual(page["answers"]["q1a"]["text"], "V = 1, edited")
        board.save_answer(self.md, "q1a", "V = -1", True)
        self.assertIn("q1a", board.pending(self.md))
        with self.assertRaises(ValueError):  # a mark for the old submission can't land on the new one
            board.mark_answer(self.md, "q1a", first, "correct", "")

    def test_pending_boards_covers_every_board(self):
        self.assertEqual(board.pending_boards(self.course), [])
        other = board.add_block(self.course, "zz other", "Q", "[answer: z1]", datetime(2026, 12, 9, 9, 0))
        board.save_answer(other, "z1", "5 V", submit=True)
        self.assertEqual(board.pending_boards(self.course), [other])
        board.save_answer(self.md, "q1a", "V = 1", submit=True)
        self.assertEqual(set(board.pending_boards(self.course)), {self.md, other})
        self.assertIn(f"board: {other.stem}\n=== id: z1", board.report([other]))

    def test_find_board_from_an_earlier_day(self):
        self.assertEqual(board.find_board(self.course, "exam"), self.md)
        self.assertEqual(board.find_board(self.course, None), self.md)
        with self.assertRaises(ValueError):
            board.find_board(self.course, "other")

    def test_figure_marker_places_the_image(self):
        svg = self.course / "f.svg"
        svg.write_text("<svg/>", encoding="utf-8")
        md = board.add_block(self.course, "Exam", "Q2", "Before\n[figure]\nAfter", NOW, images=[svg])
        self.assertRegex(md.read_text(encoding="utf-8"), r"Before\n\n<svg [^\n]*\n\nAfter")


class Server(unittest.TestCase):
    def setUp(self):
        import threading

        self.tmp = tempfile.TemporaryDirectory()
        self.course = Path(self.tmp.name) / "eee 5013"
        self.course.mkdir()
        board.add_block(self.course, "RMS", "Step 1", "$x$", NOW)
        (self.course / "secret.txt").write_text("private", encoding="utf-8")
        self.srv = board.make_server(self.course.parent)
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
        status, body = self.get("/eee%205013/2026-12-05-rms.html")
        self.assertEqual(status, 200)
        self.assertIn(b"window.BOARD", body)

    def test_assets_revalidated_and_versioned_url_served(self):
        import urllib.request

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/eee%205013/{board.asset_url('board.css')}", timeout=3) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers["Cache-Control"], "no-cache")
            self.assertIn(b"--hot", r.read())
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/eee%205013/2026-12-05-rms.html", timeout=3) as r:
            self.assertEqual(r.headers["Cache-Control"], "no-store")

    def test_state_reports_version_change(self):
        _, raw = self.get("/api/state?project=eee%205013&board=2026-12-05-rms")
        before = json.loads(raw)
        self.assertEqual(before["listener"], "away")
        import time

        time.sleep(0.01)
        board.add_block(self.course, "RMS", "Step 2", "$y$", NOW)
        after = json.loads(self.get("/api/state?project=eee%205013&board=2026-12-05-rms")[1])
        self.assertNotEqual(before["version"], after["version"])
        missing = json.loads(self.get("/api/state?project=eee%205013&board=../secret")[1])
        self.assertEqual(missing["version"], "0")

    def test_no_path_traversal(self):
        for p in ("/../secret.txt", "/..%2fsecret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt",
                  "/eee%205013/../../secret.txt", "/eee%205013/%2e%2e/%2e%2e/secret.txt", "/eee%205013/..%2f..%2fsecret.txt",
                  "/eee%205013/.current", "/eee%205013/assets/", "/.mr-site/here.json"):
            status, body = self.get(p)
            self.assertNotEqual(status, 200, p)
            self.assertNotIn(b"private", body, p)

    def post(self, data, ctype="application/json", host=None, path="/api/answer"):
        import http.client

        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": ctype, **({"Host": host} if host else {})}
        c.request("POST", path, json.dumps(data), headers)
        r = c.getresponse()
        out = r.status, json.loads(r.read())
        c.close()
        return out

    def test_post_answer(self):
        board.add_block(self.course, "RMS", "Q", "[answer: q1]", NOW)
        ok = {"project": "eee 5013", "board": "2026-12-05-rms", "id": "q1", "text": "V_m/√2", "submit": True}
        before = json.loads(self.get("/api/state?project=eee%205013&board=2026-12-05-rms")[1])["answers"]
        status, entry = self.post(ok)
        self.assertEqual((status, entry["submitted_text"]), (200, "V_m/√2"))
        self.assertNotEqual(before, json.loads(self.get("/api/state?project=eee%205013&board=2026-12-05-rms")[1])["answers"])
        got = json.loads(self.get("/api/answers?project=eee%205013&board=2026-12-05-rms")[1])
        self.assertEqual(got["answers"]["q1"]["text"], "V_m/√2")
        for bad in ({"board": "../secret"}, {"project": "other"}, {"id": "q9"}, {"text": 3}):
            self.assertEqual(self.post({**ok, **bad})[0], 400, bad)
        self.assertEqual(self.post(ok, ctype="text/plain")[0], 403)      # what a foreign page can send
        self.assertEqual(self.post(ok, host="evil.example")[0], 403)     # DNS rebinding
        self.assertEqual(self.post({**ok, "text": "x" * 70000})[0], 413)

    def test_here_is_remembered(self):
        page = {"project": "eee 5013", "board": "2026-12-05-rms", "section": "Step 1", "anchor": "s-step-1", "box": ""}
        self.assertEqual(self.post(page, path="/api/here")[0], 200)
        here = json.loads(self.get("/api/site")[1])["here"]
        self.assertEqual((here["subject"], here["section"]), ("RMS", "Step 1"))
        self.assertEqual(self.post(page, path="/api/here", ctype="text/plain")[0], 403)
        self.assertEqual(self.post({**page, "board": "2026-01-01-gone"}, path="/api/here")[0], 400)

    def test_root_and_project_pages(self):
        self.assertIn(b'id="questions"', self.get("/")[1])  # one project: straight to it
        board.new_project(self.course.parent / "eee5014", "Next one")
        self.assertIn(b"Next one", self.get("/")[1])
        self.assertIn(b'id="notes"', self.get("/eee%205013/")[1])
        self.assertEqual(self.get("/nothing/")[0], 404)

    def test_find_server_rejects_other_site(self):
        site = self.course.parent
        with tempfile.TemporaryDirectory() as tmp:
            board.write_site(Path(tmp), "server", {"port": self.port})
            self.assertIsNone(board.find_server(Path(tmp)))  # port is alive but serves another site
            board.write_site(site, "server", {"port": self.port})
            self.assertEqual(board.find_server(site)[0], self.port)
            board.write_site(site, "server", {"port": 1})
            self.assertIsNone(board.find_server(site))  # nothing listening

    def test_serve_for_an_old_board_when_the_port_is_taken(self):
        import os
        import socket
        import subprocess
        import time

        with tempfile.TemporaryDirectory() as tmp:
            course = Path(tmp) / "m"
            md = board.add_block(course, "Old", "a", "x", NOW)
            for f in board.boards_dir(course).glob("*.md"):
                os.utime(f, (time.time() - 86400,) * 2)
            self.assertEqual(board.find_board(course, "old"), md)
            taken = socket.socket()
            try:
                taken.bind(("127.0.0.1", board.PORT))
                taken.listen()
            except OSError:
                pass  # something already holds it, which is the case under test
            p = subprocess.Popen([sys.executable, board.__file__, "serve", tmp])
            try:
                time.sleep(3)
                self.assertIsNone(p.poll())
                self.assertIsNotNone(board.find_server(Path(tmp)))
            finally:
                p.terminate()
                p.wait()
                taken.close()


if __name__ == "__main__":
    unittest.main()
