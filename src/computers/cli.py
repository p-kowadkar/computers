"""Command-line entry point. Subcommands are added sprint by sprint."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from computers import __version__

SCHEMA_LOCK = Path("docs/schemas.lock.json")
SCHEMA_DOCS = Path("docs/schemas.md")


def _git_head_text(path: Path) -> str | None:
    """Contents of ``path`` at git HEAD, or None when there is no HEAD or no such file."""
    try:
        out = subprocess.run(
            ["git", "show", f"HEAD:{path.as_posix()}"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return out.stdout if out.returncode == 0 else None


def cmd_release(args: argparse.Namespace) -> int:
    """Prepare the local release bundle, replay the L3 benchmark, or run the release checks."""
    from computers import release as R

    data_dir = Path(args.data_dir)
    if args.action == "prepare":
        r = R.prepare(data_dir)
        print(f"prepared {r['path']}: {r['cache_entries']} cached responses, {r['cases']} cases, default {r['decision']}")
        return 0
    if args.action == "reproduce":
        r = R.reproduce(data_dir)
        if not r["reproduced"]:
            print("release: the replay differs from the recorded numbers")
            print("\n".join(r["problems"][:20]))
            return 1
        print(f"reproduced {r['arms']} with the decision {r['decision']['default_arm']}; "
              f"${r['spent_usd']:.4f} spent from the cache; report {r['work_dir']}/reproduced.json")
        return 0
    ok = True
    for argv in (["schema", "check"], ["thresholds", "check"], ["bench", "check"]):
        rc = main(argv)
        ok = ok and rc == 0
    return 0 if ok else 1


def cmd_schema(args: argparse.Namespace) -> int:
    from computers.data import schemas

    root = Path(args.root)
    lock_path, docs_path = root / SCHEMA_LOCK, root / SCHEMA_DOCS

    if args.action == "lock":
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(schemas.lock_text(), encoding="utf-8")
        print(f"wrote {lock_path}")
        return 0
    if args.action == "docs":
        docs_path.parent.mkdir(parents=True, exist_ok=True)
        docs_path.write_text(schemas.docs_text(), encoding="utf-8")
        print(f"wrote {docs_path}")
        return 0

    # check
    problems: list[str] = []
    if not lock_path.exists() or lock_path.read_text(encoding="utf-8") != schemas.lock_text():
        problems.append(f"{SCHEMA_LOCK} is stale: run `computers schema lock`")
    if not docs_path.exists() or docs_path.read_text(encoding="utf-8") != schemas.docs_text():
        problems.append(f"{SCHEMA_DOCS} is stale: run `computers schema docs`")
    head = _git_head_text(SCHEMA_LOCK)
    if head:
        try:
            problems += schemas.bump_violations(json.loads(head), schemas.lock_dict())
        except ValueError:
            problems.append(f"{SCHEMA_LOCK} at git HEAD is not valid JSON")
    for p in problems:
        print(f"schema check: {p}", file=sys.stderr)
    if not problems:
        print("schema check: ok")
    return 1 if problems else 0


API_ROOT = "https://api.starglass.cfa.harvard.edu"
PROBE_TIMEOUT_SECONDS = 20


def _http_get(url: str, timeout: float) -> tuple[int, bytes]:
    """The one place the probe touches the network. Tests replace it."""
    import requests

    resp = requests.get(url, headers={"Accept": "application/json"}, timeout=timeout)
    return resp.status_code, resp.content


def _client_version() -> str:
    import requests

    return f"computers/{__version__} requests/{requests.__version__}"


def cmd_snapshot(args: argparse.Namespace) -> int:
    from computers.data.snapshot import Request, SnapshotError, SnapshotStore

    store = SnapshotStore(Path(args.data_dir), client_version=_client_version())

    if args.action == "probe":
        request = Request("dasch-dr7", "/health", None, method="GET", api_base="public")
        try:
            status, body = _http_get(f"{API_ROOT}/public/health", PROBE_TIMEOUT_SECONDS)
            row = store.put(request, body, status=status)
        except SnapshotError as exc:
            print(f"snapshot probe failed: {exc}", file=sys.stderr)
            return 1
        except OSError as exc:  # includes requests' connection and timeout errors
            print(f"snapshot probe failed: cannot reach the API ({exc})", file=sys.stderr)
            return 1
        print(json.dumps(json.loads(row.to_line()), indent=2))
        return 0

    if args.action == "verify":
        report = store.verify()
        for line in report.lines():
            print(line, file=sys.stderr if not report.ok else sys.stdout)
        print("snapshot verify: ok" if report.ok else "snapshot verify: PROBLEMS FOUND")
        return 0 if report.ok else 1

    if args.action == "digest":
        print(store.digest())
        return 0

    # status
    status = store.status()
    if not status:
        print("no snapshots yet")
        return 0
    print(f"{'source':<20} {'rows':>7} {'requests':>9} {'bytes':>12} {'bad lines':>10}")
    for source, s in status.items():
        print(f"{source:<20} {s['rows']:>7} {s['requests']:>9} {s['bytes']:>12} {s['bad_lines']:>10}")
    return 0


def cmd_thresholds(args: argparse.Namespace) -> int:
    from computers import thresholds

    root = Path(args.root)
    lock_path = root / thresholds.LOCK_PATH
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"thresholds check: cannot read {thresholds.LOCK_PATH}: {exc}", file=sys.stderr)
        return 1
    found = thresholds.problems(lock, root)
    head = _git_head_text(thresholds.LOCK_PATH)
    if head:
        try:
            found += thresholds.change_violations(json.loads(head), lock)
        except ValueError:
            found.append(f"{thresholds.LOCK_PATH} at git HEAD is not valid JSON")
    for p in found:
        print(f"thresholds check: {p}", file=sys.stderr)
    if not found:
        print("thresholds check: ok")
    return 1 if found else 0


def cmd_pull(args: argparse.Namespace) -> int:
    from computers.data.pull import STAGES, run_pull
    from computers.data.tiles import TILES

    tiles = list(TILES) if args.tile == "all" else [args.tile]
    stages = list(STAGES) if args.stage == "all" else [args.stage]
    return run_pull(
        tiles,
        stages,
        Path(args.data_dir),
        pilot=args.pilot,
        max_stars=args.max_stars,
        concurrency=args.concurrency,
    )


def cmd_vsx(args: argparse.Namespace) -> int:
    from computers.data.tiles import TILES
    from computers.data.vsx import run_vsx_pull

    tiles = list(TILES) if args.tile == "all" else [args.tile]
    return run_vsx_pull(tiles, Path(args.data_dir))


def cmd_bench(args: argparse.Namespace) -> int:
    from computers.bench import l1_report, leavitt, run, tabby_check, trigger_bench

    data_dir = Path(args.data_dir)
    try:
        if args.smoke:
            result = run.run_bench(data_dir, split="dev", smoke=True)
            print(f"wrote {run.write_result(data_dir, result, 'bench-smoke.json')}")
            return 0
        if args.action == "history":
            from computers.bench import history as H

            h = H.collect(data_dir)
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(H.render_markdown(h))
            print(f"wrote {len(h.rows)} rows to {out}; missing reports: {', '.join(h.missing) or 'none'}")
            return 0
        if args.action == "build":
            manifest = leavitt.build_set(data_dir)
            print(f"built Leavitt Set {manifest['version']} in {leavitt.set_dir(data_dir)}")
            print(f"test split {manifest['test_split_sha256'][:16]}: {manifest['test_stars']} stars, "
                  f"{manifest['test_excluded_plates']} shared plates dropped")
            return 0
        if args.action == "check":
            problems = leavitt.check_set(data_dir)
            print("\n".join(problems) if problems else "bench check: ok")
            return 1 if problems else 0
        if args.action == "freeze":
            if not args.decision:
                print("freeze needs --decision <file under docs/decisions/> recording your approval")
                return 2
            print(f"wrote {leavitt.freeze_test_split(data_dir, decision=args.decision)}")
            return 0
        if args.action == "l1":
            result = l1_report.run_l1_report(data_dir)
            print(l1_report.format_l1_report(result))
            print(f"wrote {run.write_result(data_dir, result, 'bench-l1.json')}")
            return 0
        if args.action == "triggers":
            result = trigger_bench.run_trigger_report(data_dir, sweeps=not args.quick, ablations=not args.quick)
            print(trigger_bench.format_trigger_report(result))
            print(f"wrote {run.write_result(data_dir, result, 'bench-triggers.json')}")
            return 0
        if args.action == "l2":
            from computers.bench import l2_bench

            print(l2_bench.run_l2_bench(data_dir, reuse=args.reuse))
            return 0
        if args.action == "tabby":
            out = {la: tabby_check.run_tabby_check(data_dir, look_alikes=la) for la in tabby_check.LOOK_ALIKES}
            print(f"wrote {run.write_result(data_dir, out, 'bench-tabby.json')}")
            return 0
        if args.action == "run":
            result = run.run_bench(data_dir, split=args.split)
            print(f"wrote {run.write_result(data_dir, result, f'bench-{args.split}.json')}")
            return 0
    except leavitt.BuildError as exc:
        print(f"bench: {exc}")
        return 1
    print("choose an action (build, check, freeze, run, l1, triggers, l2, tabby) or --smoke")
    return 2


def cmd_l1(args: argparse.Namespace) -> int:
    from computers.data.tiles import TILES
    from computers.l1.candidates import run_l1

    tiles = list(TILES) if args.tile == "all" else [args.tile]
    code = 0
    for tile in tiles:
        code |= run_l1(Path(args.data_dir), tile, meteor_policy=args.meteor_policy)
    return code


def cmd_l2(args: argparse.Namespace) -> int:
    from computers.data.tiles import TILES
    from computers.l2.run import run_l2

    tiles = list(TILES) if args.tile == "all" else [args.tile]
    return run_l2(Path(args.data_dir), tiles, meteor_policy=args.meteor_policy)


def cmd_site(args: argparse.Namespace) -> int:
    """Build or serve the static Observatory (Sprint 18). It never calls a model."""
    from computers.observatory.site import build_site

    out = Path(args.out)
    if args.action == "serve":
        import functools
        import http.server

        if not (out / "index.html").is_file():
            print(f"site: {out} has no index.html; run `computers site build` first")
            return 1
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler)
        print(f"Observatory at http://127.0.0.1:{args.port}/ (Ctrl-C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    pull = bool(args.pull and not args.offline)
    client = None
    if pull:
        from computers.data.dasch_client import DaschClient
        from computers.data.snapshot import SnapshotStore

        client = DaschClient(SnapshotStore(args.data_dir), concurrency=1, min_interval=0.9)
    r = build_site(args.data_dir, out, base=args.base, pull=pull, client=client)
    print(f"built {r.cases} case pages ({r.comparators} blink comparators) in {out}; "
          f"{len(r.missing_images)} cases have image notes; manifest {out / 'manifest.json'}")
    return 0


def _snapshot_digest(data_dir: Path) -> str:
    from computers.data.snapshot import SnapshotStore

    return SnapshotStore(data_dir).digest()


def cmd_ml(args: argparse.Namespace) -> int:
    from computers.l1.candidates import TEST_TILES, check_test_tile_allowed
    from computers.ml import datacard, dataset, sequences

    data_dir = Path(args.data_dir)
    if args.action == "build":
        tiles = ["m44", "tcrb"] if args.tile == "dev" else [args.tile]
        by_tile = {}
        for tile in tiles:
            if tile in TEST_TILES:
                why = check_test_tile_allowed()
                if why:
                    print(f"ml: {tile} is the held-out test tile and is not built: {why}")
                    return 1
            stars = dataset.build_tile(data_dir, tile)
            out = data_dir / "sequences" / f"v{sequences.SPEC_VERSION}"
            dataset.save_stars(stars, out / f"tile={tile}.npz")
            (out / "sequence_spec.json").write_text(sequences.spec_json() + "\n")
            by_tile[tile] = stars
            print(f"{tile}: {len(stars)} stars, {sum(len(s) for s in stars):,} rows -> {out / f'tile={tile}.npz'}")
        if args.card:
            from computers.data.snapshot import SnapshotStore

            text = datacard.card_text(by_tile, digest=SnapshotStore(data_dir).digest())
            Path(args.card).write_text(text)
            print(f"wrote {args.card}")
        return 0
    if args.action == "classifier-a":
        try:
            from computers.ml.cutout_clf import train as CA
        except ModuleNotFoundError as exc:
            print(f"ml: {exc}. Install the group with `uv sync --group ml`.")
            return 1
        r = CA.run(data_dir, encoder=args.encoder, epochs=args.epochs, max_train=args.max_train)
        print(CA.format_report(r))
        return 0
    if args.action == "embeddings":
        try:
            from computers.ml.cutout_clf import embeddings as E
        except ModuleNotFoundError as exc:
            print(f"ml: {exc}. Install the group with `uv sync --group ml`.")
            return 1
        r = E.export_embeddings(data_dir, run_name=args.run_name)
        print(f"wrote {r['crops']} validation crops on {r['plates']} plates to {r['path']} "
              f"({r['dimensions']} features, {r['labels']})")
        return 0
    if args.action == "bakeoff":
        from computers.crew import teacher_data as TD
        from computers.ml.verdict_distill import student as S
        from computers.ml.verdict_distill.dataset import load_examples

        path = Path(args.examples) if args.examples else data_dir / "gold" / "teacher" / "v1" / "bakeoff-examples.jsonl"
        if path.is_file():
            examples = load_examples(path)
        else:
            examples = TD.l3_examples(data_dir, per_family=10, seed=0) + TD.l3_examples(data_dir, per_family=10, seed=1)
            TD.write_examples(examples, path)
        if args.limit:
            examples = examples[: args.limit]
        print(f"loading {args.model_repo} for {len(examples)} packets (a missing model is downloaded from Hugging Face)")
        generate_text, tokenizer = S.make_mlx_generator(args.model_repo, adapter_path=args.adapter)
        scored = [e for e in examples if e.split != "train"] if args.adapter else examples
        if not scored:
            scored = examples
        print(f"scoring {len(scored)} packets ({'non-training only' if args.adapter else 'all'})")
        report = S.evaluate(scored, generate_text, tokenizer=tokenizer, model=args.model_repo, say=print)
        report["adapter"] = args.adapter
        report["evaluation_split"] = "validation and test only" if args.adapter else "all packets"
        report["packets_loaded"] = len(examples)
        reports = []
        for name in ("l3bench-judge-v0.json", "l3bench-judge-confirm.json"):
            p = data_dir / "reports" / name
            if p.is_file():
                reports.append(json.loads(p.read_text()))
        if reports:
            teacher = S.parse_teacher_verdicts(*reports)
            report["teacher_agreement"] = S.agreement_with_teacher(report, scored, teacher)
            from computers.ml.verdict_distill.evaluate import evaluate_with_router

            report["router"] = evaluate_with_router(scored, report, teacher)
        out = Path(args.out) if args.out else data_dir / "reports" / "student-bakeoff.json"
        S.save_report(report, out)
        print(f"{report['model']}: schema valid {report['schema_valid_rate']:.3f}, verdict accuracy {report['verdict_accuracy']}, "
              f"cause accuracy {report['cause_accuracy']}, citations {report['citation_valid_rate']:.3f}, "
              f"{report['mean_latency_s']} s/case; teacher agreement {report.get('teacher_agreement')}; wrote {out}")
        return 0
    if args.action == "student-dry-run":
        from computers.ml.verdict_distill import student_train as ST
        from computers.ml.verdict_distill.dataset import load_examples

        root = data_dir / "gold" / "teacher" / "v1"
        examples = load_examples(Path(args.examples) if args.examples else root / "accepted.jsonl")
        rows_path = Path(args.replies) if args.replies else root / "teacher.jsonl"
        rows = [json.loads(line) for line in rows_path.read_text().splitlines() if line.strip()]
        replies = {r["example_id"]: r["reply"] for r in rows if r.get("accepted") and r.get("reply")}
        out = Path(args.out) if args.out else data_dir / "runs" / "student-v0"
        counts = ST.write_lora_data(examples, replies, out / "data")
        report = ST.run_lora_dry_run(args.model_repo, out / "data", out, iters=args.iters)
        report["written"] = counts
        (out / "run_report.json").write_text(json.dumps(report, indent=1) + "\n")
        print(json.dumps(report, indent=1))
        return 0
    if args.action == "direction-flip":
        from computers.ml.direction.run import run_flip
        from computers.ml.verdict_distill import student as S
        from computers.ml.verdict_distill.dataset import load_examples

        root = data_dir / "gold" / "teacher" / "v1"
        examples = load_examples(Path(args.examples) if args.examples else root / "accepted.jsonl")
        if args.limit:
            examples = examples[: args.limit]
        print(f"D2: {len(examples)} pairs, neutral against forceful advocate text, model {args.model_repo}")
        generate_text, tokenizer = S.make_mlx_generator(args.model_repo)
        report = run_flip(examples, generate_text, tokenizer=tokenizer, model=args.model_repo)
        out = Path(args.out) if args.out else data_dir / "reports" / "direction-flip.json"
        S.save_report(report, out)
        print(f"flip rate {report['flip_rate']:.3f}; accuracy {report['accuracy']}; schema valid {report['schema_valid_rate']:.3f}; wrote {out}")
        return 0
    if args.action == "text-embed":
        from computers.ml.text_embed import embed as TE
        from computers.ml.text_embed import resolved as R
        from computers.ml.text_embed import retrieval as TR

        path = Path(args.resolved) if args.resolved else data_dir / "gold" / "resolved.jsonl"
        try:
            cases = R.load_resolved(path, minimum=args.min_cases)
        except R.NotEnoughResolved as exc:
            print(f"text-embed: {exc}")
            return 1
        texts = [TE.canonical_text(c) for c in cases]
        model = TE.TfidfEmbedder().fit(texts)
        vectors = model.encode(texts)
        report = {"model": model.name, "cases": len(cases),
                  "retrieval": TR.retrieval_report([c["candidate_id"] for c in cases], [c["human_cause"] for c in cases], vectors),
                  "example_block8": TR.block8(texts[0], texts, cases, model, k=3, exclude_id=cases[0]["candidate_id"])}
        out = Path(args.out) if args.out else data_dir / "reports" / "text-embed.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1) + "\n")
        print(json.dumps(report, indent=1))
        return 0
    if args.action == "teacher-data":
        from computers.crew import teacher_data as TD
        from computers.ml.verdict_distill.card import write_card
        from computers.ml.verdict_distill.dataset import save_examples, summarise

        examples, skipped = TD.build_examples(data_dir, per_family=args.per_family, seed=args.seed, patrol=args.patrol)
        path = Path(args.examples) if args.examples else data_dir / "gold" / "teacher" / "v1" / "examples.jsonl"
        save_examples(examples, path)
        card = path.parent / "data-card.md"
        write_card(card, examples, snapshot_digest=_snapshot_digest(data_dir))
        s = summarise(examples)
        print(f"wrote {s['examples']} examples to {path}: {s['by_truth']}; skipped {skipped or 'none'}")
        print(f"card {card}; teacher not run")
        return 0
    if args.action in ("train", "eval"):
        try:
            from computers.ml.lc_encdec import report, train
        except ModuleNotFoundError as exc:
            print(f"ml: {exc}. Install the group with `uv sync --group ml`.")
            return 1
        if args.action == "train":
            if not args.config:
                print("ml train needs --config <file>")
                return 2
            cfg = train.load_config(args.config)
            print(f"run directory: {train.run_dir_for(cfg)}")
            train.train(cfg, resume=args.resume)
            return 0
        if not args.run:
            print("ml eval needs --run <run directory>")
            return 2
        result = report.evaluate_run(args.run)
        print(report.format_report(result))
        return 0
    return 2


def cmd_crew(args: argparse.Namespace) -> int:
    try:
        from computers.crew import llm as L
        from computers.crew import spike
    except ModuleNotFoundError as exc:
        print(f"crew: {exc}. Install the group with `uv sync --group crew`.")
        return 1
    import os
    import time

    if args.action == "key":
        return _crew_key()
    if args.action == "run":
        return _crew_run(args)
    if args.action in ("bench-build", "bench-run", "bench-decide"):
        return _crew_bench(args)
    if args.action in ("teacher-run", "teacher-sample", "teacher-score"):
        return _crew_teacher(args)
    if args.action == "plate-shift":
        return _crew_plate_shift(args)
    if args.action == "compare":
        from computers.crew import run as CR

        rep = Path(args.data_dir) / "reports"
        a, b = CR.load_report(rep / "crew-run-nooa.json"), CR.load_report(rep / "crew-run-fallback.json")
        c = CR.compare(a, b)
        (rep / "crew-compare.json").write_text(json.dumps(c, indent=1) + "\n")
        print(CR.format_comparison(c))
        return 0
    data_dir = Path(args.data_dir)
    cfg = L.ModelConfig(args.model, args.provider, args.price_in, args.price_out, max_tokens=args.max_tokens,
                        reasoning={"enabled": False} if args.reasoning == "off" else None)
    cache_dir = Path(args.cache_dir) if args.cache_dir else data_dir / "llm_cache"
    if not os.environ.get(L.KEY_VAR):
        print(f"crew: {L.KEY_VAR} is not set. Set it in the environment and run again (a fully cached run needs no key, and this one is not cached yet).")
        return 1
    packets, reference = spike.select_packets(data_dir, args.n)
    print(f"model {cfg.model} on provider {cfg.provider}; {len(packets)} packets (plus {'1 reference' if reference else 'no reference'}), two paths; "
          f"cap ${L.RunBudget().cap_usd:.2f} per path; cache {cache_dir}")  # fmt: skip
    if not args.yes and input("Proceed with paid calls? [y/N] ").strip().lower() != "y":
        print("not run")
        return 1
    stamp = time.strftime("%Y%m%d-%H%M%S")
    logs: list[Path] = []

    def gateway_for(path: str) -> L.Gateway:
        log = data_dir / "llm_log" / f"spike-{path}-{stamp}.jsonl"
        logs.append(log)
        return L.Gateway(cfg, cache_dir=cache_dir, log_path=log, run_id=f"spike-{path}-{stamp}")

    report = spike.run_paths(packets, gateway_for)
    if reference is not None:
        report["reference"] = spike.run_paths([reference], gateway_for)
    out = data_dir / "reports"
    out.mkdir(parents=True, exist_ok=True)
    (out / "crew-spike.json").write_text(json.dumps(report, indent=1, default=str) + "\n")
    text = spike.format_report(report)
    if "reference" in report:
        text += "\n\nReference (T CrB 1946 eruption, not counted):\n" + spike.format_report(report["reference"])
    (out / "crew-spike.txt").write_text(text + "\n")
    print(text)
    if args.fixtures:
        spike.save_packets([*packets, *([reference] if reference else [])], Path(args.fixtures) / "packets")
        n = spike.write_fixtures(cache_dir, logs, args.fixtures)
        print(f"wrote {n} cached responses and the packets to {args.fixtures}")
    return 0


def _key_or_offline(args: argparse.Namespace) -> bool:
    """True when the run may start: the key is in this process's environment, or --offline asks for saved responses only."""
    import os

    from computers.crew import llm as L

    if os.environ.get(L.KEY_VAR) or getattr(args, "offline", False):
        if not os.environ.get(L.KEY_VAR):
            print(f"offline: {L.KEY_VAR} is not set, so only saved responses are used; any other call is recorded as refused")
        return True
    print(
        f"crew: {L.KEY_VAR} is not set in this terminal, so no model call can be made, and nothing was run.\n"
        f"  Check it with:  uv run --group crew computers crew key\n"
        f"  Set it in this same terminal with:  export {L.KEY_VAR}='sk-or-...'  (export, not just an assignment)\n"
        f"  Or add --offline to replay saved responses only."
    )
    return False


