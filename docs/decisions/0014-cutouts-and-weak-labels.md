# 0014. Cutouts, crops, weak labels and the gold pool

Date: 2026-11-27. Spec: `.kiro/specs/s11-review-ui-cutouts/`. Status: **built; the gold labels are yours to make.** The exit test of Sprint 11 (1,500 gold crops labelled) is met when you have labelled them in the review UI.

## What was pulled

150 DASCH cutouts on the public API, concurrency 1, none failed: 49 on the event plates of the 17 L3-selected candidates and T CrB's 1946 eruption, 101 on the M44 cluster core over 88 series-and-decade strata. The core centre (130.0920, 19.6701) holds 26 patrol stars in the usable box. The raw responses are 825 MB in the snapshot store (git-ignored, manifested). One cutout took about 14 s in the spike and about 6 s on average over the pull.

## Facts that bind the code

- **The cutout API** is `POST /dasch/dr7/cutout` with `plate_id`, `solution_number` and a centre, answering a JSON string of base64 gzip FITS: 835 by 835 float32 pixels at 1.44 arcsec per pixel (20 by 20 arcmin), with a plain TAN WCS (`CRVAL`, `CRPIX`, `CD1_1`, `CD2_2`). `data/fits.py` reads it without astropy, and agrees with astropy to under 0.01 pixel (a property test).
- **Stars are positive** (higher value is brighter).
- **The nominal WCS is good to a few pixels in the cluster core.** Of 2,358 detections, 2,102 were located above 5 sigma within 12 pixels; median offset 3.3 px, 95th percentile 11.8 px. 256 detections (11%) were not found, from an offset beyond 12 px or a faint image.
- **Images on patrol plates are tens of pixels wide** at 1.44 arcsec per pixel, because the cutout is resampled far finer than those plates resolve. The 64-pixel crop holds the image; the 128-pixel context crop shows its neighbours.
- **60% of non-detections show an image.** Of 455 crops where DASCH has no detection, 271 have a peak above 5 sigma within 12 pixels of the catalog position. That is not proof that the star is there (a neighbour can be within 17 arcsec), but it agrees with Sprint 6's finding that most retained non-detections are missing measurements, not faint stars. The gold labels (`n` for nothing there) will measure it.

## Weak labels

`defect` for AFLAGS `SUSPECTED_DEFECT` or `LARGE_DRAD`; `blend` for `CASE_B_BLEND`, `CASE_C_BLEND`, `SXT_BLEND` or the L1 tag `BLEND_SUSPECT`; `star` for BFLAGS `GOOD_STAR` with no rejecting L1 tag; otherwise none; and none for a non-detection.

**Changed during the build:** `BAD_PLATE_QUALITY` was in the spec's defect rule and was dropped. It marks a whole plate, not an image, and on these crops it alone made 531 of 2,358 detections `defect`. Without it: star 983, defect 846, blend 149, none 835 (including the 455 non-detections).

## The gold pool

2,000 crops (seed 0): the 49 candidate-event crops, then strata of series and decade weighted by the square root of their size and filled 40% weak defect or blend, 40% weak star and 20% no weak label, topped up at random where weak `star` ran short. The UI never shows the weak label.

## What you do

`uv run computers review serve`, then open <http://127.0.0.1:8765/>. One key per crop: `r` real star, `n` nothing there, `d` dust, `s` scratch, `a` annotation, `b` blend, `e` edge, `f` emulsion flaw, `o` other, `space` skip, `z` undo. Labels are saved as you go. About 2 s a crop is about 70 minutes for the pool, in as many sittings as you like. Then `uv run computers review labels` and `uv run computers cutouts card` fill in the weak-against-gold section of `docs/data-cards/crops-v1.md`.

## Not built

Cluster-then-label (it needs classifier A's embeddings, Sprint 12) and the "vanished" sign-off screen (it needs the disappearance protocol). Crops and labels are not published: the data-contracts rule says to read the Harvard terms and ask the DASCH list first.
