"""Build the static Observatory from case files (Sprint 18).

The site is a reader for the crew's output, not a new analysis. It calls no model. A case page shows the evidence,
the argument against, the verdict and the provenance, and says what is missing. Derived images stay in the
git-ignored output directory until the DASCH terms question is answered.
"""
from __future__ import annotations

import html
import json
import re
import shutil
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from computers import __version__
from computers.crew.schemas import CaseFile
from computers.data import silver
from computers.data.snapshot import SnapshotStore
from computers.observatory.charts import lightcurve_svg
from computers.observatory.images import (
    FIELD_DEG,
    MODERN_SURVEY,
    ImageMiss,
    cutout_png,
    event_plates,
    image_credit,
    modern_png,
)

__all__ = ["BuildResult", "SiteCase", "build_site", "load_cases", "render_case"]

TILES = ("m44", "tabby", "tcrb")
TILE_NAMES = {"m44": "M44, the Beehive Cluster", "tabby": "KIC 8462852, Tabby's Star", "tcrb": "T Coronae Borealis"}
STATIC_DIR = Path(__file__).resolve().parents[3] / "apps" / "observatory" / "static"
SLUG = re.compile(r"[^A-Za-z0-9_-]")
FORBIDDEN_HEADLINE = re.compile(r"vanish|discover|confirm", re.IGNORECASE)


@dataclass
class SiteCase:
    case: CaseFile
    svg: str = ""
    skipped: int = 0
    curve_note: str = ""
    plate: str | None = None
    plate_png: bytes | None = None
    modern_png: bytes | None = None
    image_notes: list[str] = field(default_factory=list)

    @property
    def slug(self) -> str:
        return SLUG.sub("-", self.case.candidate_id)

    @property
    def path(self) -> str:
        return f"case/{self.slug}.html"


@dataclass
class BuildResult:
    out_dir: Path
    cases: int
    comparators: int
    missing_images: dict[str, list[str]]
    manifest: dict[str, Any]


def load_cases(case_dir: str | Path) -> list[CaseFile]:
    """All case-file JSON in a directory, sorted by candidate id. A bad file is named in the error."""
    out = []
    for p in sorted(Path(case_dir).glob("*.json")):
        try:
            out.append(CaseFile.model_validate_json(p.read_text()))
        except Exception as exc:  # a malformed case file must be fixed, not silently dropped
            raise ValueError(f"{p}: {type(exc).__name__}: {str(exc)[:160]}") from exc
    return sorted(out, key=lambda c: c.candidate_id)


def star_counts(data_dir: Path) -> dict[str, int]:
    import pyarrow.parquet as pq

    counts = {}
    for tile in TILES:
        path = silver.silver_path(data_dir, "stars", tile)
        counts[tile] = int(pq.read_table(path, columns=["ref_number"]).num_rows) if path.is_file() else 0
    return counts


def _analysis(data_dir: Path, cache: dict[str, Any], tile: str, ref: int) -> Any:
    key = f"{tile}/{ref}"
    if key not in cache:
        from computers.l1.analyse import analyse_star
        from computers.l1.context import TileContext

        try:
            if tile not in cache:
                cache[tile] = TileContext.from_silver(data_dir, tile)
            cache[key] = analyse_star(cache[tile], ref)
        except Exception as exc:  # noqa: BLE001  the page says the curve is unavailable; a missing plot is not a missing case
            cache[key] = exc
    return cache[key]