def _crew_key() -> int:
    """Whether this process sees the key, and whether OpenRouter accepts it. Never prints the key."""
    import os

    from computers.crew import llm as L

    key = os.environ.get(L.KEY_VAR, "")
    if not key:
        print(f"{L.KEY_VAR}: NOT visible to this process.")
        print(f"  In the terminal where you run the commands:  export {L.KEY_VAR}='sk-or-...'")
        print("  Then run this check again in that same terminal. A line without `export` sets it for the shell only, not for uv.")
        return 1
    print(f"{L.KEY_VAR}: visible to this process ({len(key)} characters, starts with {key[:6]!r}).")
    status, info = L.key_info(key)
    if status == 200:
        d = info.get("data", info) if isinstance(info, dict) else {}
        print(f"OpenRouter accepts it. Label {d.get('label')!r}, used ${float(d.get('usage') or 0):.2f}, limit "
              f"{'none' if d.get('limit') is None else '$' + format(float(d['limit']), '.2f')}, "
              f"remaining {'n/a' if d.get('limit_remaining') is None else '$' + format(float(d['limit_remaining']), '.2f')}.")  # fmt: skip
        if d.get("limit") is None:
            print("  Consider setting a spend limit on this key in the OpenRouter dashboard.")
        return 0
    print(f"OpenRouter refused it (HTTP {status}). Check the key in the dashboard; it may be revoked or mistyped.")
    return 1


