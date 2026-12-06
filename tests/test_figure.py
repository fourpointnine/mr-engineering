"""Tests for skill/mr-engineering/scripts/figure.py. Needs the skill's Python (matplotlib, schemdraw):
    ~/.claude/skills/mr-engineering/.venv/bin/python -m unittest discover -s tests
Skipped under a Python without them."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skill" / "mr-engineering" / "scripts"))
HAVE = all(importlib.util.find_spec(m) for m in ("matplotlib", "schemdraw", "numpy"))


@unittest.skipUnless(HAVE, "needs matplotlib, schemdraw and numpy (the skill's .venv)")
class Figures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, svg: Path, png: Path):
        import board

        self.assertTrue(png.stat().st_size > 0)
        text = svg.read_text(encoding="utf-8")
        self.assertIn("#010101", text.lower())          # drawn in the ink placeholder
        self.assertNotIn("#ffffff", text.lower())       # no white background box
        inline = board.svg_inline(svg)
        self.assertIn("var(--fg)", inline)
        self.assertNotIn("#010101", inline.lower())

    def test_circuit(self):
        import schemdraw.elements as elm
        from figure import closed_switch, drawing, on, render

        def draw(p):
            with drawing(p) as d:
                elm.SourceV().up().label("$V_{in}$", loc="bottom").style(**on(p, True))
                closed_switch(p, (0, 3), (3, 3))
                elm.Resistor().endpoints((3, 3), (3, 0)).style(**on(p, False))
                elm.Line().endpoints((3, 0), (0, 0))
            return d

        self.check(*render(draw, self.dir / "c"))

    def test_traces(self):
        import numpy as np
        from figure import render, traces

        t = np.linspace(0, 100, 400)
        y = np.sin(t / 10)
        self.check(*render(lambda p: traces(p, t, [(y, "$v$ (V)", 0.0), (y**2, "$i$ (A)")],
                                            shade=y > 0, xlabel="time (µs)"), self.dir / "w"))


if __name__ == "__main__":
    unittest.main()
