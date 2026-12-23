# Design: S18 the Observatory, site v1
## Modules
- `src/computers/observatory/charts.py`: an SVG lightcurve from `(year, magnitude)` arrays and an event span. Pure functions, no I/O.
- `src/computers/observatory/images.py`: the snapshot-backed DASCH cutout reader and CDS HiPS client; crop centring with `data.fits` and `l2.cutouts.locate`; PNG encoding with `review.png`.
- `src/computers/observatory/site.py`: case-file loading, page models, HTML rendering, the build manifest, and the static build.
- `apps/observatory/static/`: `style.css` and `blink.js`. `apps/observatory/dist/` is generated and ignored.
- `cli.py`: `computers site build|serve`.
Layering: the observatory is above the crew and may import `data`, `l1`, `l2` and `crew` read-only. Nothing below imports it.
## Data flow
1. Load `CaseFile` JSON from `data/gold/case_files/<base>/` (default `nooa`), sorted by candidate id.
2. Count patrol stars from `data/silver/stars/tile=*.parquet` (the table metadata already written by L1) and the snapshot digest from `SnapshotStore`.
3. For each case, `l1.analyse.analyse_star(TileContext.from_silver(data_dir, tile), ref)` gives the cleaned curve and `Detrended`. Cache the analysis per star in the build, because 50 cases share 24 stars. If the analysis is unavailable, fall back to the evidence points and say so.
4. `lightcurve_svg` plots good detections as small dots and the trigger's event span as a shaded band, with the magnitude axis reversed (brighter up). Raw and detrended are two panels; a non-detrended star has one panel labelled raw.
5. Images: `event_plates(case)` reads block-3 evidence. For each case, choose the first event plate with a cached or pullable cutout, preferring a detection. `load_plate` looks up the exact DASCH request in the snapshot store, decodes FITS, finds the star's WCS pixel, refines it with `locate`, and cuts 256 by 256. `load_modern` builds the matching CDS HiPS request and caches it as source `cds-hips`; offline misses return `None` with a reason.
6. Render pages with `html.escape` and `json.dumps` for payloads. A page references relative `assets/<candidate>/plate.png`, `modern.png` and `lightcurve.svg`.
7. Write `manifest.json`: case count, per-case image status, source credits, snapshot digest and code version. No current time.
## Static behaviour
`blink.js` toggles a class on the comparator and updates the visible label; the button is keyboard-focusable and also answers `b`. Both images stay in the DOM, so there is no network on switch. CSS handles the plate-negative look and the responsive layout.
## Determinism and tests
- HTML escaping, headline safety, the magnitude axis, the reversed lightcurve and the blink controls are unit-tested with synthetic `CaseFile` objects and tiny arrays.
- A build test writes case files, fake silver/analysis and a fake image loader into `tmp_path`, then checks pages, counts, manifest, determinism, and no writes outside the output.
- The image client is tested with an in-memory transport and a temporary snapshot store: a second build makes no request and reuses the bytes.
- A static import test rejects `nooa`, `litellm`, `openai` and `anthropic` in `computers.observatory`.