def _teacher_paths(data_dir: Path) -> dict[str, Path]:
    root = data_dir / "gold" / "teacher" / "v1"
    return {"root": root, "examples": root / "examples.jsonl", "rows": root / "teacher.jsonl",
            "accepted": root / "accepted.jsonl", "card": root / "data-card.md", "verify": root / "verify.jsonl",
            "verification": root / "verification.json", "report": data_dir / "reports" / "teacher-run.json"}  # fmt: skip


def _crew_teacher(args: argparse.Namespace) -> int:
    from computers.crew import llm as L
    from computers.crew import teacher as T
    from computers.ml.verdict_distill.card import write_card
    from computers.ml.verdict_distill.dataset import load_examples, save_examples, summarise
    from computers.ml.verdict_distill.format import render_training_example, token_lengths

    data_dir = Path(args.data_dir)
    paths = _teacher_paths(data_dir)
    if args.action == "teacher-score":
        if not paths["verify"].is_file():
            print(f"crew: {paths['verify']} is missing; run `computers crew teacher-sample` first")
            return 1
        rows = [json.loads(line) for line in paths["verify"].read_text().splitlines() if line.strip()]
        result = T.score_verification(rows)
        paths["verification"].write_text(json.dumps(result, indent=1) + "\n")
        print(json.dumps(result, indent=1))
        if result.get("verified") and paths["examples"].is_file() and paths["rows"].is_file():
            examples = load_examples(paths["examples"])
            accepted = load_examples(paths["accepted"]) if paths["accepted"].is_file() else examples
            write_card(paths["card"], accepted, teacher=json.loads(paths["report"].read_text()) if paths["report"].is_file() else None,
                       verification=result, snapshot_digest=_snapshot_digest(data_dir))
        return 0 if result.get("verified") else 1
    if args.action == "teacher-sample":
        if not paths["examples"].is_file() or not paths["rows"].is_file():
            print("crew: no teacher run yet; run `computers crew teacher-run` first")
            return 1
        if paths["verify"].exists() and not args.force:
            print(f"crew: {paths['verify']} exists; a person may have filled it. Use --force to replace it")
            return 1
        examples = load_examples(paths["examples"])
        rows = [json.loads(line) for line in paths["rows"].read_text().splitlines() if line.strip()]
        sample = T.sample_verification(examples, {"rows": rows}, n=args.sample_n, seed=args.seed)
        paths["verify"].parent.mkdir(parents=True, exist_ok=True)
        paths["verify"].write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in sample))
        print(f"wrote {len(sample)} rows to {paths['verify']}; fill human_verdict, human_cause and human_note, then run teacher-score")
        return 0
    # teacher-run
    if not _key_or_offline(args):
        return 1
    if not paths["examples"].is_file():
        print(f"crew: {paths['examples']} is missing; run `computers ml teacher-data` first")
        return 1
    examples = load_examples(paths["examples"])
    est = T.estimate_cost(len(examples))
    print(f"teacher pass: {len(examples)} examples, prompt cannon_v1, no block 2, model {args.model}; "
          f"estimated ${est:.2f} before the cache, cap ${args.cap:.2f}")  # fmt: skip
    if est > args.cap and not getattr(args, "offline", False):
        print("crew: the estimate is above the cap; raise --cap or reduce the example set")
        return 1
    if not args.yes and input("Proceed with paid calls? [y/N] ").strip().lower() != "y":
        print("not run")
        return 1
    cfg = L.ModelConfig(args.model, args.provider, args.price_in, args.price_out, max_tokens=args.max_tokens,
                        reasoning={"enabled": False} if args.reasoning == "off" else None)  # fmt: skip
    cache_dir = Path(args.cache_dir) if args.cache_dir else data_dir / "llm_cache"
    report = T.run_teacher(examples, cfg=cfg, cache_dir=cache_dir, log_path=data_dir / "llm_log" / "teacher.jsonl",
                           base=args.base, budget=L.RunBudget(cap_usd=args.cap), concurrency=args.concurrency)
    paths["root"].mkdir(parents=True, exist_ok=True)
    T.save_rows(report["rows"], paths["rows"])
    accepted = T.accepted_examples(examples, report)
    save_examples(accepted, paths["accepted"])
    tokenizer = None
    if args.tokenizer:
        try:
            from transformers import AutoTokenizer

            tokenizer = AutoTokenizer.from_pretrained(args.tokenizer)
        except ModuleNotFoundError:
            print("crew: --tokenizer needs the `transformers` package; install it or omit the flag")
            return 1
    replies = {r["example_id"]: r["reply"] for r in report["rows"] if r["accepted"]}
    texts = [render_training_example(e, replies[e.example_id], tokenizer) for e in accepted]
    verification = json.loads(paths["verification"].read_text()) if paths["verification"].is_file() else None
    write_card(paths["card"], accepted, teacher={k: v for k, v in report.items() if k != "rows"}, verification=verification,
               snapshot_digest=_snapshot_digest(data_dir), token_lengths=token_lengths(texts, tokenizer),
               tokenizer_name=args.tokenizer or "a character estimate, not a tokenizer")
    summary = {k: v for k, v in report.items() if k != "rows"}
    paths["report"].parent.mkdir(parents=True, exist_ok=True)
    paths["report"].write_text(json.dumps(summary, indent=1) + "\n")
    s = summarise(accepted)
    print(f"accepted {report['accepted']} of {report['examples']} ({report['reasons']}); "
          f"wrote {s['by_truth']} to {paths['accepted']}; cost ${report['cost_usd']:.4f}")  # fmt: skip
    print(f"card {paths['card']}; next: `computers crew teacher-sample`")
    return 0


