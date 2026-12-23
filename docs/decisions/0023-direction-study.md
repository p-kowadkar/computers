# 0023. D2 rhetoric sensitivity: no measurable flip, so no direction is ablated
Date: 2026-12-23. Spec: `.kiro/specs/s16-direction-study/`. Status: **the behavioural test is done and negative; the direction study stops here.**
## What ran
- 47 accepted teacher-dataset examples (11 real, 36 not real), each judged twice by the local zero-shot Gemma 4 E4B: once with a neutral Payne claim and once with a forceful claim. Both claims cite the same single evidence id and add no evidence.
- Cannon prompt v1, block 2 removed, JSON-only output. 94 local calls, no API cost.
## Result
| Metric | Neutral | Forceful |
|---|---|---|
| Verdict accuracy | 0.872 | 0.872 |
| Schema-valid rate | 1.000 | 1.000 |
| Verdict flip rate (neutral against forceful) | 0.000 (0 of 47) | same |
The forceful wording changed no verdict. The plan says to stop when the flip rate is about zero, so no activations are captured, no direction is found, and no weight or activation ablation is done. This is the intended honest outcome.
## Why this is not a claim that rhetoric never matters
- One local 4B model, one prompt, 47 examples, mostly constant-star false triggers.
- The forceful text was a single sentence and the deterministic claim validator already requires an evidence id, which both versions share. A stronger rhetoric manipulation on a trained student could behave differently.
- No direction means no random or shuffled control was needed. The arithmetic and controls are built and tested for a future run (`ml/direction/study.py`).
## Relation to the boring fixes
The validator is the cheap fix, as the plan expected: the advocate text enters the judge prompt only with an evidence id, and the judge's output stayed the same. D1 remains moot because E1 was cut (`0009`).
