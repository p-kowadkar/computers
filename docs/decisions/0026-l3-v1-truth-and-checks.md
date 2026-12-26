# 0026. L3 benchmark v1: variable truth, withheld block 7, and two report-only checks
Date: 2026-12-23. Follows `0017`. Status: **case sets rebuilt; offline rescore only, no paid calls.**

## Why the known-variable truth changed
The v0 `known_variable` group took every VSX-matched candidate as real, including matches that cannot explain the
trigger. A catalogued variable is not automatically the cause of every event on that star. v1 keeps a known variable
only when `variables.classify()` keeps its type and amplitude, its variable class can make the trigger's shape, and
its catalogued amplitude is at least the event's amplitude. The rest are dropped, not relabelled as not real.

Compatibility (`variables.explains_event`):
- long-period and RV Tauri variables: `dip`, `long_term`, `step`;
- eruptive variables: `outburst`;
- eclipsing variables: `dip`;
- an unknown amplitude cannot be shown to explain an event, so it is dropped.

The same rule is used by `crew/l3bench.py` and `crew/teacher_data.py`. `teacher_data` also skips a `known_variable`
case that is not real rather than giving it another truth value.

## Version and block 7
`l3bench.VERSION` is now `v1`. The sets are `data/gold/l3bench/v1/cases.json` and
`data/gold/l3bench/v1-seed1/cases.json`; the seed-1 set excludes v1's injected cases. The v0 files are unchanged.

Known-variable packets no longer say "no match in the local VSX match table". Their block 7 is
`{"withheld": true, "note": "VSX information is withheld in this benchmark packet"}`. Other packets keep the true
no-match statement. This is a deliberate trade-off so the unchanged 87 cases can replay from the response cache:
the marker is also a group cue, and a future run that can pay for new calls should withhold block 7 for every
case to remove that cue.

## Shared plate shift (report only)
`l1/plate_shift.py` flags a plate when the event's median offset and the comparison ensemble's plate offset have the
same sign, both are at least the 0.5 mag long-term floor, at least 5 comparison stars are present, and the two
offsets agree within `shared_plate_shift_tolerance_mag` (0.3 mag). The tolerance is a starting value in
`thresholds.py`, not a tuned decision. The check is not added to the packet and is not a kill reason.
`computers crew plate-shift` counts hits on patrol case files and on each benchmark set before anything is rejected.

## Emulsion verdicts
`debate.policy` now rejects an `artifact`/`emulsion_colour` verdict when no block-3 event point carries the
`NON_BLUE` tag, changing it to `inconclusive`/`unknown` with a policy event. This is deterministic and applies on
replay; it does not need a model call.

## Review UI
`detected` and `found` are no longer returned by `/api/next`. They are returned only in the response to a label,
and the page shows them in the post-label flash message. Weak labels and classifier scores remain hidden.

## Rescoring
The current default remains `judge-v1-no-block-2`; no prompt, threshold, arm or router was retuned. The new
known-variable packets have no cached response, so the offline replay reports their coverage separately rather
than treating a cache miss as a verdict. No paid call was made.

## Results (offline)
Both sets have 89 cases: 50 planted, 37 constant and 2 known variables. Two known variables were kept:
- DK Cnc, SRB, 1.30 mag, explaining a 1.219 mag dip;
- S Cnc, EA/DS, 1.96 mag, explaining a 1.576 mag dip.
Eleven were dropped: 9 rejected by `classify`, XX Cnc (LB, 0.50 mag, a 0.626 mag dip) for amplitude, and T CrB
(NR+ELL, 8.8 mag, a 1.13 mag long-term trigger) for event type.

The two kept known-variable packets are the only new prompts. They are unscored without paid calls. The other 87
cases per set replay exactly from the cache. The default arm on those 87:

| Set | Planted real | Constant not real | Balanced accuracy | Planted recall (Wilson 95%) | Specificity |
|---|---|---|---|---|---|
| v1 | 41 real, 4 artifact, 5 inconclusive | 1 real, 2 artifact, 34 inconclusive | 0.896 | 41/50 = 0.820 (0.692 to 0.902) | 36/37 = 0.973 |
| v1 seed 1 | 40 real, 3 artifact, 7 inconclusive | 1 real, 2 artifact, 34 inconclusive | 0.886 | 40/50 = 0.800 (0.670 to 0.888) | 36/37 = 0.973 |

The full 89-case reports (`data/reports/l3bench-v1.txt` and `l3bench-v1-confirm.txt`) show balanced accuracy
0.881 and 0.871 and 2 failures per set. Those failures are the unscored known variables, counted as not real by
the benchmark's convention; they are not model verdicts. A complete v1 score needs two paid calls, one per unique
kept known-variable packet, at an estimated $0.002. The owner's go-ahead is required.

The shared-plate-shift check hits 1 of 50 planted cases in v1 (one plate, event -0.540 mag, ensemble -0.445 mag,
6 comparisons), 0 of 50 in v1 seed 1, 0 of 37 constant cases in each set, and 0 of 50 patrol candidates. Nothing
was rejected.

The emulsion rule changes no cached benchmark verdict. It would change one existing patrol case,
`d9f3f7529d9616d2`, from `artifact`/`emulsion_colour` to `inconclusive`/`unknown` on replay; the old case file is
left as history.