def _curve(case: CaseFile, data_dir: Path, cache: dict[str, Any]) -> tuple[str, int, str]:
    """The lightcurve SVG and a note. Real L1 analysis first; evidence points only as a fallback."""
    res = _analysis(data_dir, cache, case.star.tile, case.star.ref_number)
    if not isinstance(res, Exception) and res.inp is not None:
        raw = (res.inp.year, res.curve.mag, res.curve.good)
        det = (res.inp.year, res.inp.mag, res.inp.good) if res.inp.detrended else None
        note = "Cleaned L1 curve. " + ("The lower panel is detrended against comparison stars." if det else
                                       "This star could not be detrended; only the raw curve is shown.")
        svg, skipped = lightcurve_svg(*raw, event=(case.event.epoch_start, case.event.epoch_end), detrended=det,
                                      label=f"{case.star.tile} star {case.star.ref_number}: {case.event.kind}")
        return svg, skipped, note
    rows = [e.payload for e in case.evidence if e.block == 3 and e.kind == "measurement"]
    year = [float(r.get("year") or 0.0) for r in rows]
    mag = [float(r.get("offset_mag") or 0.0) for r in rows]
    good = [bool(r.get("detection")) for r in rows]
    svg, skipped = lightcurve_svg(year, mag, good, event=(case.event.epoch_start, case.event.epoch_end),
                                  label=f"{case.star.tile} star {case.star.ref_number}: event points only",
                                  span=(min(year or [1880]) - 2, max(year or [1990]) + 2))  # fmt: skip
    why = "the L1 curve is unavailable" if isinstance(res, Exception) else "the star has too few good points"
    return svg, skipped, f"Only the event points in the case file are shown: {why}."


def _esc(x: Any) -> str:
    return html.escape(str(x), quote=True)


def _claims(claims: Sequence[Any], empty: str) -> str:
    if not claims:
        return f"<p class=\"muted\">{_esc(empty)}</p>"
    return "<ul class=\"claims\">" + "".join(
        f"<li>{_esc(c.text)} <span class=\"ids\">[{_esc(', '.join(c.evidence_ids))}]</span></li>" for c in claims) + "</ul>"


def _removed(claims: Sequence[Any]) -> str:
    if not claims:
        return ""
    items = "".join(f"<li><del>{_esc(c.text)}</del> <span class=\"ids\">{_esc(c.reason)} [{_esc(', '.join(c.evidence_ids))}]</span></li>"
                    for c in claims)  # fmt: skip
    return f"<details><summary>Claims the validator removed ({len(claims)})</summary><ul class=\"claims\">{items}</ul></details>"


def _layout(title: str, body: str, *, prefix: str = "", current: str = "") -> str:
    def link(href: str, text: str, key: str) -> str:
        here = ' aria-current="page"' if key == current else ""
        return f'<a href="{prefix}{href}"{here}>{text}</a>'

    nav = " ".join([link("index.html", "Home", "home"), link("methods.html", "Methods", "methods"),
                    link("hall.html", "Hall of fame", "hall"), link("history.html", "History", "history"),
                    link("computers.html", "The Computers", "crew"), link("credits.html", "Data and credits", "credits")])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)}</title><link rel="stylesheet" href="{prefix}style.css"></head>
<body><header class="site"><p class="kicker">The Computers · Harvard plate patrol</p><nav>{nav}</nav></header>
<main>{body}</main><footer><p>A candidate is not a discovery. Every verdict is shown with its argument against.</p>
<p>DASCH, Harvard College Observatory · CDS HiPS / Pan-STARRS DR1 · <a href="{prefix}credits.html">Credits and terms</a></p></footer>
<script src="{prefix}blink.js"></script></body></html>
"""


def render_case(sc: SiteCase, *, prefix: str = "../") -> str:
    c = sc.case
    if FORBIDDEN_HEADLINE.search(c.headline):
        raise ValueError(f"{c.candidate_id}: the headline uses a word the claims policy forbids: {c.headline!r}")
    v = c.verdict
    verdict = ("no verdict (the debate failed)" if v is None else
               f"{v.verdict.replace('_', ' ')}, cause {v.cause.replace('_', ' ')}, confidence {v.confidence:.2f}")
    prov = c.provenance
    rows = "".join(f"<tr><th>{_esc(e.id)}</th><td>{e.block}</td><td>{_esc(e.kind)}</td><td><code>{_esc(json.dumps(e.payload, sort_keys=True))}</code></td></tr>"
                   for e in c.evidence)
    prov_rows = "".join(f"<tr><th>{_esc(k)}</th><td><code>{_esc(json.dumps(val, sort_keys=True) if isinstance(val, dict | list) else val)}</code></td></tr>"
                        for k, val in prov.items() if k != "calls")
    comparator = ""
    if sc.plate_png or sc.modern_png:
        frames = []
        if sc.plate_png:
            frames.append(f'<figure class="frame plate" data-frame="plate"><img src="../assets/{sc.slug}/plate.png" alt="DASCH plate {_esc(sc.plate)} at the candidate">'
                          f'<figcaption>DASCH plate {_esc(sc.plate)} · negative display</figcaption></figure>')
        if sc.modern_png:
            frames.append(f'<figure class="frame modern" data-frame="modern" hidden><img src="../assets/{sc.slug}/modern.png" alt="Pan-STARRS DR1 image of the same patch">'
                          f'<figcaption>Pan-STARRS DR1 colour · same {_esc(f"{FIELD_DEG:.4f}")} degree field</figcaption></figure>')
        buttons = '<button type="button" data-blink="plate">Plate</button><button type="button" data-blink="modern">Modern</button>' if len(frames) == 2 else ""
        comparator = (f'<section class="blink"><h2>Blink comparator</h2><div class="blink-controls">{buttons}</div>'
                      f'<div class="frames">{"".join(frames)}</div><p class="hint">Switch by button or the b key. Different epochs; not evidence of change by itself.</p></section>')
    notes = "".join(f"<li>{_esc(n)}</li>" for n in sc.image_notes)
    body = f"""<article class="case">
