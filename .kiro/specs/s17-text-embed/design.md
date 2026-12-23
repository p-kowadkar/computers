# Design: S17 E3 text embeddings
`embed.py` renders a case as event, verdict, cause, rationale and arguments in a fixed order, then chunks by words with fixed overlap. `TfidfEmbedder` is the baseline; `DenseEmbedder` is the protocol for encoder-only and decoder models chosen at sprint time. `JsonlEmbedder` is a deterministic hashed baseline for tests.
`retrieval.py` computes cosine similarity, removes the query from its own ranking, and reports recall@k and nDCG@k over queries with a same-cause match. `block8` returns the top-k source ids and similarities; it does not decide whether block 8 belongs in the packet.
`resolved.py` is the gate: only `human_confirmed` rows with a human verdict and cause count, and 200 are required. The CLI writes a report only after that gate passes.
The downstream decision is a packet ablation: add block 8 and compare the judge's balanced accuracy with and without it, on the same cases and with the same paired rule as Sprint 10.
