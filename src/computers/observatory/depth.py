"""Sprint 19 pages: bench history, and the hall of fame with classifier A's weak-label embedding map."""
from __future__ import annotations

from html import escape
from typing import Any

import numpy as np

from computers.bench.history import History
from computers.observatory.site import _esc, _layout

__all__ = ["embedding_map_svg", "hall_html", "history_html"]


def _pca2(features: np.ndarray) -> np.ndarray:
    """Two deterministic principal components, by SVD. No random initialisation and no sklearn."""
    x = np.asarray(features, dtype=float)
    if x.ndim != 2 or len(x) == 0:
        return np.zeros((0, 2))
    x = x - x.mean(axis=0, keepdims=True)
    scale = x.std(axis=0, keepdims=True)
    x = x / np.where(scale > 0, scale, 1.0)
    if x.shape[1] == 1:
        return np.column_stack([x[:, 0], np.zeros(len(x))])
    _, _, vt = np.linalg.svd(x, full_matrices=False)
    coords = x @ vt[:2].T
    for j in range(min(2, vt.shape[0])):
        pivot = int(np.argmax(np.abs(vt[j])))
        if vt[j, pivot] < 0:
            coords[:, j] *= -1
            vt[j] *= -1
    return coords


def embedding_map_svg(arrays: dict[str, Any]) -> str:
    """A scatter of validation crops. Colour is the weak class, not a gold label."""
    coords = _pca2(np.asarray(arrays["features"]))
    if len(coords) == 0:
        return '<p class="muted">The embedding file has no crops.</p>'
    y = np.asarray(arrays.get("y", np.full(len(coords), -1)))
    ids = np.asarray(arrays.get("ids", np.array([""] * len(coords))))
    plates = np.asarray(arrays.get("plate", np.array([""] * len(coords))))
    w, h, pad = 760, 380, 34
    lo, hi = coords.min(axis=0), coords.max(axis=0)
    span = np.where(hi > lo, hi - lo, 1.0)

    def sx(v: float) -> float:
        return pad + (v - lo[0]) / span[0] * (w - 2 * pad)

    def sy(v: float) -> float:
        return h - pad - (v - lo[1]) / span[1] * (h - 2 * pad)

    dots = []
    for i, (x, yy) in enumerate(coords):
        cls = int(y[i]) if i < len(y) else -1
        colour = "#234f68" if cls == 1 else ("#a44124" if cls == 0 else "#625c52")
        label = "weak star" if cls == 1 else ("weak defect" if cls == 0 else "unlabelled")
        dots.append(f'<circle cx="{sx(float(x)):.1f}" cy="{sy(float(yy)):.1f}" r="3" fill="{colour}" fill-opacity="0.72">'
                    f'<title>{escape(str(ids[i]))} · plate {escape(str(plates[i]))} · {label}</title></circle>')
    return (f'<svg class="embedding-map" viewBox="0 0 {w} {h}" role="img" aria-label="Two-dimensional map of classifier A embeddings">'
            f'<title>Classifier A embedding map, validation crops</title><desc>Blue is a weak star label, red a weak defect. '
            f'These are DASCH flags, not gold labels.</desc><rect class="plot" x="0" y="0" width="{w}" height="{h}"/>'
            f'<g>{"".join(dots)}</g><text class="axis" x="{w / 2}" y="{h - 5}" text-anchor="middle">first principal component</text>'
            f'<text class="axis" x="12" y="{h / 2}" transform="rotate(-90 12 {h / 2})" text-anchor="middle">second principal component</text></svg>')


def hall_html(cases: list[Any], embeddings: dict[str, Any] | None, *, embeddings_path: str = "") -> str:
    artifacts = [s for s in cases if s.case.verdict is not None and s.case.verdict.verdict == "artifact"]
    groups: dict[str, list[Any]] = {}
    for s in artifacts:
        groups.setdefault(s.case.verdict.cause, []).append(s)
    sections = []
    for cause in sorted(groups):
        links = "".join(f'<li><a href="{s.path}">{_esc(s.case.headline)}</a></li>' for s in groups[cause])
        sections.append(f"<section><h2>{_esc(cause.replace('_', ' '))}</h2><p>{len(groups[cause])} candidate(s), not confirmed defects.</p><ul>{links}</ul></section>")
    if not artifacts:
        sections.append("<p>No case file in this build has an artifact verdict.</p>")
    if embeddings is None:
        map_html = (f"<p class=\"muted\">No classifier A embedding file at <code>{_esc(embeddings_path)}</code>. "
                    "Run <code>uv run --group ml computers ml embeddings</code> to export the validation features.</p>")
    else:
        labels = str(embeddings.get("labels", np.array("weak, not gold")))
        run = str(embeddings.get("run", np.array("classifier-a-v0")))
        n = len(embeddings["features"])
        map_html = (f"<p>{embedding_map_svg(embeddings)}</p><p class=\"muted\">{n} validation crops from run {_esc(run)}. "
                    f"Labels: {_esc(labels)}. Blue is a weak star, red a weak defect. The map shows what the encoder groups; "
                    "it does not make the labels true, and it is not the S12 gate.</p>")
    body = ("<h1>Hall of fame</h1><p>What the crew caught, and what the cutout model groups. Nothing here is a confirmed discovery "
            "or a gold label.</p>" + "".join(sections) + "<section><h2>Classifier A's embedding map</h2>" + map_html + "</section>")
    return _layout("Hall of fame", body, current="hall")


def history_html(h: History) -> str:
    sections: dict[str, list[Any]] = {}
    for r in h.rows:
        sections.setdefault(r.section, []).append(r)
    out = ["<h1>Benchmark history</h1>",
           ("<p>Every number below is read from <code>data/reports/</code> by <code>computers bench history</code>. "
            "A missing report is named, never replaced with a zero. Negative results stay in the record.</p>")]
    for name, rows in sections.items():
        out.append(f"<section><h2>{_esc(name)}</h2><div class=\"scroll\"><table><thead><tr><th>Date</th><th>Metric</th><th>Value</th><th>Unit</th><th>Source</th><th>Note</th></tr></thead><tbody>")
        for r in rows:
            value = f"{r.value:.3f}" if isinstance(r.value, float) else str(r.value)
            out.append(f"<tr><td>{_esc(r.date)}</td><td>{_esc(r.metric)}</td><td>{_esc(value)}</td><td>{_esc(r.unit)}</td>"
                       f"<td><code>{_esc(r.source)}</code></td><td>{_esc(r.note)}</td></tr>")
        out.append("</tbody></table></div></section>")
    out.append("<section><h2>Notes and negative results</h2><ul>" + "".join(f"<li>{_esc(n)}</li>" for n in h.notes) + "</ul></section>")
    if h.missing:
        out.append("<p class=\"muted\">Reports not present: " + _esc(", ".join(h.missing)) + ".</p>")
    return _layout("Benchmark history", "".join(out), current="history")
