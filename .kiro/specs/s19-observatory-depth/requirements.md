# Requirements: S19 Observatory depth
**Intent.** Turn site v1 into a readable account of what the system found and how well it works: a hall of fame, a Methods page fed from benchmark history, a history page, and a design pass. Plan 11.1 and S19 in section 13.
## Scope
In:
- `computers bench history` writes `docs/bench-history.md` from the reports in `data/reports/` (Leavitt Set, L1, L2, L3, topology), with the source file named on every row.
- `computers site build` writes `history.html` and a Methods page whose numbers come from the same history model, including a false-alarm section with an anchor linked from the home page.
- `hall.html`: case files the crew called `artifact`, grouped by cause, plus a 2D map of classifier A embeddings when `data/runs/classifier-a-v0/embeddings-v1.npz` exists.
- `computers ml embeddings`: export classifier A's penultimate features for the validation crops, their weak labels, plates and ids, with a version and the source run. This is the map's input. It reads the trained run; it does not retrain.
- A design and accessibility pass on the static CSS: type scale, responsive tables, focus states, reduced motion, and print styles.
Out:
- Gold-labelled defects and a gated classifier A. The embedding map is explicitly weak-label evidence until the S12 gate passes.
- New model training and public deployment.
## Acceptance criteria (EARS)
**R1. Bench history**
1. THE history generator SHALL read existing reports only, SHALL name the source of every row, and SHALL be deterministic.
2. THE generated `docs/bench-history.md` SHALL include L1 false alarms, L2 ranker AUC, L3 balanced accuracy and specificity, the topology counts, and negative results (E1, the debate cut) with decision links.
3. THE Methods page SHALL show the false-alarm rate in a section with `id="false-alarms"`, and the home page SHALL link to it directly.
**R2. Hall of fame**
1. THE hall page SHALL group `artifact` case files by cause and SHALL link to their case pages.
2. WHEN embeddings exist, THE hall page SHALL draw a 2D map from them, label it with the source run and weak-label status, and SHALL NOT call weak labels gold.
3. WHEN embeddings do not exist, THE page SHALL say what command creates them.
4. THE page SHALL NOT use a forbidden word in a headline.
**R3. Design and rules**
1. THE site SHALL remain static, keyboard-usable and free of third-party scripts.
2. THE embedding export SHALL be deterministic for a checkpoint and SHALL record the run, code version and split.
3. TESTS SHALL use synthetic reports and tiny arrays; no test trains a model or calls the network.
