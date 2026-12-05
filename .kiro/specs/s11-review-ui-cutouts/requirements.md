# Requirements: S11 the review UI and the cutout sets

**Intent.** Get plate images into the project for the first time: pull DASCH cutouts, cut them into crops around catalog stars, give every crop a weak label from DASCH's own flags, and build a local review UI where you label a gold set by keyboard. Gold is what classifier A (Sprint 12) is scored on, and what the crew is later scored on for real plate defects.

**Source:** `plan.md` 9.2 (Track A raw data), 11.2 (the review UI), S11 in section 13; `docs/decisions/0001` (Sprint 0 cutouts), `0003`. Spec status: **going ahead under the standing instruction** (it follows the plan; no money is spent).

## Scope

In:
- A `cutout` call in our DASCH client, cached in the snapshot store like every other pull.
- A small FITS reader and the TAN projection, so crops can be cut without astropy at run time (astropy is the test reference).
- A plan of which cutouts to pull: the event plates of the L3 candidates, and dense fields of the M44 cluster for volume.
- Crops of 64 by 64 pixels with a 128 by 128 context crop, located on the detection, for every patrol star of the dev tiles inside each cutout.
- Weak labels from AFLAGS and BFLAGS and the L1 tags, with the rule written down.
- A gold labelling pool of about 2,000 crops, balanced across series and decades and enriched in flagged crops.
- The review UI (`apps/review/`), local only: label crops by keyboard, grade case-file verdicts, everything written to the `labels` table with a timestamp.
- A data card for the crop set.

