# Data card: crops-v1

**What it is.** Crops of patrol stars cut from DASCH plate cutouts, for gold labelling and for classifier A (Track A). Snapshot digest `sha256:23c0277e5f65742a860da90951d35440930dcc3ca6247b9d37c6ba4a0631a106`. Built by `computers cutouts plan`, `pull`, `crops` and `pool`. Rebuilt from the raw cutouts at any time.

**Source.** The DASCH DR7 cutout API (`/dasch/dr7/cutout`), 835 by 835 pixels at 1.44 arcsec per pixel (20 by 20 arcmin), a plain TAN WCS. 150 cutouts were planned: 49 on the event plates of the L3 candidates and T CrB's 1946 eruption, 101 on the M44 cluster core across series and decades. Dev tiles only.

**Licence and publication.** DASCH data, with the acknowledgement in the README. Crops and labels are derived data and are **not published** until the Harvard terms are read and the DASCH list is asked (data-contracts). They live under `data/` and are git-ignored.

## Counts

- Crops: 2813 (m44 2774, tcrb 39), each 64 by 64 with a 128 by 128 context crop.
- DASCH detections: 2358 (84%). The rest are non-detections at the star's catalog position.
- Located (a peak above 5 sigma within 12 pixels of the WCS prediction): 2373 (84%). Median offset 3.3 px, 95th percentile 11.8 px; median significance 13 sigma.
- Weak labels: star 983, defect 846, none 835, blend 149.
- Series (top 12): ac 371, ai 246, dnb 198, mc 178, i 172, rh 117, ma 113, ir 113, dnr 109, c 104, dny 95, ax 94.
- Decades: 1880s 46, 1890s 145, 1900s 281, 1910s 342, 1920s 292, 1930s 585, 1940s 410, 1950s 164, 1960s 227, 1970s 175, 1980s 146.

## Weak-label rule

In order: a non-detection has none; `defect` for AFLAGS `SUSPECTED_DEFECT`, `BAD_PLATE_QUALITY` or `LARGE_DRAD`; `blend` for AFLAGS `CASE_B_BLEND`, `CASE_C_BLEND`, `SXT_BLEND` or the L1 tag `BLEND_SUSPECT`; `star` for BFLAGS `GOOD_STAR` with no rejecting L1 tag; otherwise none. `BAD_PLATE_QUALITY` is not used: it marks a plate, not an image. On M44 as a whole `SUSPECTED_DEFECT` is set on 15% of detections, so the weak labels are noisy by construction.

## The gold pool

2000 crops, seed fixed, in a shuffled order: weak_flagged 730, weak_star 612, unlabelled 301, weak none 141, weak star 104, weak defect 53, candidate_event 49, weak blend 10. The review UI never shows the weak label.

## Weak labels against gold

No gold labels yet. This section fills in when you have labelled crops (`computers review labels`, then rebuild this card).

## Known limits

- Dev tiles only, and mostly the M44 cluster core, so the crops over-represent a crowded field.
- The WCS is DASCH's nominal one; a crop whose image lies more than 12 pixels off is flagged and kept.
- No crop of a source that is not a patrol star, so detections with no catalog match (plan 9.2 weak negatives (b)) are not in the set.
