# 0018. Observatory site v1: local build complete, public release gated
Date: 2026-12-23. Spec: `.kiro/specs/s18-observatory-site/`. Status: **built and exercised on the real case files.** Public deployment is not done: the plan requires asking the DASCH list before publishing derived cutouts, and that email is optional and unsent.
## What is built
- `computers site build|serve`: a static generator in `src/computers/observatory/`, CSS and a 30-line blink script in `apps/observatory/`. No backend, no third-party script, no network at view time, no LLM.
- Home: the three tiles, stars patrolled, candidate and verdict counts, the snapshot digest, and a direct false-alarm link. Tabby says that no case files are built rather than implying a null result.
- 50 case pages from the NOOA case files: headline, cleaned L1 lightcurve with the event band (raw and detrended, brighter up), evidence table, Maury's argument against, Payne's argument for, removed claims, Cannon's verdict and rationale, unavailable blocks and provenance.
- Blink comparator: the event-plate DASCH cutout and a Pan-STARRS DR1 colour image from CDS HiPS, same centre and 0.1024 degree field, switched by button or the `b` key. Both images are in the local snapshot and served from the build.
- Methods, The Computers, and Data and credits pages.
- A build manifest with every case, image note, source and credit.
## Measured on the real data
- 50 case pages, 50 blink comparators (the exit test needs 20).
- 50 event-plate cutouts pulled through the public DASCH API (one per case) and 24 unique modern images through CDS HiPS, one per distinct case-file star. The modern images are shared by candidates on the same star.
- 3 comparators show the WCS position because the image peak was not found within 12 pixels. The page says so; the cutouts are not silently recentered.
- The build is offline after the pull and takes about 4 seconds. `apps/observatory/dist` is 40 MB and git-ignored. `data/manifests/cds-hips.jsonl` records the new source.
- `computers snapshot verify` is the check that the raw images still match their manifests.
## Claims and terms
- Every headline comes from the case file and starts with "candidate". The renderer refuses a headline containing "vanished", "discovery" or "confirmed".
- The footer and Methods say that a candidate is not a discovery, and Methods lists what the system cannot see.
- `NOTICE` credits CDS HiPS and Pan-STARRS1. No licence is asserted for the modern images.
- The output is not committed or deployed. The credits page says why.
## Limits
- The case files are the Sprint 9 base-prompt verdicts, not a fresh `crew run` under prompt v1. They are real candidates, and the verdict distribution is mostly `inconclusive`. Re-running the crew under the new default would change them; it is a separate paid run and was not done here.
- The comparator shows one event plate per case, not every event plate, and a modern image from a different epoch. It is a finding aid, not evidence of change.
- Tabby has no case files in this build.