<p class="kicker">{_esc(c.star.tile)} · star {_esc(c.star.ref_number)} · {_esc(c.candidate_id)}</p>
<h1>{_esc(c.headline)}</h1>
<p class="warning">A candidate, not a result. No astronomer has signed this off. {verdict}.</p>
<section><h2>The century lightcurve</h2>{_svg_or_missing(sc.svg)}<p class="muted">{_esc(sc.curve_note)} The shaded band is the candidate event; {sc.skipped} rows are not drawn.</p></section>
{comparator}
{f'<section><h2>Images</h2><ul class="notes">{notes}</ul></section>' if notes else ''}
<section><h2>Cannon's verdict</h2><p><strong>{_esc(verdict)}</strong></p><p>{_esc(v.rationale if v else c.failure or 'No verdict.')}</p>
<p class="ids">Evidence relied on: {_esc(', '.join(v.evidence_ids) if v else 'none')}</p></section>
<section><h2>The argument against: Maury</h2>{_claims(c.maury, 'No artifact argument was recorded.')}
<h2>The argument for: Payne</h2>{_claims(c.payne, 'No real-event argument was recorded.')}
{_removed([*c.removed, *c.reported])}</section>
<section><h2>Not available yet</h2><ul>{''.join(f'<li>{_esc(x)}</li>' for x in c.not_yet_available) or '<li>none listed</li>'}</ul></section>
<details><summary>Evidence table ({len(c.evidence)} items)</summary><table><thead><tr><th>id</th><th>block</th><th>kind</th><th>payload</th></tr></thead><tbody>{rows}</tbody></table></details>
<details><summary>Provenance</summary><table>{prov_rows}<tr><th>calls</th><td>{len(prov.get('calls', []))}</td></tr></table></details>
</article>"""
    return _layout(c.headline, body, prefix=prefix, current="")


def _svg_or_missing(svg: str) -> str:
    return svg or '<p class="muted">The lightcurve is not available.</p>'


def _false_alarm(data_dir: Path) -> tuple[float, int, int, float, float] | None:
    path = data_dir / "reports" / "l3bench-judge-v0.json"
    if not path.is_file():
        return None
    r = json.loads(path.read_text())
    arm = r["arms"].get("judge-v1-no-block-2")
    if not arm:
        return None
    n_neg = int(r["groups"].get("constant", 0))
    false = round((1 - float(arm["specificity"])) * n_neg)
    return 100 * (1 - float(arm["specificity"])), false, n_neg, float(arm["balanced_accuracy"]), float(arm["recall"])


def _home(cases: Sequence[SiteCase], counts: dict[str, int], digest: str, data_dir: Path) -> str:
    by_tile = {t: [s for s in cases if s.case.star.tile == t] for t in TILES}
    cards = []
    for tile in TILES:
        group = by_tile[tile]
        verdicts = Counter(s.case.verdict.verdict if s.case.verdict else "no verdict" for s in group)
        links = "".join(f'<li><a href="{s.path}">{_esc(s.case.headline)}</a></li>' for s in group[:8])
        more = f"<p class=\"muted\">and {len(group) - 8} more case files.</p>" if len(group) > 8 else ""
        state = (f"{counts[tile]} stars patrolled · {len(group)} candidates · " + ", ".join(f"{v}: {n}" for v, n in sorted(verdicts.items())))
        if not group:
            state = f"{counts[tile]} stars patrolled. No case files built for this tile yet; this is not a null result."
        cards.append(f"<section class=\"tile\"><h2>{_esc(TILE_NAMES[tile])}</h2><p>{_esc(state)}</p><ul>{links}</ul>{more}</section>")
    body = f"""<h1>The Observatory</h1>
