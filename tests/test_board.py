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
        self.assertIn('src="assets/board.js"', html)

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


if __name__ == "__main__":
    unittest.main()
