# 0013. Crew evaluation: L3 benchmark v0, the debate ablation and the packet-block ablation

Date: 2026-11-27. Spec: `.kiro/specs/s10-crew-evaluation/`. Status: **built offline; the live run is waiting for `OPENROUTER_API_KEY`.** The decision on the debate is written here after the run.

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