<p class="lede">A crew of agents patrols a century of Harvard glass plates for stars that faded or flared. Every candidate comes with its evidence, the argument against it, and the chain that produced it. Three tiles only, and a candidate is not a discovery.</p>
<p class="false-alarm"><a href="methods.html#false-alarms">{_esc(_false_alarm_text(data_dir))}</a></p>
<p class="muted">Snapshot {_esc(digest)} · code {_esc(__version__)} · {len(cases)} case files</p>
<div class="tiles">{''.join(cards)}</div>
<section><h2>What this is not</h2><p>Not a whole-sky survey. Not a vanished-star hunt. Not "AI discovers new stars". The goal is triage with measured reliability, including its false alarms.</p></section>"""
    return _layout("The Observatory", body, current="home")


def _false_alarm_text(data_dir: Path) -> str:
    fa = _false_alarm(data_dir)
    if fa is None:
        return "Methods: false alarms and the limits of the plates"
    rate, false, n_neg, _, _ = fa
    return f"False alarms: {false} of {n_neg} not-real cases called real ({rate:.1f}%) on L3 benchmark v0"


def _methods(data_dir: Path) -> str:
    from computers.bench.history import collect

    h = collect(data_dir)
    lines = ["<h1>Methods</h1>", ("<p>Every reliability number comes from a benchmark with known answers, not from a single interesting case. "
             "<a href=\"history.html\">The full history</a> names the report behind each number.</p>")]
    fa = _false_alarm(data_dir)
    if fa is not None:
        rate, false, n_neg, balanced, recall = fa
        lines.append(f"<section id=\"false-alarms\"><h2>False alarms on L3 benchmark v0</h2><p>The current judge setup (Cannon prompt v1, "
                     f"no block 2) called {false} of {n_neg} not-real cases real: a false-real rate of {rate:.1f}% on this set. "
                     f"Balanced accuracy {balanced:.3f}, recall {recall:.3f}, specificity {1 - rate / 100:.3f}. "
                     "The set is 100 dev-split cases: planted signals, catalogued variables and constant-star false triggers. "
                     "It contains no hand-labelled plate defect. That is a limit, not a pass.</p></section>")
    else:
        lines.append('<section id="false-alarms"><h2>False alarms</h2><p>The L3 benchmark report is not in this build.</p></section>')
    lines.append('<section><h2>Numbers from the benchmark history</h2><div class="scroll"><table><thead><tr><th>Date</th><th>Section</th>'
                 '<th>Metric</th><th>Value</th><th>Unit</th><th>Source</th></tr></thead><tbody>')
    for r in h.rows:
        value = f"{r.value:.3f}" if isinstance(r.value, float) else str(r.value)
        lines.append(f"<tr><td>{_esc(r.date)}</td><td>{_esc(r.section)}</td><td>{_esc(r.metric)}</td><td>{_esc(value)}</td>"
                     f"<td>{_esc(r.unit)}</td><td><code>{_esc(r.source)}</code></td></tr>")
    lines.append("</tbody></table></div></section>")
    lines.append("""<section><h2>What the system cannot see</h2><ul>
