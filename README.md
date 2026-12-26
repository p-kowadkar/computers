# The Computers

A crew of agents, named after the women of the Harvard Observatory, that patrols a century of digitized glass plates for stars that faded or flared, and measures how reliable it is.

This is a triage tool with a published false-alarm rate. It is not a discovery claim. Any event it flags is a **candidate** until an astronomer says otherwise.

The full design is in [`plan.md`](plan.md).

## Status

Built through S12, with the local Observatory (S18/S19) and the offline parts of S13 to S17. Sprints 9 and 10 ran live: the debate is cut from the verdict (`0013`), and Cannon's v1 prompt with block 2 removed is the patrol default (`0017`). L3 benchmark v1 drops 11 of 13 known variables whose type and amplitude cannot explain the event; its offline replay is in `0026`. A zero-shot local student is measured (`0021`), D2 found no rhetorical flip (`0023`), and the release replay reproduces the L3 numbers (`0025`). The remaining gates are the owner's gold labels, the teacher and student choices, refreshed AWS credentials, 200 human checks and the DASCH public-data answer. See the roadmap in section 13 of the plan.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync
uv run pytest
uv run computers --version
```

Install the pre-commit checks:

```bash
uv run pre-commit install
```

Every commit then runs the secret scan, ruff, `computers schema check`, `computers thresholds check` and the fast test suite. Datasets that need the optional spike tools (`daschlab`, `astropy`, `matplotlib`) use `uv sync --group spike`.

## Optional dependency groups

| Group | Install | Adds | Used by |
|---|---|---|---|
| `spike` | `uv sync --group spike` | daschlab, astropy, matplotlib, astroquery | the Sprint 0 and 1 scripts and parity tests |
| `ml` | `uv sync --group ml` | PyTorch 2.15 | E1 training (`computers ml train`) |
| `crew` | `uv sync --group crew` | NOOA 0.0.12, pydantic, httpx | the crew (`computers crew spike`) |
| `mcp` | `uv sync --group mcp` | the MCP SDK 1.30 | the MCP servers |
| `student` | `uv sync --group student` | MLX-LM 0.32.2 | the local student bake-off and LoRA dry run |

`uv sync` with no group removes the optional packages again. The fast test suite runs without any of them, and tests that need one skip.

## The crew container

```bash
docker build -t computers-crew .
docker run --rm --network none computers-crew          # the fast suite, no key and no network
docker run --rm -e OPENROUTER_API_KEY computers-crew uv run --no-sync computers crew spike --help
```

The image holds no key and no data. Code as action is off: every ellipsis method carries `@strategy(PredictStrategy(...))`.

## MCP servers

Two read-only servers over the local tables (no network, bounded replies, dev tiles only unless `COMPUTERS_MCP_TILES` lists more):

```bash
uv run --group mcp python -m computers.mcp.dasch_server       # get_lightcurve, list_exposures, get_plate_info
uv run --group mcp python -m computers.mcp.catalogs_server    # vsx_search
```

To use them in Kiro, add this to `.kiro/settings/mcp.json` (not done for you):

```json
{
  "mcpServers": {
    "dasch": {"command": "uv", "args": ["run", "--group", "mcp", "python", "-m", "computers.mcp.dasch_server"], "cwd": "/path/to/Computers"},
    "catalogs": {"command": "uv", "args": ["run", "--group", "mcp", "python", "-m", "computers.mcp.catalogs_server"], "cwd": "/path/to/Computers"}
  }
}
```

## The Observatory
The public site is generated locally from the case files: 50 case pages, 50 blink comparators, the false-alarm rate, a hall of fame and the benchmark history. It is static and calls no model.
```bash
uv run computers bench history         # docs/bench-history.md from data/reports/
uv run computers site build            # apps/observatory/dist, from cached data and images
uv run computers site build --pull     # fetch missing event cutouts and modern images first
uv run computers site serve            # http://127.0.0.1:8766/
uv run --group ml computers ml embeddings   # classifier A features for the hall of fame (weak labels)
```
`dist/` is git-ignored. This is a local build, not a public release: the plan requires asking the DASCH list before publishing derived cutouts, and the site says so on its credits page.
## The review UI

Local only, on 127.0.0.1. It shows one plate crop at a time, without DASCH's weak label, and takes a label by key: `r` real star, `n` nothing there, `d` dust, `s` scratch, `a` annotation, `b` blend, `e` edge, `f` emulsion flaw, `o` other, `space` skip, `z` undo. A second tab grades the crew's case-file verdicts.

```bash
uv run computers review serve           # then open http://127.0.0.1:8765/
uv run computers review labels          # compile data/gold/labels.jsonl into the labels table
uv run computers cutouts card           # rebuild docs/data-cards/crops-v1.md with the weak-against-gold numbers
```

Every label is appended to `data/gold/labels.jsonl` as you go, and undo appends a retraction, so stopping at any point loses nothing.

## Release and reproducibility
```bash
uv run computers release check       # schema, thresholds and benchmark checks
uv run computers release prepare     # copy the local L3 cases and cached replies to data/gold/release
uv run computers release reproduce   # replay both L3 case sets with no key, and compare every metric
./scripts/reproduce.sh               # install groups, tests, checks, prepare and reproduce
```
The replay reproduces the six judge arms and the decision `judge-v1-no-block-2` at $0. It uses a git-ignored local bundle, because derived labelled packets are not published before the DASCH terms answer. On a fresh clone, rebuild the cases and cache from the manifests and a live run first; see `docs/decisions/0025`.
## Secrets

API keys come from environment variables only. Never commit them.

| Variable | Used for |
|---|---|
| `STARGLASS_API_KEY` | DASCH "full" API (higher rate limits). Create a free Starglass account and copy the key from the profile menu. Scripts pass it to daschlab as `DASCHLAB_API_KEY` for their own process only. |
| `OPENROUTER_API_KEY` | LLM gateway for the crew (Sprint 8). Set a spend limit on the key in the OpenRouter dashboard as well. Only `crew/llm.py` reads it. |

## Data and snapshots

Every API response is stored exactly as received, named by the hash of its bytes, and recorded in a manifest. Nothing is ever overwritten.

| Path | What | Committed |
|---|---|---|
| `data/raw/<source>/<hh>/<sha256>.gz` | The response bytes, gzipped, read-only | No |
| `data/manifests/<source>.jsonl` | One line per response: request, hash, time, client | **Yes** |
| `data/silver/`, `data/gold/` | Typed tables and derived products | No |

Anyone can rebuild the raw data from the committed manifests, because each row holds the request that produced it. Copies of `data/` go to S3 with `aws s3 sync`. There is no DVC.

```bash
uv run computers snapshot probe     # one request to the public /health endpoint, stored and shown
uv run computers snapshot verify    # re-hash every raw file against its manifest row
uv run computers snapshot digest    # one id for the whole stored set (the snapshot id in case files)
uv run computers snapshot status    # rows, requests and bytes per source
```

Table definitions are in `src/computers/data/schemas.py` and documented in [`docs/schemas.md`](docs/schemas.md). A table can only change with a version bump and a regenerated lock (`computers schema lock`). Numeric thresholds live in `src/computers/thresholds.py` and change only with a decision record in `docs/decisions/`.

## Checks, and what enforces them

Kiro hooks can only prompt the agent, because command hooks on file save cannot fail loudly. The real enforcement is the test suite and pre-commit. The hooks are a convenience on top.

| Rule | Enforced by (fails a commit) | Kiro hook (prompts or blocks) |
|---|---|---|
| Table changes need a version bump and a lock | `computers schema check`, `tests/unit/test_schemas.py` | `schemas-on-change` (on save of `schemas.py` or `data-contracts.md`) |
| Threshold changes need a decision record | `computers thresholds check`, `tests/unit/test_thresholds.py` | `thresholds-on-change` (on save of `thresholds.py`) |
| Numeric code has passing property tests | the fast test suite | `props-on-numeric-change` (on save under `l1/` or `bench/`) |
| No LLM client below L3, and L1 does not import L2 or the crew | `tests/unit/test_layer_rules.py` | none |
| Raw data is never edited | the snapshot store (no overwrite, read-only files) and `computers snapshot verify` | `block-raw-edits` blocks the agent's file tools on `data/raw/` |
| No API key in the repo | `scripts/check_secrets.py` | none |

The blocking hook does not cover shell commands that write into `data/raw/`. Kiro loads new hooks at session start, so hooks created during a session take effect in the next one.

## Licence

[GNU Affero General Public License v3.0 or later](LICENSE). Third-party components and their licences are listed in [`NOTICE`](NOTICE).

If you run a modified version of any networked component of this project (the MCP servers or the review UI), the AGPL requires you to offer its source to the users of that service.

## Acknowledgements and citations

This work has made use of data provided by Digital Access to a Sky Century @ Harvard (DASCH), which has been partially supported by NSF grants AST-0407380, AST-0909073, and AST-1313370. Work on DASCH Data Release 7 received support from the Smithsonian American Women's History Initiative Pool.

Principal DASCH citation: Grindlay et al. (2012), *Opening the 100-Year Window for Time-Domain Astronomy*, [doi:10.1017/S1743921312000166](https://doi.org/10.1017/S1743921312000166), arXiv:1211.1051.

Photometry pipeline: Laycock et al. (2010), [doi:10.1088/0004-6256/140/4/1062](https://doi.org/10.1088/0004-6256/140/4/1062); Tang et al. (2013), [doi:10.1086/671760](https://doi.org/10.1086/671760), arXiv:1304.7504.

Data access uses the [daschlab](https://github.com/pkgw/daschlab) toolkit (MIT). Cite the exact version you run, using the DOI from `daschlab.get_version_doi()`.

Source: <https://dasch.cfa.harvard.edu/citing/>
