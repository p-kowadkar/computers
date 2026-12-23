# Requirements: S20 release
**Intent.** Make the work reproducible and publishable: model and data cards, a release check, a one-command replay of the benchmark numbers, and a clear account of what is not released. Plan S20 in section 13.
**Status:** the local release check and L3 replay are built and pass. A fresh public clone cannot carry the derived labelled case sets under the data contract, so the replay uses a git-ignored local bundle prepared from this checkout. Public site, model and dataset releases stay gated on the DASCH terms answer and the remaining gates.
## Scope
In:
- `src/computers/release.py`: `prepare` copies the cases, the 0017 response cache and expected metrics into `data/gold/release`; `reproduce` replays both L3 case sets with no key and compares every arm metric, paired difference and the decision.
- `computers release prepare|reproduce|check` and `scripts/reproduce.sh`.
- Model and data cards for the verdict-student candidate and the teacher smoke dataset, alongside the existing E1, ranker, anomaly and classifier A cards.
- A release section in `README.md` and `docs/decisions/0025`.
Out:
- Committing derived labelled packets or cutouts to the public repo.
- Hugging Face model or dataset uploads, a public site deploy, and claims that unfinished sprints are done.
## Acceptance criteria (EARS)
**R1. Replay**
1. `prepare` SHALL copy the cases and the cached responses for all 0017 arms and SHALL record the expected metrics.
2. `reproduce` SHALL run with no key and SHALL compare every arm metric, paired difference, case id and the selected default.
3. A mismatch SHALL return a non-zero exit and name the differing metric.
**R2. Release check**
1. `release check` SHALL run the schema, threshold and benchmark checks.
2. `scripts/reproduce.sh` SHALL install the optional groups, run the tests, run the checks, prepare and reproduce.
**R3. Publication rules**
1. Derived case packets and cutouts SHALL stay git-ignored.
2. THE release notes SHALL state which gates are unmet and SHALL NOT claim a public release.
