# Kiro log
What the agent got right first time, what needed correction, and what the human still owns. Earlier sprints were not logged here; their records are in `docs/decisions/` and the commit history. This log starts with the S13 to S20 build on 2026-12-23.

## S13 teacher dataset
- Right first time: a plain example format below the crew, a filter that names every rejection, a deterministic hand-check sheet, and a card that refuses an unmeasured error rate.
- Corrected: the first offline replay missed the cache because dropping an absent block 5 added a "cut" note to the packet. The runner now drops block 5 only when it exists; 47 of 60 replies then replayed at $0.
- Human: the teacher choice, the live pass and the gold labels.
## S14 student bake-off
- Right first time: the metrics, the JSON extraction, the router, and the fake-generator tests.
- Corrected: Gemma emitted a thought channel and then prose. The harness disables thinking and adds a JSON-only instruction; schema validity went from 0 to 1.000. MLX's adapter config is not a run report, so the two files are now separate.
- Measured: zero-shot 0.740 verdict accuracy, 1.000 schema and citations. The 20-iteration smoke adapter emitted `E-000` and is unusable. The loop works; the model does not.
- Human: the full bake-off and the student choice.
## S15 real fine-tune
- Right first time: the launcher prints and stops, the budget is checked before submission, checkpoints and managed spot are in the request, and no endpoint exists.
- Blocked: the AWS session token expired. No job was submitted.
## S16 D2
- Right first time: the contrast pairs enforce the same evidence, and the flip-rate harness runs locally.
- Result: 0 of 47 verdicts flipped. The study stops, as the plan says, with no direction and no ablation.
## S17 E3
- Right first time: the human-resolved gate refuses teacher and benchmark labels. The CLI stops at 0 cases rather than producing a decorative embedding map.
- Human: about 200 resolved cases and the packet ablation.
## S18/S19 Observatory
- Right first time: the static generator, the snapshot-backed comparator images, the lightcurve SVGs, and the Methods/history split.
- Corrected: duplicate image-miss notes and a cache-key-changing block drop were removed. 50 real case pages and 50 comparators were built, and 24 modern images cover the distinct stars.
- Human: the DASCH derived-data answer and the public host.
## S20 release
- Right first time: the replay compares every metric, paired difference and the decision, not just a headline number.
- Verified: 900 cached responses, both case sets, all six arms and `judge-v1-no-block-2` reproduce at $0. The bundle stays git-ignored, so a public fresh-clone release is not claimed.
