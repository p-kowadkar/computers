# 0023. E3 text embeddings: harness built, the 200-case gate is not met
Date: 2026-12-23. Spec: `.kiro/specs/s17-text-embed/`. Status: **built, blocked on human-resolved cases.** No retrieval model is selected and block 8 is not added to the packet.
## Built
- `ml/text_embed/embed.py`: deterministic canonical case text, word-boundary chunks with fixed overlap, a TF-IDF baseline and a deterministic hashed baseline. A dense embedder is a protocol, not an installed model.
- `retrieval.py`: recall@k and nDCG@k with the query excluded from its own ranking, and block 8 assembly with source case ids.
- `resolved.py` and `computers ml text-embed`: only rows with `human_confirmed: true` and a human verdict and cause count, and 200 are required. The CLI prints the gate and writes no result when it fails.
- Tests cover canonical text, chunk bounds, self-exclusion, metrics and the gate.
## Current state
`computers ml text-embed` on this checkout reports 0 human-confirmed resolved cases and stops. The 100 L3 case files are not human-resolved, and the teacher's verdicts are not a substitute. No block 8 packet ablation was run, so block 8 stays out.
## What unblocks it
About 200 cases with a human verdict and cause. Then fit an encoder-only and a decoder embedder, compare recall@3, nDCG, latency and memory, and run the packet ablation with and without block 8. Keep block 8 only if the paired difference is above zero.
