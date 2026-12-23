# Requirements: S18 the Observatory, site v1
**Intent.** Build the public face of the project: a static site generated from the case files, with a lightcurve and a blink comparator for each candidate. Plan 11.1 and 11.3; S18 in section 13.
**Status:** going ahead under the standing instruction. Case files now exist (Sprint 9/10 live runs), which was the gate. The build is local and reproducible. Publishing derived DASCH cutouts stays behind the plan's outreach rule: the data contracts say to ask the DASCH list before publishing derived data, and that email is optional and unsent. The generated `dist/` is git-ignored; this sprint's exit test is a local build, not a public deployment.
## Scope
In:
- `computers site build` and `computers site serve`, generating `apps/observatory/dist` from `data/gold/case_files/<base>/`.
- Home with the three tiles, stars patrolled (from `stars`), candidates and verdict counts (from the case files), and a clear no-data state.
- One page per case file: headline, century lightcurve (raw and detrended, event marked), evidence table, Maury's argument against, Payne's argument for, removed claims, Cannon's verdict and rationale, and provenance (snapshot, code, model, prompt hash, calls, cost).
- Blink comparator: an event-plate DASCH cutout beside a modern Pan-STARRS DR1 image of the same patch, at the same angular scale, toggled by button and keyboard. Built from cached raw responses; `--pull` fetches missing ones.
- Methods, The Computers, and Data and credits pages. Methods states the measured false-alarm rate and what the system cannot see.
- A build manifest listing every page, image and source, and any missing image. No network at view time.
Out:
- Public deployment and DNS (needs the DASCH terms answer and a host decision).
- Hall of fame, bench-history-driven Methods and the design pass (S19).
- Classifier A in the comparator (block 5 waits for the S12 gate).
- Any new verdict or LLM call. The site never calls an LLM.
## Decisions (defaults, taken)
1. **Static Python, no framework.** HTML is rendered by `computers.observatory`; CSS and a small script live in `apps/observatory/`. No Node, no backend, no external request when a page is opened.
2. **Images are local assets.** DASCH cutouts come from the snapshot store. Modern images come from CDS HiPS (`CDS/P/PanSTARRS/DR1/color`) through the snapshot store, source `cds-hips`, and carry credit on every page. Both are cached, hashed and versioned like every other pull.
3. **Comparator centre and scale.** The cutout is centred on the star's measured position (the WCS prediction, refined by the image peak), 256 pixels at 1.44 arcsec = 0.1024 degrees. The modern image uses the same centre and field. The caption names the plate and the modern survey, and says that the two are different epochs.
4. **Claims policy in the renderer.** "Candidate" is in every headline. The argument against appears on every case page. "Vanished" is never used in a headline; the headline comes from the case file, never from free text.
5. **Which cases.** All 50 NOOA case files from Sprint 9. Cases without a cached event cutout still get a full case page, with an explicit "image not pulled" note; `--pull` fills them.
## Acceptance criteria (EARS)
**R1. Build and home**
1. THE build SHALL read case files only from disk and SHALL make no LLM call.
2. WHEN a tile has no case files, THE home page SHALL say so and SHALL NOT imply a null result.
3. THE home page SHALL show, per tile, stars patrolled from `stars`, candidates and verdict counts from case files, and the snapshot digest.
**R2. Case pages**
1. THE build SHALL write at least 20 case pages from the real case files when they exist.
2. Every case page SHALL contain the candidate headline, a lightcurve with the event marked, evidence ids, Maury's argument, Payne's argument, Cannon's verdict and rationale, and provenance.
3. THE lightcurve SHALL use the cleaned curve and the detrended values when the star was detrended, SHALL mark a non-detrended curve as raw, and SHALL plot magnitude with brighter upwards.
4. THE headline SHALL NOT contain "vanished" or "discovery" in any form, and the renderer SHALL escape all case-file text.
**R3. Blink comparator**
1. THE comparator SHALL show the event plate and the modern image at the same angular scale, with a control that switches between them by click and by keyboard.
2. WHEN an image is missing, THE page SHALL state which one and why; THE build SHALL record it in the build manifest rather than failing silently.
3. THE modern image request SHALL be cached in the snapshot store and replayed without network on the next build.
**R4. Static output**
1. THE output SHALL be plain HTML, CSS, JavaScript, SVG and PNG with no runtime server call and no third-party script.
2. THE build SHALL be deterministic for the same case files, data and cached images: the same files and bytes, with no wall-clock timestamp.
3. `dist/` SHALL be git-ignored, and a test SHALL assert that the build writes only under the requested output directory and data cache.
**R5. Rules**
1. THE generator SHALL import no LLM client and no agent framework, and a test SHALL enforce it.
2. TESTS SHALL use synthetic case files and small images, never the real data directory.
