"""Theme-aware figures for the maths board: circuit diagrams (Schemdraw) and plots (Matplotlib).

Write a function draw(p) that builds ONE figure, taking every colour from the palette p
(p.ink, p.muted, p.rule, p.hot, p.wave), then:

    from figure import render, drawing, on, closed_switch, traces
    svg, png = render(draw, "<scratch>/buck_on")

render() calls draw twice and writes
    buck_on.svg  for the board (board.py add --image): its colours become the board's CSS
                 variables, so it matches light and dark mode
    buck_on.png  a dark-mode preview. Read it and check the layout before posting.

Keep figures clean: names, values and polarities only. Explanations go in the board text next to
the figure, where they wrap and use the page font.
"""
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from cycler import cycler  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from board import THEME  # noqa: E402


@dataclass(frozen=True)
class Palette:
    ink: str    # text, wires, axes labels
    muted: str  # idle parts, ticks, reference lines
    rule: str   # grid
    hot: str    # what is active: conducting path, switch-ON shading
    wave: str   # the main trace in a plot
    bg: str


PLACEHOLDER = Palette(**{role: pair[0] for role, pair in THEME.items()}, bg="none")
DARK = Palette(ink="#e8e6e1", muted="#9a9a9f", rule="#2c2e33", hot="#ff7b72", wave="#8fb3e8", bg="#17181b")
LIGHT = Palette(ink="#1d1d1f", muted="#6b6b70", rule="#e4e1da", hot="#c62828", wave="#2f5d9e", bg="#fbfaf7")

FONT = 12  # pt. Rendered at natural size this matches the board's body text.


def rc(p: Palette) -> dict:
    return {
        "font.family": "DejaVu Sans", "font.size": FONT, "mathtext.fontset": "dejavusans",
        "text.color": p.ink, "axes.labelcolor": p.ink, "axes.edgecolor": p.muted,
        "xtick.color": p.muted, "ytick.color": p.muted, "xtick.labelcolor": p.ink,
        "ytick.labelcolor": p.ink, "grid.color": p.rule, "axes.facecolor": "none",
        "figure.facecolor": "none", "savefig.facecolor": "none", "legend.frameon": False,
        "axes.prop_cycle": cycler(color=[p.wave, p.hot, p.ink]), "lines.linewidth": 1.8,
        "axes.spines.top": False, "axes.spines.right": False,
        "svg.fonttype": "path", "svg.hashsalt": "mr-engineering",
    }


def render(draw, stem, preview: Palette = DARK):
    """Build the figure twice (placeholder colours for the SVG, real colours for the PNG preview)."""
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for p, ext in ((PLACEHOLDER, ".svg"), (preview, ".png")):
        with plt.rc_context(rc(p)):
            fig = _as_figure(draw(p))
            path = stem.with_suffix(ext)
            if ext == ".svg":
                fig.savefig(path, transparent=True, bbox_inches="tight", pad_inches=0.1)
            else:
                fig.savefig(path, dpi=110, facecolor=p.bg, bbox_inches="tight", pad_inches=0.1)
            plt.close(fig)
        out.append(path)
    return tuple(out)


def _as_figure(obj):
    if hasattr(obj, "savefig"):
        return obj
    import schemdraw

    if isinstance(obj, schemdraw.Drawing):
        return obj.draw(show=False).fig
    raise TypeError("draw(p) must return a matplotlib Figure or a schemdraw Drawing")


# ------------------------------------------------------------------ circuits (Schemdraw)

def drawing(p: Palette, unit: float = 3.0):
    """A Schemdraw Drawing styled for the board. Use it with `with drawing(p) as d:`."""
    import schemdraw

    schemdraw.use("matplotlib")
    d = schemdraw.Drawing(show=False)
    d.config(unit=unit, fontsize=FONT + 1, font="DejaVu Sans", mathfont="dejavusans",
             color=p.ink, lw=1.6, bgcolor="none", margin=0.3)
    return d


def on(p: Palette, active: bool) -> dict:
    """Style for one part: conducting parts thick in p.hot, idle parts thin in p.muted."""
    return {"color": p.hot if active else p.muted, "lw": 2.6 if active else 1.3}


def closed_switch(p: Palette, start, end, active: bool = True):
    """Schemdraw has no closed-switch symbol: wire, contact, flat blade, contact, wire.

    Call inside `with drawing(p) as d:` (elements add themselves). Returns the blade, to label it.
    """
    import schemdraw.elements as elm

    a, b = np.asarray(start, float), np.asarray(end, float)
    u = (b - a) / np.linalg.norm(b - a)
    gap = min(0.6, np.linalg.norm(b - a) / 4)
    c1, c2 = a + u * gap, b - u * gap
    style = on(p, active)
    elm.Line().endpoints(a, c1).style(**style)
    blade = elm.Line().endpoints(c1, c2).style(color=style["color"], lw=style["lw"] + 0.8)
    elm.Line().endpoints(c2, b).style(**style)
    for c in (c1, c2):
        elm.Dot(open=True, radius=0.1).at(c).color(style["color"])
    return blade


# ------------------------------------------------------------------ waveforms (Matplotlib)

def traces(p: Palette, t, rows, shade=None, xlabel="time", width=7.0):
    """Stacked waveforms on a shared time axis.

    rows: list of (y, "label (unit)") or (y, "label (unit)", reference) where reference is a
    number drawn as a dashed line and written inside the plot (e.g. the average).
    shade: boolean array over t, shaded in p.hot (e.g. switch ON).
    """
    fig, axes = plt.subplots(len(rows), 1, sharex=True, figsize=(width, 1.55 * len(rows) + 0.5),
                             layout="constrained")
    axes = np.atleast_1d(axes)
    for ax, row in zip(axes, rows):
        y, label = row[0], row[1]
        ax.plot(t, y, color=p.wave)
        ax.set_ylabel(label)
        ax.grid(True, linewidth=0.6)
        ax.margins(x=0, y=0.12)
        if shade is not None:
            ax.fill_between(t, 0, 1, where=shade, transform=ax.get_xaxis_transform(),
                            color=p.hot, alpha=0.14, linewidth=0)
        if len(row) > 2 and row[2] is not None:
            # Reference line, labelled on its own right-hand tick so it never sits on the trace.
            ref = row[2]
            ax.axhline(ref, color=p.muted, linestyle="--", linewidth=1)
            side = ax.secondary_yaxis("right")
            side.set_yticks([ref], labels=[f"avg {ref:g}"])
            side.tick_params(colors=p.muted, labelcolor=p.muted, labelsize=FONT - 1)
            side.spines["right"].set_visible(False)
    axes[-1].set_xlabel(xlabel)
    fig.align_ylabels(axes)
    return fig