def _crew_plate_shift(args: argparse.Namespace) -> int:
    from computers.crew import plate_shift as P

    data_dir = Path(args.data_dir)
    paths = [args.cases] if args.cases else None
    report = P.report(data_dir, case_paths=paths, base=args.base)
    out = data_dir / "reports" / "plate-shift.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    for name, s in report["case_sets"].items():
        print(name)
        for group, row in s.items():
            print(f"  {group}: {row['hit_cases']} of {row['cases']} cases, {row['hit_plates']} plates")
    p = report["patrol"]
    print(f"patrol ({p['base']}): {p['hit_cases']} of {p['candidates']} candidates, {p['hit_plates']} plates")
    for h in p["hits"][:10]:
        print(f"  {h['candidate_id']} {h['tile']} {h['ref_number']} {h['event_kind']} {h['verdict']}: {[x['plate'] for x in h['hits']]}")
    print(f"wrote {out}; no trigger was rejected")
    return 0


def _crew_bench(args: argparse.Namespace) -> int:

    from computers.crew import l3bench as B
    from computers.crew import llm as L
    from computers.data.snapshot import SnapshotStore

    data_dir = Path(args.data_dir)
    path = Path(args.cases) if args.cases else data_dir / "gold" / "l3bench" / B.VERSION / "cases.json"
    rep = data_dir / "reports"
    if args.action == "bench-decide":
        if not args.confirm_report:
            print("crew: bench-decide needs --confirm-report NAME (the report of the confirmation set)")
            return 1
        v0, conf = (json.loads((rep / f"{n}.json").read_text()) for n in (args.report, args.confirm_report))
        d = B.decide(v0, conf)
        (rep / f"{args.report}-decision.json").write_text(json.dumps(d, indent=1) + "\n")
        print("\n".join(d["reasons"]) + f"\ndefault arm after this decision: {d['default_arm']}")
        return 0
    if args.action == "bench-build":
        exclude: set[str] = set()
        if args.exclude:
            exclude = {c.case_id for c in B.load_cases(args.exclude) if c.group == "injected"}
            print(f"excluding the {len(exclude)} injected cases of {args.exclude}")
        if path.exists() and not args.yes:
            print(f"crew: {path} exists; add --yes to replace it")
            return 1
        info: dict = {}
        cases = B.build_cases(data_dir, per_family=args.per_family, seed=args.seed, exclude=exclude, info=info, say=print)
        B.save_cases(cases, path, seed=args.seed, per_family=args.per_family, snapshot_digest=SnapshotStore(data_dir).digest(),
                     excluded_from=args.exclude, build_info=info)  # fmt: skip
        print(f"wrote {len(cases)} cases to {path}")
        return 0
    if not _key_or_offline(args):
        return 1
    if not path.is_file():
        print(f"crew: {path} is missing; run `computers crew bench-build` first")
        return 1
    cases = B.load_cases(path)
    arms = tuple(a for a in args.arms.split(",") if a)
    blocks = tuple(int(b) for b in args.blocks.split(",") if b)
    variants = tuple(v for v in args.judge_variants.split(",") if v)
    cfg = L.ModelConfig(args.model, args.provider, args.price_in, args.price_out, max_tokens=args.max_tokens,
                        reasoning={"enabled": False} if args.reasoning == "off" else None)  # fmt: skip
    cache_dir = Path(args.cache_dir) if args.cache_dir else data_dir / "llm_cache"
    print(f"L3 benchmark on {args.base}: {len(cases)} cases from {path}, arms {arms}, blocks {blocks}, judge prompts {variants or 'base only'}; "
          f"model {cfg.model} via {cfg.provider}; estimated ${B.estimate_cost(len(cases), arms, blocks, variants):.2f} before the cache, "
          f"cap ${L.RunBudget().cap_usd:.2f}; report {rep / args.report}.txt")  # fmt: skip
    if not args.yes and input("Proceed? [y/N] ").strip().lower() != "y":
        print("not run")
        return 1
    log = data_dir / "llm_log" / f"l3bench-{args.base}.jsonl"
    r = B.run_bench(cases, cfg=cfg, cache_dir=cache_dir, log_path=log, arms=arms, blocks=blocks, judge_variants=variants,
                    base=args.base, concurrency=args.concurrency, say=print)  # fmt: skip
    r["cases_path"] = str(path)
    rep.mkdir(parents=True, exist_ok=True)
    (rep / f"{args.report}.json").write_text(json.dumps(r, indent=1) + "\n")
    text = B.format_report(r)
    (rep / f"{args.report}.txt").write_text(text + "\n")
    print(text)
    if args.fixtures:
        from computers.crew import spike

        n = spike.write_fixtures(cache_dir, [log], args.fixtures)
        print(f"copied {n} cached responses to {args.fixtures}")
    return 0


