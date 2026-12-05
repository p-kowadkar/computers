# Design: S11 the review UI and the cutout sets

## Layout

```
src/computers/data/
  fits.py          primary-HDU reader and the TAN world-to-pixel map (numpy only)
  dasch_client.py  adds `cutout(plate_id, solnum, ra, dec) -> bytes`                          (changed)
  cutouts.py       the cutout plan, the pull, crops and location, weak labels, the gold pool
  schemas.py       `cutouts` v2                                                                (changed)
src/computers/review/
  png.py           a greyscale PNG encoder (zlib), robust display scaling
  labels.py        append-only label log, compile to the `labels` table
  server.py        stdlib HTTP server on 127.0.0.1 and the page
apps/review/index.html   the page (keyboard labelling, verdict grading)
docs/data-cards/crops-v1.md
```

`review/` sits below `crew` and imports `data` only. The UI is local and has no LLM.

## Cutouts

`DaschClient.cutout` posts `{"plate_id", "solution_number", "center_ra_deg", "center_dec_deg"}` (centre rounded to 6 decimals so the request key is stable) to `/dasch/dr7/cutout`. The check function decodes: JSON string, base64, gzip, a FITS header starting with `SIMPLE  =`. The store keeps the HTTP body as received (the base64 JSON), so the raw file is exactly what DASCH sent.

The plan is a list of `(exposure_id, plate_id, solnum, centre, reason)`:

1. For each L3-selected candidate and T CrB's eruption: up to 3 plates among its trigger's evidence rows, spread across the epoch range, centred on the star.
2. For the M44 cluster core (the median position of M44's patrol stars): plates with the most tile detections, stratified so every series with 20 or more such plates and every decade is represented, up to the total.

A plate already in the plan at a nearby centre is not added twice. `pull --stage cutouts --max N` pulls the plan in order, resumable because every response is in the store.

## Crops

For a cutout of exposure `e` at centre `c`: read the FITS, build the TAN map, take every measurement row of the tile on exposure `e` whose star is a patrol star, predict its pixel from the measurement's `ra_deg`, `dec_deg` (or the catalog position for a non-detection), keep it if the prediction is 64 pixels or more inside the edges. Smooth with a 3 by 3 box, find the strongest positive peak within 12 pixels; its height over the cutout's robust sky sigma is the significance. Cut 64 by 64 and 128 by 128 at the located peak (at the prediction when not found). All crops of one cutout go into one `.npz` (`crops`, `context`, float32), indexed by the `cutouts` table:

`cutout_id` (hash of exposure and star), `ref_number`, `tile`, `exposure_id`, `series`, `year`, `path` (the npz), `index` (row in the npz), `ra_deg`, `dec_deg`, `pred_x`, `pred_y`, `offset_dx`, `offset_dy`, `offset_sigma`, `found`, `detected`, `aflags`, `bflags`, `l1_tags`, `weak_label`, `weak_reason`, `source_key` (the raw request key), `classifier_a_score`, `classifier_version`.

## Weak labels

```
DEFECT_BITS = SUSPECTED_DEFECT (25), BAD_PLATE_QUALITY (7), LARGE_DRAD (23)
BLEND_BITS  = CASE_B_BLEND (20), CASE_C_BLEND (21), SXT_BLEND (26)
GOOD_STAR   = BFLAG bit 16
```

Order: non-detection, no label; a defect bit, `defect`; a blend bit or `BLEND_SUSPECT`, `blend`; `GOOD_STAR` and no L1 rejecting tag, `star`; otherwise none. The reason names the bits.

## The pool

Seeded. First every crop of a candidate event plate (reason `candidate_event`). Then strata of (series, decade); each stratum gets a share in proportion to the square root of its size (so rare series are not drowned out), filled 40% from weak defect or blend, 40% from weak star, 20% from unlabelled, to about 2,000. The pool file lists `cutout_id`, `reason` and the pool version, in a fixed shuffled order.

## The UI

`computers review serve [--port 8765] [--labeller NAME]` starts `ThreadingHTTPServer(("127.0.0.1", port))`:

| Route | Does |
|---|---|
| `GET /` | the page |
| `GET /api/next?skip=N` | the next pool crop with no label: id, plate, series, date, star B magnitude, position in the pool, progress counts |
| `GET /api/crop/<id>.png?ctx=0|1` | the crop or the context crop as a PNG, scaled for display (robust 1 to 99.5 percent, 4x nearest-neighbour) |
| `POST /api/label` | `{"target_id", "label", "defect_type"}` appended with labeller, UTC time and pool version |
| `POST /api/undo` | appends a retraction of the last label of this labeller |
| `GET /api/verdicts` | case files with a verdict and their grade so far |
| `POST /api/grade` | `{"case_id", "grade": "agree"|"disagree", "reason"}` |

Labels: `label` is `real` or `defect`; `defect_type` is one of dust, scratch, annotation, blend, edge, emulsion_flaw, other. The page never shows the weak label.

## Risks

- **The nominal WCS can be far off near plate edges.** The 12-pixel search will miss those, and they will be flagged `not_found`; the data card reports the share. If it is large, a global offset per cutout (median of the matched bright stars) is the next step.
- **Weak labels are noisy** (15% of M44 detections carry `SUSPECTED_DEFECT`). That is the point of gold, and the data card measures it after you label.
- **The public API is slow** (14 s a cutout). 150 cutouts is about 35 minutes. A Starglass key would cut that to a third.
- **Gold labelling is your time.** 2,000 crops at about 2 s each is about 70 minutes, in as many sittings as you like.

## Findings during the build (see `docs/decisions/0014`)

- The cutout pipeline is in `l2/cutouts.py`, not `data/`, because it reads L1 tags and `data` may not import `l1`. The command is `computers cutouts`, not a `pull` stage, because a pull stage is per tile.
- The request key is a property of `Request`, not a method.
- A located peak 12 pixels from a prediction at the 64-pixel margin pushed the context crop off the cutout; predictions now need 76 pixels.
- `BAD_PLATE_QUALITY` was dropped from the defect rule, the pool tops up to its target, and the UI gained `n` (nothing there) because the pool holds non-detections.

