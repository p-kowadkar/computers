# 0019. Observatory depth: bench history, hall of fame and the embedding map
Date: 2026-12-23. Spec: `.kiro/specs/s19-observatory-depth/`. Status: **built.**
## What is built
- `computers bench history` reads 65 metric rows from the reports and writes `docs/bench-history.md`. Every row names its source file. Missing reports are named and never replaced with zero. The E1 cut and the debate cut stay in the notes.
- `history.html` renders the same model, and the Methods page renders its numbers from it. The home page links directly to `methods.html#false-alarms`: a stranger reaches the false-alarm rate in one click.
- `computers ml embeddings` exports classifier A's penultimate features for its 742 validation crops on 54 plates (768 dimensions), with weak labels, plates, run, code version and split. The NPZ writer uses sorted names and fixed zip timestamps, so the same checkpoint gives byte-identical output.
- `hall.html` groups the six `emulsion_colour` artifact case files by cause and links to them. It also draws a two-component SVD map of the embeddings. The page says "weak, not gold", names the run, and says the map is not the S12 gate.
- Design pass: responsive tables, a false-alarm banner, focus states, reduced-motion handling and print styles. No external fonts or scripts.
## What the numbers mean
- The false-alarm banner reads 1 of 37 not-real cases called real (2.7%) on L3 benchmark v0, with balanced accuracy 0.836 and recall 0.698 for `judge-v1-no-block-2`. The not-real group has no hand-labelled plate defect, so this is a benchmark false-real rate, not a survey-wide one.
- The embedding map is trained on DASCH's flags. It shows what the encoder groups; it does not show that the groups are real defects. It is not gold, and the S12 gate is still unjudged.
- The history includes L1 false alarms and completeness, L2 AUC, L3 arms and prompt arms, topology counts and cost. It does not contain Track B student rows, because S13 to S15 have not run.
## Checks
- Unit tests cover deterministic history, missing reports, byte-identical embeddings, validation-only plates, deterministic embedding maps, hall grouping and the false-alarm link.
- Property tests for the numeric modules pass (34).