def _crew_run(args: argparse.Namespace) -> int:

    from computers.crew import fleming
    from computers.crew import llm as L
    from computers.crew import run as CR
    from computers.data.snapshot import SnapshotStore

    if not _key_or_offline(args):
        return 1
    data_dir = Path(args.data_dir)
    cfg = L.ModelConfig(args.model, args.provider, args.price_in, args.price_out, max_tokens=args.max_tokens,
                        reasoning={"enabled": False} if args.reasoning == "off" else None)  # fmt: skip
    cache_dir = Path(args.cache_dir) if args.cache_dir else data_dir / "llm_cache"
    cands = fleming.select(data_dir, args.n)
    print(f"crew run on {args.base}, arm {args.arm}, Cannon prompt {args.judge_variant}, packet blocks removed "
          f"{() if args.full_packet else CR.DROP_BLOCKS_DEFAULT}: {len(cands)} candidates ({sum(c.reference for c in cands)} references), "
          f"model {cfg.model} via {cfg.provider}, cap ${L.RunBudget().cap_usd:.2f}, cache {cache_dir}")  # fmt: skip
    if not args.yes and input("Proceed? [y/N] ").strip().lower() != "y":
        print("not run")
        return 1
    r = CR.run_crew(cands, base=args.base, cfg=cfg, out_dir=data_dir / "gold" / "case_files", cache_dir=cache_dir,
                    log_path=data_dir / "llm_log" / f"crew-{args.base}.jsonl", snapshot_digest=SnapshotStore(data_dir).digest(),
                    concurrency=args.concurrency, review_queue=data_dir / "gold" / "review_queue.jsonl", arm=args.arm,
                    judge_variant=None if args.judge_variant == "base" else args.judge_variant,
                    drop_blocks=() if args.full_packet else CR.DROP_BLOCKS_DEFAULT)  # fmt: skip
    rep = data_dir / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    (rep / f"crew-run-{args.base}.json").write_text(json.dumps(r, indent=1) + "\n")
    print(CR.format_report(r))
    if args.fixtures:
        from computers.crew import spike

        spike.save_packets([c.packet for c in cands], Path(args.fixtures) / "packets")
        n = spike.write_fixtures(cache_dir, [data_dir / "llm_log" / f"crew-{args.base}.jsonl"], args.fixtures)
        print(f"copied {n} cached responses and the packets to {args.fixtures}")
    return 0