Out:
- Classifier A and cluster-then-label (it needs classifier A's embeddings; Sprint 12).
- The "vanished" sign-off screen. It needs cutouts of non-detection plates and the protocol of plan 6.6, which come with the disappearance work. The UI lists it as not built.
- The Tabby tile. It is frozen.
- **Your labels.** I build the pool and the UI; the 1,500 gold labels are yours to make (product steering: "every gold label" stays with you).

## Facts found while drafting this spec (spike `scripts/s11_cutout_spike.py`)

- **The raw API cutout** is `POST /dasch/dr7/cutout` with `plate_id`, `solution_number` and a centre. On the public API one took **13.7 s** and returned 1.24 MB (a gzipped float32 FITS of 835 by 835 pixels, 1.4 MB). Sprint 0 measured 5 to 7 s on the full API.
- **The FITS header holds a plain TAN WCS** (`CRVAL`, `CRPIX`, `CD1_1`, `CD2_2`, no distortion terms) at **1.44 arcsec per pixel**, so a cutout covers 20 by 20 arcmin. On the T CrB eruption plate the WCS put T CrB within 4 pixels of its image (39 sigma). DASCH warns the offset can be hundreds of pixels near plate edges, so every crop is located by a search around the prediction and flagged when nothing is found.
- **Stars are positive** (brighter is a higher value) and the sky is about 3,800 with a robust sigma of about 100 on that plate.
- **Few patrol stars per field outside the cluster.** The T CrB cutout held 2 of the tile's 186 patrol stars. M44 plates carry a median of 128 tile detections each (up to 428), concentrated in the cluster, so a cutout on the cluster core holds dozens.
- **DASCH's own defect flags are common and noisy.** On M44, `SUSPECTED_DEFECT` is set on 138,583 of 932,395 detections (15%), `BAD_PLATE_QUALITY` on 200,445, blend flags on about 150,000. `GOOD_STAR` (a BFLAG) is set on 438,709. Weak labels will be noisy, and the data card must say how noisy once gold exists.
- **Volume and politeness.** About 150 cutouts at concurrency 1 on the public API is about 35 minutes and about 190 MB, and yields a few thousand crops. That stays well inside the rate tech.md records (1.2 requests per second public), and every cutout is pulled once.

## Decisions (defaults, taken)

1. **Which cutouts.** Up to 3 event plates for each of the 17 L3-selected candidates and T CrB's 1946 eruption, centred on the candidate star; then cutouts on the M44 cluster core over plates chosen across series and decades, to a total of 150.
2. **Crop location.** Predict the pixel from the measured position of the detection on that plate (`ra_deg`, `dec_deg` of the measurement), search a 12-pixel radius for the strongest peak on a lightly smoothed crop, and record the offset and its significance. Below 5 sigma, the crop is kept and flagged `not_found`.
3. **Weak labels.** `defect` when the detection carries `SUSPECTED_DEFECT` or `LARGE_DRAD` (**changed during the build:** `BAD_PLATE_QUALITY` was dropped, because it marks a whole plate, and on the first crops it alone made 531 of 2,358 detections `defect`); `blend` when it carries a blend AFLAG (`CASE_B_BLEND`, `CASE_C_BLEND`, `SXT_BLEND`) or the L1 tag `BLEND_SUSPECT`; `star` when it carries `GOOD_STAR`, none of those flags and no L1 rejecting tag; otherwise no weak label. Non-detections get no weak label.
4. **The gold pool:** about 2,000 crops: all event-plate crops of the candidates, then a stratified sample by series and decade with about 40% weak `defect` or `blend`, 40% weak `star` and 20% unlabelled, topped up at random when a group runs short, with the reason recorded.
5. **Storage.** Full cutouts are raw snapshot files (immutable, manifested, git-ignored). Crops are derived, rebuilt from the raw files, stored as one `.npz` per cutout under `data/silver/crops/`, and indexed in the `cutouts` table, which gets new columns (version 2).
6. **The UI** is a stdlib HTTP server on 127.0.0.1 and one HTML page, no framework. Labels are appended to `data/gold/labels.jsonl` (append only, never edited) and compiled to the `labels` table.

## Acceptance criteria (EARS)

**R1. Cutouts**
1. THE client SHALL fetch a cutout by plate id, solution number and centre, SHALL decode the base64 gzip body to FITS bytes, and SHALL store the response in the snapshot store keyed by the request, so a repeat is served from disk.
2. A response that is not a base64 string of a gzip FITS file SHALL fail with a format error and SHALL NOT be stored.
3. THE pull SHALL respect the client's concurrency and rate limits and SHALL be resumable.

**R2. FITS and WCS**
1. THE reader SHALL read a primary-HDU image (BITPIX -32, 16 or 32) and its header without astropy, and SHALL refuse any header with distortion or non-TAN projection keys.
2. THE projection SHALL map RA and Dec to pixels for a TAN header with a CD matrix, and SHALL agree with astropy to better than 0.01 pixel across the cutout (a test with `importorskip`).

**R3. Crops**
1. FOR every patrol star of the cutout's tile whose measurement on that plate falls at least 64 pixels inside the cutout, THE builder SHALL cut a 64 by 64 crop and a 128 by 128 context crop centred on the located detection.
2. THE crop SHALL record the predicted and located positions, the offset, its significance, the series, the decade, the plate id, the star, the AFLAGS and BFLAGS, the L1 tags and the weak label with its reason.
3. A detection not found above 5 sigma within 12 pixels SHALL be kept and flagged `not_found`, not dropped.
4. THE same raw files SHALL give the same crops.

**R4. Weak labels and the gold pool**
1. THE weak label SHALL follow decision 3, and the rule SHALL be in one function with tests on both sides of every bit.
2. THE gold pool SHALL follow decision 4, SHALL be fixed by a seed, SHALL record why each crop is in it, and SHALL hold no Tabby crop.

**R5. The review UI**
1. THE UI SHALL listen on 127.0.0.1 only, SHALL show one crop at a time with its context crop and its plate, series and date, and SHALL take a label by key: `r` real star, `n` nothing there (added during the build: the pool holds non-detections), `d` dust, `s` scratch, `a` annotation, `b` blend, `e` edge, `f` emulsion flaw, `o` other, `space` skip, `z` undo.
2. THE crop SHALL be shown without its weak label, so the weak label cannot bias the gold one.
3. EVERY label SHALL be appended to `data/gold/labels.jsonl` with the crop id, the label, the defect type, the labeller, a UTC timestamp and the pool version, and SHALL never overwrite an earlier line. AN undo SHALL append a retraction, not delete.
4. THE UI SHALL show progress (labelled of the pool, and the count per label) and SHALL resume where you stopped.
5. THE UI SHALL list case files that have a verdict and SHALL take `agree` or `disagree` with a reason, written the same way with target type `verdict`.
6. `computers review labels` SHALL compile the JSON lines into the `labels` table (last label per target wins, retractions applied) and SHALL validate it against its schema.

**R6. The data card**
1. `docs/data-cards/crops-v1.md` SHALL give the cutouts pulled, the crops per tile, series and decade, the weak-label counts, the share not found, the gold pool's composition, and, once gold labels exist, the agreement of weak labels with gold.

**R7. Rules**
1. THE raw cutouts SHALL be written only through the snapshot store. THE `cutouts` schema change SHALL bump its version and regenerate the lock.
2. NO key SHALL appear in a crop, a log or a label file.
3. TESTS SHALL NOT call the DASCH API.
