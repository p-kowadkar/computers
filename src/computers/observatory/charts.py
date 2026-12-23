"""The century lightcurve as inline SVG (plan 11.3). Pure functions, no I/O.

Magnitudes run backwards: a smaller number is brighter and is drawn higher. A non-detection is not a measurement,
so only detections are drawn; the caller is told how many rows were left out.
"""
from __future__ import annotations

from html import escape
from typing import Any

import numpy as np

__all__ = ["lightcurve_svg", "points"]

W, H = 880, 300
MARGIN = {"left": 62, "right": 18, "top": 18, "bottom": 34}


def points(year: Any, mag: Any, good: Any) -> tuple[np.ndarray, np.ndarray, int]:
    """Finite, good detections as (year, mag); the count of rows not drawn (limits and rejected rows)."""
    year, mag, good = np.asarray(year, dtype=float), np.asarray(mag, dtype=float), np.asarray(good, dtype=bool)
    use = good & np.isfinite(year) & np.isfinite(mag)
    return year[use], mag[use], int((~use).sum())


def _ticks(lo: float, hi: float, n: int = 4) -> list[float]:
    if not np.isfinite(lo + hi) or hi <= lo:
        return [lo]
    step = (hi - lo) / n
    return [lo + i * step for i in range(n + 1)]


def _panel(year: np.ndarray, mag: np.ndarray, *, x0: float, y0: float, w: float, h: float, xlim: tuple[float, float],
           ylim: tuple[float, float], event: tuple[float, float] | None, label: str, colour: str) -> str:  # fmt: skip
    def sx(v: float) -> float:
        return x0 + (v - xlim[0]) / ((xlim[1] - xlim[0]) or 1.0) * w

    def sy(v: float) -> float:
        return y0 + (v - ylim[0]) / ((ylim[1] - ylim[0]) or 1.0) * h

    out = [f'<g class="panel" aria-label="{escape(label)}">']
    if event is not None:
        a, b = sorted(event)
        xa, xb = max(sx(a), x0), min(sx(b) if b > a else sx(a) + 3, x0 + w)
        out.append(f'<rect class="event-band" x="{xa:.1f}" y="{y0:.1f}" width="{max(xb - xa, 2):.1f}" height="{h:.1f}"/>')
    out.append(f'<rect class="plot" x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}"/>')
    for t in _ticks(ylim[0], ylim[1]):
        out.append(f'<line class="grid" x1="{x0:.1f}" y1="{sy(t):.1f}" x2="{x0 + w:.1f}" y2="{sy(t):.1f}"/>')
        out.append(f'<text class="tick" x="{x0 - 7:.1f}" y="{sy(t) + 3:.1f}" text-anchor="end">{t:.2f}</text>')
    for t in _ticks(xlim[0], xlim[1], 5):
        out.append(f'<text class="tick" x="{sx(t):.1f}" y="{y0 + h + 18:.1f}" text-anchor="middle">{t:.0f}</text>')
    if len(year):
        circles = "".join(f'<circle cx="{sx(float(x)):.1f}" cy="{sy(float(y)):.1f}" r="1.7"/>' for x, y in zip(year, mag, strict=True))
        out.append(f'<g fill="{colour}">{circles}</g>')
    else:
        out.append(f'<text class="empty" x="{x0 + w / 2:.1f}" y="{y0 + h / 2:.1f}" text-anchor="middle">no good detections</text>')
    out.append(f'<text class="panel-label" x="{x0 + 7:.1f}" y="{y0 + 14:.1f}">{escape(label)}</text></g>')
    return "".join(out)


def lightcurve_svg(year: Any, mag: Any, good: Any, *, event: tuple[float, float] | None = None,
                   detrended: tuple[Any, Any, Any] | None = None, label: str = "", span: tuple[float, float] = (1880.0, 1990.0)) -> tuple[str, int]:  # fmt: skip
    """A raw panel and, when given, a detrended panel. Returns (svg, rows not drawn).

    `detrended` is (year, mag, good) on the same rows. `label` is shown as the accessible description.
    """
    y1, m1, skipped = points(year, mag, good)
    panels = [("raw (magnitudes as measured)", y1, m1)]
    if detrended is not None:
        y2, m2, skip2 = points(*detrended)
        skipped = max(skipped, skip2)
        panels.append(("detrended against comparison stars", y2, m2))
    all_m = np.concatenate([m for _, _, m in panels if len(m)]) if any(len(m) for _, _, m in panels) else np.array([])
    if len(all_m):
        lo, hi = float(np.percentile(all_m, 1)), float(np.percentile(all_m, 99))
        pad = max((hi - lo) * 0.12, 0.1)
        ylim = (lo - pad, hi + pad)
    else:
        ylim = (0.0, 1.0)
    xlim = (float(span[0]), float(span[1]))
    n = len(panels)
    h = (H - MARGIN["top"] - MARGIN["bottom"] - 18 * (n - 1)) / n
    w = W - MARGIN["left"] - MARGIN["right"]
    body = []
    for i, (name, yy, mm) in enumerate(panels):
        y0 = MARGIN["top"] + i * (h + 18)
        body.append(_panel(yy, mm, x0=MARGIN["left"], y0=y0, w=w, h=h, xlim=xlim, ylim=ylim, event=event, label=name,
                           colour="#17212b" if i == 0 else "#7a3e12"))
    desc = escape(label) if label else "Century lightcurve"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{desc}" '
           f'class="lightcurve"><title>{desc}</title><desc>Brighter is up. The shaded band is the candidate event. '
           f'{skipped} rows are not drawn because they are non-detections or rejected.</desc>{"".join(body)}'
           f'<text class="axis" x="{MARGIN["left"]}" y="{H - 4}">decimal year (HJD)</text>'
           f'<text class="axis" x="{W - MARGIN["right"]}" y="{H - 4}" text-anchor="end">APASS B magnitude, brighter up</text></svg>')
    return svg, skipped
