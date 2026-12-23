# Design: S19 Observatory depth
## Modules
- `src/computers/bench/history.py`: `collect(data_dir) -> History` and `render_markdown(history)`. A small list of explicit extractors reads known report shapes. Missing reports are skipped with a note, never fabricated. Dates come from a fixed map keyed by report, because report files have no reliable timestamp.
- `src/computers/observatory/depth.py`: `history_html(history)` and `hall_html(cases, embeddings)`, plus `embedding_map_svg` (PCA by SVD on standardised features, deterministic sign, no sklearn needed).
- `src/computers/ml/cutout_clf/embeddings.py`: load `best.pt` into `ClassifierA`, rebuild the validation split exactly as `train.run` does, and write `embeddings-v1.npz` (`ids`, `features`, `y`, `plate`, `series`, `year`, `run`, `code_version`, `split`). `ml embeddings` calls it.
- Site build: `_methods` uses `history` instead of a hard-coded L3 paragraph; `_home` adds a false-alarm link; `hall.html` and `history.html` are new pages; nav gains Hall and History.
Layering: `bench.history` imports no crew; `observatory` imports bench and crew read-only; `ml` stays in its layer.
## The history model
Rows are `{section, metric, value, unit, source, note}`. Extractors:
- `bench-l1.json`: per config, false alarms per 1,000 and recovery counts.
- `bench-triggers-chosen.json`: false alarms that survive per 1,000 by kind, and the chosen `return_points`/`return_recovery`.
- `bench-l2.json`: AUC per ranker variant.
- `l3bench.json`: balanced accuracy, recall and specificity for judge, skeptic and full.
- `l3bench-judge-v0.json`: the same for every prompt arm, plus the decision file's selected default.
- `topology.json`: stars in, L1 stops, L2/L3 selected.
- Negative results are fixed rows linked to `0009` (E1 cut) and `0013` (debate cut), because they are decisions, not report metrics.
## Embedding map
Features are centred and scaled, then projected to two components by SVD. Coordinates are normalised to the SVG. The sign is fixed by making the largest-absolute-loading component positive. Points are coloured by weak class (star/defect), not by gold. A caption states the validation plates, the run and "weak labels, not gold".
## Determinism
No timestamps, sorted rows, fixed float formatting, and a build test that compares two renders byte for byte.