<li>Slow fades below 0.3 mag per century: inside the plate systematics.</li>
<li>A short flare on one plate: the most defect-prone class, and never enough by itself.</li>
<li>Images, modern photometry and precedents: absent from the current context packet. Block 5 waits for classifier A's gold gate.</li>
<li>The test tile: held out, and never tuned against. The three tiles are not the whole sky.</li>
<li>Truth. Every verdict is a candidate until a person reviews it. A disappearance needs cutouts from three or more plates, no Gaia counterpart, and a human sign-off.</li>
</ul><p>The full benchmark is the Leavitt Set: injection-recovery completeness, false alarms on constant stars, and splits by tile. A negative result is written up and the component is cut.</p></section>""")
    return _layout("Methods", "".join(lines), current="methods")


def _crew_page() -> str:
    people = [
        ("Fleming", "Williamina Fleming", "Patrol. Runs the tiles through L1 and L2 and opens candidates. No LLM."),
        ("Leavitt", "Henrietta Swan Leavitt", "Characterises the event: type, amplitude and timescale. Her period-luminosity work is the benchmark's name."),
        ("Maury", "Antonia Maury", "The Skeptic. Makes the strongest case that the event is a plate or processing artifact."),
        ("Payne", "Cecilia Payne", "The Advocate. Makes the strongest case that the star really changed."),
        ("Cannon", "Annie Jump Cannon", "The Judge. Reads the evidence table and gives the verdict. Prompt v1 is the current rubric."),
        ("Hoffleit", "Dorrit Hoffleit", "The Archivist. Writes the plain-language case file and keeps the provenance."),
    ]
    cards = "".join(f"<section class=\"person\"><h2>{_esc(name)}</h2><p class=\"muted\">{_esc(full)}</p><p>{_esc(job)}</p></section>"
                    for name, full, job in people)
    body = "<h1>The Computers</h1><p>The crew is named after women of the Harvard Observatory, whose work on the plates made this archive possible.</p>" + cards
    return _layout("The Computers", body, current="crew")


def _credits() -> str:
    body = """<h1>Data and credits</h1>