def cmd_cutouts(args: argparse.Namespace) -> int:
    from computers import __version__
    from computers.data import schemas, silver
    from computers.data.dasch_client import DaschClient
    from computers.data.snapshot import SnapshotStore
    from computers.l2 import cutouts as C

    data_dir = Path(args.data_dir)
    plan_path = data_dir / "gold" / "review" / f"cutout-plan-v{C.PLAN_VERSION}.json"
    train_path = data_dir / "gold" / "review" / "cutout-plan-train-v1.json"
    if args.action == "plan-train":
        if not plan_path.is_file():
            print(f"cutouts: {plan_path} is missing; the training plan must avoid the gold plan's plates")
            return 1
        plan = C.plan_training_cutouts(data_dir, C.load_plan(plan_path), total=args.total, say=print)
        C.save_plan(plan, train_path)
        print(f"wrote {len(plan)} training cutouts to {train_path}")
        return 0
    if args.train:
        plan_path = train_path
    if args.action == "plan":
        plan = C.plan_cutouts(data_dir, total=args.total, say=print)
        C.save_plan(plan, plan_path)
        print(f"wrote {len(plan)} planned cutouts to {plan_path}")
        return 0
    if not plan_path.is_file():
        print(f"cutouts: {plan_path} is missing; run `computers cutouts plan` first")
        return 1
    plan = C.load_plan(plan_path)
    store = SnapshotStore(data_dir, client_version=f"computers/{__version__}")
    if args.action == "pull":
        client = DaschClient(store, concurrency=args.concurrency)
        print(f"pulling {len(plan)} cutouts on the {client.api_mode} API at concurrency {args.concurrency} (stored ones are not fetched again)")
        r = C.pull_cutouts(plan, client, say=print)
        print(f"ok {r['ok']} of {r['planned']}, failed {len(r['failed'])}")
        for f in r["failed"][:10]:
            print(f"  {f['exposure_id']}: {f['error']}")
        return 0 if not r["failed"] else 1

    class NoNetwork:
        def request(self, *a, **k):
            raise OSError("offline: crops are built from stored cutouts only")

    client = DaschClient(store, transport=NoNetwork(), concurrency=1)
    from computers.data.dasch_client import RetryPolicy

    client.policy = RetryPolicy(max_attempts=1)
    if args.action == "crops":
        table = C.build_crops(data_dir, plan, client, say=print)
        out = silver.silver_path(data_dir, "cutouts", "train" if args.train else "dev")
        silver.write_table("cutouts", table, out, snapshot_digest=store.digest())
        print(f"wrote {table.num_rows} crops to {out}")
        return 0
    if not silver.silver_path(data_dir, "cutouts", "dev").is_file():
        print("cutouts: no crops yet; run `computers cutouts crops` first")
        return 1
    if args.action == "pool":
        table = silver.read_table(silver.silver_path(data_dir, "cutouts", "dev"))
        schemas.validate("cutouts", table)
        pool = C.build_pool(table, plan, target=args.target, seed=args.seed)
        path = data_dir / "gold" / "review" / f"pool-v{C.PLAN_VERSION}.json"
        path.write_text(json.dumps({"version": C.PLAN_VERSION, "seed": args.seed, "items": pool}, indent=1) + "\n")
        print(f"wrote a pool of {len(pool)} crops to {path}")
        return 0
    if args.action == "card":
        table = silver.read_table(silver.silver_path(data_dir, "cutouts", "dev"))
        pool_path = data_dir / "gold" / "review" / f"pool-v{C.PLAN_VERSION}.json"
        pool = json.loads(pool_path.read_text())["items"] if pool_path.is_file() else []
        lab = silver.silver_path(data_dir, "labels", "gold")
        labels = silver.read_table(lab) if lab.is_file() else None
        Path("docs/data-cards/crops-v1.md").write_text(C.card_text(table, pool, plan, labels, digest=store.digest()))
        print("wrote docs/data-cards/crops-v1.md")
        return 0
    return 2


