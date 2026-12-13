# 0013. Crew evaluation: L3 benchmark v0, the debate ablation and the packet-block ablation

Date: 2026-11-27. Spec: `.kiro/specs/s10-crew-evaluation/`. Status: **decided 2026-12-13: the debate is cut from the verdict.** Live run by the owner on 2026-12-13, NOOA, `anthropic/claude-haiku-5.5`, 1,228 calls, $1.14.

## The case set (built offline, dev split only)

100 cases, written by `computers crew bench-build` to `data/gold/l3bench/v0/cases.json` (seed 0):

| Group | Label | Cases | How |
|---|---|---|---|
| injected | real | 50 (10 per family) | a planted signal on a dev constant that L1 recovers under its registry settings |
| constant | not real | 37 (36 outbursts, 1 dip) | the strongest surviving trigger of a dev constant when L1's series rule is relaxed to 1 |
| known_variable | real | 13 (7 dips, 3 outbursts, 1 long-term, 1 step, 1 disappearance) | one candidate per VSX-matched dev star, with the VSX entry and the known-variable check removed |

No packet contains "inject", an L2 score, a VSX match or a flagged known-variable check, so the groups can be told apart only by their evidence. Packets are 1,202 to 2,982 estimated tokens.

Limits, stated before the run: the not-real group is mostly single-series outbursts that block 9 flags; the known-variable disappearance cannot score as real (the policy rule caps it); no hand-labelled plate defect is in the set.

## The decision rule (from the spec)

The full debate, or the judge and Skeptic, is kept over the judge alone only if its paired difference in balanced accuracy has a 95% bootstrap interval above zero. Otherwise the simpler arm becomes the default. A packet block pays for its tokens if removing it lowers the judge-alone balanced accuracy with an interval below zero.

Estimated cost of the run: 1.25 US dollars (about 1,250 calls), under the cap of 2 US dollars.

## Result (live, 2026-12-13)

100 cases, every arm on every case, no failures. Correct means `real_event` for a real case and anything else for a not-real one. 63 real cases (50 planted, 13 known variables), 37 not real.

| Arm | Balanced accuracy | Recall (real) | Specificity | Inconclusive | Cause right when real | Calls per case | Cost |
|---|---|---|---|---|---|---|---|
| **Judge alone** | **0.595** | 0.190 | 1.000 | 81% | 0.58 | 1.0 | $0.09 |
| Judge and Skeptic | 0.532 | 0.063 | 1.000 | 62% | 1.00 | 2.0 | $0.18 |
| Full debate | 0.508 | 0.016 | 1.000 | 95% | 1.00 | 5.3 | $0.53 |

Paired differences in balanced accuracy, 95% bootstrap interval:

| Comparison | Difference | Interval | |
|---|---|---|---|
| Full debate minus judge alone | -0.087 | -0.135 to -0.040 | worse |
| Skeptic minus judge alone | -0.063 | -0.111 to -0.024 | worse |
| Full minus Skeptic | -0.024 | -0.056 to +0.008 | not shown |

**The debate makes the verdicts worse, and the interval excludes zero.** By the rule of this record and plan 8.3, it is cut from the verdict: the default arm of `computers crew run` is now the judge alone. The full debate stays as `--arm full`.

How it hurts: no arm ever called a not-real case real (specificity 1.000 everywhere), so the whole difference is recall. The judge alone called 12 real cases real (6 planted dips, 4 steps, 2 outbursts). Under the full debate, 11 of those 12 became inconclusive. The Skeptic's arguments do not mislead Cannon into a wrong verdict; they talk it out of a right one. With the Skeptic and no Advocate, Cannon labels 18 of the 37 constant-star false triggers `artifact`, which is the right call, but it pays for that with recall.

## Packet blocks (judge alone, one block removed at a time)

| Removed | Balanced accuracy | Difference from the judge alone | Tokens saved per case |
|---|---|---|---|
| Block 2, century summary | 0.675 | **+0.079 (+0.024 to +0.143), better** | 1,463 |
| Block 3, the event's points | 0.532 | -0.063 (-0.119 to -0.016), worse | 721 |
| Block 4, neighbours | 0.548 | -0.048 (-0.103 to +0.000), not shown | 434 |
| Block 9, checklist | 0.587 | -0.008 (-0.056 to +0.040), not shown | 497 |

- **Block 3 pays for its tokens.**
- **Block 2 hurts.** Without the century summary Cannon calls 22 planted signals real instead of 12, across every family, and still no not-real case. The summary shows a star that is steady across a century, and that seems to make Cannon doubt any event. By this record's rule a block is not removed in this sprint, so block 2 stays, and this is the strongest lead for a change.
- **Block 9 makes no measurable difference** on this set, although the not-real cases are mostly single-series outbursts that block 9 flags. Cannon calls them inconclusive with or without it.

## What the numbers say about the crew

- **Cannon is far too cautious to be useful as a filter.** Its best arm still calls 81% of cases inconclusive and finds 19% of the real ones. Balanced accuracy 0.595 is not far above 0.5. It never calls a not-real case real, so it is safe; it is not yet discriminating.
- **This is a prompt and packet problem, not a framework one.** The spec says such a result is written up, not fixed here. The two levers the numbers point to are Cannon's rubric (it is told to use `real_event` only when the artifact claims do not explain the event, and without images they never quite do) and block 2.
- **Limits:** planted signals and catalogued variables are the only real cases, and single-series outbursts are almost the only not-real ones. No hand-labelled plate defect is in the set yet.

## The claims policy is kept

The product rule is that every case file shows the argument against. So under the judge arm, `crew run` still has Maury and Payne argue, **after** the verdict and without Cannon seeing them, and the case file says so. The verdict is exactly the judge-alone verdict that scored best.