<section><h2>DASCH</h2><p>This work uses data from the Digital Access to a Sky Century @ Harvard (DASCH) project, supported by the National Science Foundation and the Harvard College Observatory. Plate images and lightcurves are DASCH data. The repository acknowledges DASCH in <code>NOTICE</code>.</p></section>
<section><h2>Modern images</h2><p>The blink comparator uses the CDS HiPS image service at the University of Strasbourg, survey <code>CDS/P/PanSTARRS/DR1/color</code>. Pan-STARRS1 is operated by the Institute for Astronomy, University of Hawaii. Images are fetched once into the project snapshot store and served locally.</p></section>
<section><h2>Catalogs</h2><p>APASS magnitudes, AAVSO VSX, Gaia (where used), and the Harvard plate metadata are credited in the data cards. No ATLAS-referenced curve is used.</p></section>
<section><h2>Software and terms</h2><p>The code is AGPL-3.0-or-later. NOOA is Apache-2.0. daschlab is MIT and used as a test reference only. Derived DASCH images in this local build are not a public release: the plan requires asking the DASCH list before publishing derived data.</p></section>"""
    return _layout("Data and credits", body, current="credits")


def build_site(data_dir: str | Path, out_dir: str | Path, *, base: str = "nooa", pull: bool = False,
               case_dir: str | Path | None = None, client: Any = None, modern_transport: Any = None,
               analysis: Callable[[str, int], Any] | None = None) -> BuildResult:  # fmt: skip
    """Generate the site. `pull=False` uses only the snapshot; `analysis` and transports are seams for tests."""
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    case_dir = Path(case_dir) if case_dir is not None else data_dir / "gold" / "case_files" / base
    cases = [SiteCase(c) for c in load_cases(case_dir)]
    store = SnapshotStore(data_dir)
    cache: dict[str, Any] = {}
    if analysis is not None:
        cache["__injected__"] = analysis
    missing: dict[str, list[str]] = {}
    fetched_modern = 0
    for sc in cases:
        c = sc.case
        if analysis is None:
            sc.svg, sc.skipped, sc.curve_note = _curve(c, data_dir, cache)
        else:
            res = analysis(c.star.tile, c.star.ref_number)
            if not isinstance(res, Exception) and res.inp is not None:
                det = (res.inp.year, res.inp.mag, res.inp.good) if res.inp.detrended else None
                sc.svg, sc.skipped = lightcurve_svg(res.inp.year, res.curve.mag, res.curve.good,
                                                    event=(c.event.epoch_start, c.event.epoch_end), detrended=det)
                sc.curve_note = "Synthetic test curve."
            else:
                sc.svg, sc.skipped, sc.curve_note = _curve(c, data_dir, {})
        notes = []
        plates = event_plates(c)
        if not plates:
            notes.append("No event plate with a solution is listed in the case file.")
        for row in plates[:3] if pull else plates[:1]:
            try:
                img = cutout_png(store, str(row["plate"]), c.star.ra_deg, c.star.dec_deg,
                                 fetch=(lambda plate, ra, dec: client.cutout(*_plate_args(plate, ra, dec))) if pull and client is not None else None)
                sc.plate, sc.plate_png = str(row["plate"]), img.png
                if not img.found:
                    notes.append(f"The image peak was not found on {sc.plate}; the WCS position is shown.")
                break
            except ImageMiss as exc:
                notes.append(str(exc))
        if sc.plate is None and pull and client is None:
            notes.append("No DASCH client was available for --pull.")
        try:
            sc.modern_png, fetched = modern_png(store, c.star.ra_deg, c.star.dec_deg, pull=pull, transport=modern_transport)
            fetched_modern += int(fetched)
        except ImageMiss as exc:
            notes.append(str(exc))
        if sc.plate is None and not any("not in the snapshot" in n or "cutout" in n for n in notes):
            notes.append("No event-plate cutout is available for this candidate.")
        if sc.modern_png is None and not any("modern image" in n for n in notes):
            notes.append("No modern image is available for this candidate.")
        sc.image_notes = notes
        if notes:
            missing[c.candidate_id] = notes
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "case").mkdir(parents=True)
    (out_dir / "assets").mkdir()
    for sc in cases:
        if sc.plate_png:
            d = out_dir / "assets" / sc.slug
            d.mkdir(parents=True, exist_ok=True)
            (d / "plate.png").write_bytes(sc.plate_png)
        if sc.modern_png:
            d = out_dir / "assets" / sc.slug
            d.mkdir(parents=True, exist_ok=True)
            (d / "modern.png").write_bytes(sc.modern_png)
        (out_dir / sc.path).write_text(render_case(sc))
    (out_dir / "index.html").write_text(_home(cases, star_counts(data_dir), store.digest(), data_dir))
    (out_dir / "methods.html").write_text(_methods(data_dir))
    (out_dir / "computers.html").write_text(_crew_page())
    (out_dir / "credits.html").write_text(_credits())
    from computers.bench.history import collect
    from computers.observatory.depth import hall_html, history_html

    history = collect(data_dir)
    (out_dir / "history.html").write_text(history_html(history))
    emb_path = data_dir / "runs" / "classifier-a-v0" / "embeddings-v1.npz"
    emb = None
    if emb_path.is_file():
        from computers.ml.cutout_clf.embeddings import load_embeddings

        emb = load_embeddings(emb_path)
    (out_dir / "hall.html").write_text(hall_html(cases, emb, embeddings_path=str(emb_path)))
    for name in ("style.css", "blink.js"):
        shutil.copyfile(STATIC_DIR / name, out_dir / name)
    manifest = {
        "version": 1, "code_version": __version__, "base": base, "case_dir": str(case_dir), "cases": len(cases),
        "comparators": sum(s.plate_png is not None and s.modern_png is not None for s in cases),
        "case_ids": [s.case.candidate_id for s in cases], "missing_images": missing, "modern_fetched": fetched_modern,
        "snapshot_digest": store.digest(), "modern_survey": MODERN_SURVEY, "field_degrees": FIELD_DEG,
        "credits": image_credit(), "history_rows": len(history.rows), "embeddings": str(emb_path) if emb is not None else None,
        "publish": "local only until the DASCH derived-data question is answered",
    }  # fmt: skip
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    return BuildResult(out_dir, len(cases), int(manifest["comparators"]), missing, manifest)


def _plate_args(plate: str, ra: float, dec: float) -> tuple[str, int, float, float]:
    from computers.l2.cutouts import split_exposure

    parsed = split_exposure(plate)
    if parsed is None:
        raise ImageMiss(f"{plate} has no solution number")
    return parsed[0], parsed[1], ra, dec