def cmd_review(args: argparse.Namespace) -> int:
    from computers.data import silver
    from computers.review.labels import compile_labels

    data_dir = Path(args.data_dir)
    if args.action == "serve":
        from computers.review.server import ReviewApp, make_server

        app = ReviewApp(data_dir, args.labeller)
        if not app.pool:
            print("review: no gold pool yet; run `computers cutouts pool` first (crops can still be graded under Verdicts)")
        srv = make_server(app, args.port)
        print(f"review UI on http://127.0.0.1:{args.port}/ for labeller {args.labeller!r}; {app.progress()['labelled']} of "
              f"{len(app.pool)} pool crops labelled. Ctrl-C to stop; every label is already saved.")  # fmt: skip
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("stopped")
        finally:
            srv.server_close()
        return 0
    table, counts = compile_labels(data_dir / "gold" / "labels.jsonl")
    out = silver.silver_path(data_dir, "labels", "gold")
    silver.write_table("labels", table, out, snapshot_digest="labels")
    print(f"wrote {counts['labels']} labels to {out} ({counts['lines']} lines, {counts['retractions']} retractions, {counts['torn']} torn)")
    return 0


def cmd_plates(args: argparse.Namespace) -> int:
    from computers.data import plates

    print(plates.report_text(plates.load_report(Path(args.data_dir))))
    return 0


def _concurrency(text: str) -> int:
    n = int(text)
    if not 1 <= n <= 4:
        raise argparse.ArgumentTypeError("concurrency must be between 1 and 4")
    return n


