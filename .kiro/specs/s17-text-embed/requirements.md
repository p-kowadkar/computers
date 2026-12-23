# Requirements: S17 E3 text embeddings for precedent retrieval
**Intent.** Compare embedders on resolved case files and decide whether the top three precedents (block 8) improve Cannon's verdicts. Plan 9.3 and S17 in section 13.
**Status:** canonical text, chunking, a TF-IDF baseline, retrieval metrics, block 8 and the human-resolved gate are built. The comparison and packet ablation wait for about 200 human-confirmed resolved cases, which do not exist.
## Scope
In:
- `ml/text_embed/embed.py`: canonical case text, fixed-overlap chunks, TF-IDF and a deterministic hashed baseline, and a dense-embedder protocol.
- `ml/text_embed/retrieval.py`: recall@k, nDCG@k with the query excluded, and block 8 assembly with source case ids.
- `ml/text_embed/resolved.py`: a gate that accepts only rows marked `human_confirmed` with a human verdict and cause, and refuses fewer than 200.
- `computers ml text-embed --resolved <jsonl>`.
Out:
- Calling teacher verdicts or benchmark truth human-resolved.
- Keeping block 8 without a packet ablation. The gate is the only downstream number that matters.
## Acceptance criteria (EARS)
**R1. Text and retrieval**
1. THE canonical text SHALL be deterministic and SHALL use a fixed field order.
2. Chunks SHALL respect the size and overlap and SHALL break on word boundaries.
3. Retrieval metrics SHALL exclude the query from its own corpus and SHALL report queries with a match.
**R2. Gate**
1. `load_resolved` SHALL refuse rows without `human_confirmed: true` and fewer than 200 cases.
2. THE CLI SHALL print the gate failure and SHALL NOT write a result when it fails.
**R3. Rules**
1. TESTS SHALL use synthetic cases and SHALL NOT call a model.