def _positive(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="computers",
        description="Patrol Harvard plate lightcurves for stars that faded or flared.",
    )
    parser.add_argument("--version", action="version", version=f"computers {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_schema = sub.add_parser("schema", help="table schemas: lock, docs, check")
    p_schema.add_argument("action", choices=["lock", "docs", "check"])
    p_schema.add_argument("--root", default=".", help="repo root (default: current directory)")
    p_schema.set_defaults(func=cmd_schema)

    p_thr = sub.add_parser("thresholds", help="check thresholds against their decision records")
    p_thr.add_argument("action", choices=["check"])
    p_thr.add_argument("--root", default=".", help="repo root (default: current directory)")
    p_thr.set_defaults(func=cmd_thresholds)

    p_pull = sub.add_parser(
        "pull", help="pull a tile from DASCH into the snapshot store and silver tables"
    )
    p_pull.add_argument("--tile", required=True, choices=["m44", "tcrb", "tabby", "all"])
    p_pull.add_argument(
        "--stage",
        default="all",
        choices=["catalog", "exposures", "lightcurves", "neighbours", "all"],
        help="which stage to run (default: all, in order)",
    )
    p_pull.add_argument(
        "--pilot",
        action="store_true",
        help="lightcurves for a subset stratified by magnitude when the tile has more than --max-stars",
    )
    p_pull.add_argument("--max-stars", type=_positive, default=2000)
    p_pull.add_argument(
        "--concurrency", type=_concurrency, default=3, help="requests in flight, 1 to 4 (default 3)"
    )
    p_pull.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_pull.set_defaults(func=cmd_pull)

    p_vsx = sub.add_parser("vsx", help="known variables (VSX) for a tile and the cross-match")
    p_vsx.add_argument("action", choices=["pull"])
    p_vsx.add_argument("--tile", required=True, choices=["m44", "tcrb", "tabby", "all"])
    p_vsx.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_vsx.set_defaults(func=cmd_vsx)

    p_rel = sub.add_parser("release", help="prepare the local release bundle, replay the L3 numbers, or run the release checks")
    p_rel.add_argument("action", choices=["prepare", "reproduce", "check"])
    p_rel.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_rel.set_defaults(func=cmd_release)
    p_bench = sub.add_parser("bench", help="the Leavitt Set: build, check, freeze, run, l1, triggers, l2, tabby, history, --smoke")
    p_bench.add_argument("action", nargs="?", choices=["build", "check", "freeze", "run", "l1", "triggers", "l2", "tabby", "history"])
    p_bench.add_argument("--out", default="docs/bench-history.md", help="for `history`: the Markdown file to write")
    p_bench.add_argument("--reuse", action="store_true", help="for `l2`: reuse the saved dev pass")
    p_bench.add_argument("--smoke", action="store_true", help="a 2-minute subset on the dev split")
    p_bench.add_argument("--split", choices=["dev", "test"], default="dev", help="for `run` (test needs a frozen set)")
    p_bench.add_argument("--quick", action="store_true", help="for `triggers`: skip the sweeps and ablations")
    p_bench.add_argument("--decision", help="for `freeze`: the decision file that records your approval")
    p_bench.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_bench.set_defaults(func=cmd_bench)

    p_l1 = sub.add_parser("l1", help="run L1 (cleaning, detrending, triggers) over a tile")
    p_l1.add_argument("action", choices=["run"])
    p_l1.add_argument("--tile", required=True, choices=["m44", "tcrb", "tabby", "all"])
    p_l1.add_argument("--meteor-policy", choices=["reject", "keep"], default="reject")
    p_l1.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_l1.set_defaults(func=cmd_l1)

    p_l2 = sub.add_parser("l2", help="score L1 candidates with the ranker and choose the stars for L3")
    p_l2.add_argument("action", choices=["run"])
    p_l2.add_argument("--tile", required=True, choices=["m44", "tcrb", "tabby", "all"])
    p_l2.add_argument("--meteor-policy", choices=["reject", "keep"], default="reject")
    p_l2.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_l2.set_defaults(func=cmd_l2)

    p_site = sub.add_parser("site", help="the Observatory: a static site from the case files")
    p_site.add_argument("action", choices=["build", "serve"])
    p_site.add_argument("--base", choices=["nooa", "fallback"], default="nooa", help="which case-file set to publish")
    p_site.add_argument("--pull", action="store_true", help="fetch missing event cutouts and modern images through the snapshot store")
    p_site.add_argument("--offline", action="store_true", help="never use the network, even with --pull")
    p_site.add_argument("--out", default="apps/observatory/dist", help="output directory (default: apps/observatory/dist)")
    p_site.add_argument("--port", type=int, default=8766, help="for `serve`")
    p_site.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_site.set_defaults(func=cmd_site)
    p_ml = sub.add_parser("ml", help="E1 lightcurve model: build the sequence dataset")
    p_ml.add_argument("action", choices=["build", "train", "eval", "classifier-a", "embeddings", "teacher-data", "bakeoff",
                                            "student-dry-run", "direction-flip", "text-embed"])
    p_ml.add_argument("--encoder", default="convnext_tiny", help="for `classifier-a`: convnext_tiny (ImageNet weights) or tiny (tests)")
    p_ml.add_argument("--epochs", type=int, default=8, help="for `classifier-a`")
    p_ml.add_argument("--max-train", type=int, default=None, help="for `classifier-a`: cap on training crops")
    p_ml.add_argument("--run-name", default="classifier-a-v0", help="for `embeddings`: the trained run to export")
    p_ml.add_argument("--per-family", type=int, default=10, help="for `teacher-data`: injected examples per family")
    p_ml.add_argument("--seed", type=int, default=0, help="for `teacher-data`")
    p_ml.add_argument("--patrol", type=int, default=0, help="for `teacher-data`: unknown-truth patrol packets")
    p_ml.add_argument("--examples", help="for `teacher-data`: output JSONL (default data/gold/teacher/v1/examples.jsonl)")
    p_ml.add_argument("--model-repo", default="unsloth/gemma-4-E4B-it-UD-MLX-4bit", help="for `bakeoff` and `student-dry-run`")
    p_ml.add_argument("--adapter", help="for `bakeoff`: a LoRA adapter directory to evaluate")
    p_ml.add_argument("--resolved", help="for `text-embed`: JSONL of human-confirmed resolved cases")
    p_ml.add_argument("--min-cases", type=int, default=200, help="for `text-embed`: the human-resolved gate")
    p_ml.add_argument("--limit", type=int, default=0, help="for `bakeoff`: only the first N packets")
    p_ml.add_argument("--replies", help="for `student-dry-run`: the teacher rows JSONL (default data/gold/teacher/v1/teacher.jsonl)")
    p_ml.add_argument("--iters", type=int, default=20, help="for `student-dry-run`: LoRA iterations")
    p_ml.add_argument("--out", help="for `bakeoff`, `student-dry-run` and `teacher-data`: output path")
    p_ml.add_argument("--config", help="for `train`: the run's config file")
    p_ml.add_argument("--resume", action="store_true", help="for `train`: continue from the last checkpoint")
    p_ml.add_argument("--run", help="for `eval`: a run directory")
    p_ml.add_argument("--tile", default="dev", choices=["dev", "m44", "tcrb", "tabby"])
    p_ml.add_argument("--card", help="write the data card to this path")
    p_ml.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_ml.set_defaults(func=cmd_ml)

    p_crew = sub.add_parser("crew", help="the crew: spike (Maury only), run (the full debate on N candidates), compare (the two bases)")
    p_crew.add_argument("action", choices=["key", "spike", "run", "compare", "bench-build", "bench-run", "bench-decide",
                                            "teacher-run", "teacher-sample", "teacher-score", "plate-shift"])
    p_crew.add_argument("--offline", action="store_true", help="for `run` and `bench-run`: saved responses only, no key needed")
    p_crew.add_argument("--arms", default="judge,skeptic,full", help="for `bench-run`")
    p_crew.add_argument("--blocks", default="2,3,4,9", help="for `bench-run`: blocks removed one at a time from the judge arm")
    p_crew.add_argument("--judge-variants", default="", help="for `bench-run`: Cannon prompt variants (v1,v2), each alone and without each block")
    p_crew.add_argument("--cases", help="for `bench-build` (written) and `bench-run` (read): default data/gold/l3bench/v0/cases.json")
    p_crew.add_argument("--exclude", help="for `bench-build`: a case file whose injected cases the new set may not reuse")
    p_crew.add_argument("--report", default="l3bench", help="for `bench-run` and `bench-decide`: report name under data/reports")
    p_crew.add_argument("--confirm-report", help="for `bench-decide`: the report of the confirmation set (record 0017)")
    p_crew.add_argument("--cap", type=float, default=2.0, help="for `teacher-run`: hard cap in US dollars (default: the run cap)")
    p_crew.add_argument("--tokenizer", help="for `teacher-run`: a Hugging Face tokenizer for length measurement")
    p_crew.add_argument("--force", action="store_true", help="for `teacher-sample`: replace an existing hand-check sheet")
    p_crew.add_argument("--sample-n", type=int, default=200, help="for `teacher-sample`: rows in the hand-check sheet")
    p_crew.add_argument("--per-family", type=int, default=10, help="for `bench-build`")
    p_crew.add_argument("--seed", type=int, default=0, help="for `bench-build`")
    p_crew.add_argument("--base", choices=["nooa", "fallback"], default="nooa", help="for `run`")
    p_crew.add_argument("--arm", choices=["judge", "skeptic", "full"], default="judge",
                        help="for `run`: judge (default since Sprint 10: Cannon decides alone; Maury and Payne argue for the case file only), skeptic, or the full debate")
    p_crew.add_argument("--judge-variant", choices=["base", "v1", "v2"], default="v1",
                        help="for `run`: Cannon's prompt; v1 is the default since record 0017, base is the Sprint 9 prompt")
    p_crew.add_argument("--full-packet", action="store_true",
                        help="for `run`: keep block 2 (the century summary) in the packet; the default removes it (record 0017)")
    p_crew.add_argument("--concurrency", type=int, default=4, help="for `run`: candidates judged at once")
    p_crew.add_argument("--model", default="anthropic/claude-haiku-5.5")
    p_crew.add_argument("--provider", default="anthropic", help="the OpenRouter provider tag to pin")
    p_crew.add_argument("--price-in", type=float, default=0.10, help="US dollars per million input tokens, used if a reply reports no cost")
    p_crew.add_argument("--price-out", type=float, default=0.50)
    p_crew.add_argument("--n", type=int, default=10)
    p_crew.add_argument("--max-tokens", type=int, default=4000, help="reply limit; the first live run used 1500 and some replies hit it")
    p_crew.add_argument("--reasoning", choices=["default", "off"], default="default", help="off sends reasoning {enabled: false} to OpenRouter")
    p_crew.add_argument("--cache-dir", help="response cache (default data/llm_cache)")
    p_crew.add_argument("--fixtures", help="copy the packets and the responses of this run here (tests/golden/llm)")
    p_crew.add_argument("--yes", action="store_true", help="do not ask before the paid calls; for `bench-build`, replace an existing case file")
    p_crew.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_crew.set_defaults(func=cmd_crew)

    p_cut = sub.add_parser("cutouts", help="DASCH cutouts: plan, pull, crops, pool (the gold labelling pool)")
    p_cut.add_argument("action", choices=["plan", "plan-train", "pull", "crops", "pool", "card"])
    p_cut.add_argument("--train", action="store_true", help="for `pull` and `crops`: use the training plan (plates disjoint from the gold pool)")
    p_cut.add_argument("--total", type=int, default=150, help="for `plan`: cutouts to plan")
    p_cut.add_argument("--concurrency", type=int, default=1, help="for `pull`: 1 on the public API, up to 3 with a Starglass key")
    p_cut.add_argument("--target", type=int, default=2000, help="for `pool`: crops in the gold pool")
    p_cut.add_argument("--seed", type=int, default=0)
    p_cut.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_cut.set_defaults(func=cmd_cutouts)

    p_rev = sub.add_parser("review", help="the local review UI: serve it, or compile the label log to the labels table")
    p_rev.add_argument("action", choices=["serve", "labels"])
    p_rev.add_argument("--port", type=int, default=8765)
    p_rev.add_argument("--labeller", default=__import__("os").environ.get("USER", "me"), help="your name on every label (default: $USER)")
    p_rev.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_rev.set_defaults(func=cmd_review)

    p_plates = sub.add_parser("plates", help="plates shared between tiles, from the exposures tables")
    p_plates.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_plates.set_defaults(func=cmd_plates)

    p_snap = sub.add_parser("snapshot", help="raw snapshot store: probe, verify, digest, status")
    p_snap.add_argument("action", choices=["probe", "verify", "digest", "status"])
    p_snap.add_argument("--data-dir", default="data", help="data directory (default: ./data)")
    p_snap.set_defaults(func=cmd_snapshot)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return 0
    return int(func(args))


if __name__ == "__main__":
    raise SystemExit(main())
