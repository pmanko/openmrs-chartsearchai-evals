"""Standalone CLI (`chartsearchai-eval`) for OpenMRS ChartSearchAI evaluations."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

from clinical_eval_core.adjudicate import run_adjudication
from clinical_eval_core.citations import score_run
from clinical_eval_core.concurrency import run_concurrency_benchmark
from clinical_eval_core.execution import validate_execution_contract
from clinical_eval_core.expectations import check_run
from clinical_eval_core.judge_runner import run_judge_command
from clinical_eval_core.models import load_comparison_set, load_scenario
from clinical_eval_core.report import build_report
from clinical_eval_core.resolver import resolve_backends
from clinical_eval_core.runner import run_comparison
from clinical_eval_core.sources import load_chart_fixtures
from clinical_eval_core.transports import OpenAICompatibleClient

from . import register_chartsearchai_transport
from .defaults import (
    DEFAULT_BASE_URL,
    DEFAULT_CLINICAL_ACCOUNTS,
    DEFAULT_COMPARISON_SET,
    DEFAULT_CONCURRENCY_OUTPUT_DIR,
    DEFAULT_DATASET_ID,
    DEFAULT_DATASET_VERSION,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_REFERENCE_DATE,
    DEFAULT_SCHEMA_MAPPING_VERSION,
    resolve_arm_metadata,
    resolve_data_root,
)
from .transport import ChartSearchAiTransport, OpenMrsGlobalPropertyGuard


def _resolve_run_dir(args: argparse.Namespace) -> Path:
    if getattr(args, "run_dir", None):
        return Path(args.run_dir)
    if getattr(args, "run_id", None):
        return Path(args.output_dir) / args.run_id
    raise SystemExit("Pass either <run_id> or --run-dir PATH.")


def _check_one(comparison_set_id: str, data_root: Path) -> tuple[str, int, str]:
    cset = load_comparison_set(data_root / "comparison_sets" / f"{comparison_set_id}.json")
    backends = resolve_backends(cset.backend_ids, data_root / "backends.json")
    validate_execution_contract(cset, backends)
    charts_by_uuid = load_chart_fixtures(data_root / "charts")
    for sid in cset.scenario_ids:
        scenario = load_scenario(data_root / "scenarios" / f"{sid}.json")
        if scenario.patient_ref not in charts_by_uuid:
            raise ValueError(
                f"scenario {scenario.id!r} references patient {scenario.patient_ref!r} without a chart fixture under {data_root / 'charts'}"
            )
    arm_meta = resolve_arm_metadata(data_root, comparison_set_id) or {}
    missing_cards = [b.id for b in backends if b.id not in arm_meta]
    if missing_cards:
        raise ValueError(
            f"comparison set {comparison_set_id!r} backend(s) missing arm metadata: {', '.join(missing_cards)}"
        )
    return cset.transport, len(backends), str(len(cset.scenario_ids))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chartsearchai-eval",
        description="Standalone OpenMRS ChartSearchAI evaluation runner and pack CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ver = sub.add_parser("verify", help="Verify scenario pack integrity and hygiene")
    ver.add_argument("--data-root", help="Evaluation pack root directory")

    seed = sub.add_parser("seed", help="Seed curated demo slice into OpenMRS MariaDB")
    seed.add_argument("seed_args", nargs=argparse.REMAINDER, help="Arguments passed to seed_demo_slice.py")

    chk = sub.add_parser("check", help="Validate comparison set(s), arm metadata, and scenarios")
    chk.add_argument("comparison_set", nargs="?", default=DEFAULT_COMPARISON_SET)
    chk.add_argument("--all", action="store_true", help="Check every comparison set under comparison_sets/")
    chk.add_argument("--data-root", help="Evaluation pack root directory")

    run = sub.add_parser("run", help="Run a comparison set against OpenMRS ChartSearchAI or OpenAI-compatible endpoints")
    run.add_argument("comparison_set", nargs="?", default=DEFAULT_COMPARISON_SET)
    run.add_argument("--data-root", help="Evaluation pack root directory")
    run.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    run.add_argument("--base-url", default=None, help=f"OpenMRS base URL (default: {DEFAULT_BASE_URL})")
    run.add_argument("--user", default=None, help="OpenMRS REST username (default: admin)")
    run.add_argument("--password", default=None, help="OpenMRS REST password")
    run.add_argument("--reference-date", default=DEFAULT_REFERENCE_DATE, metavar="YYYY-MM-DD")
    run.add_argument("--arm-metadata", help="Override arm metadata JSON path")
    run.add_argument("--configure-gp", action="store_true", help="Temporarily set & restore OpenMRS referenceDate and rateLimitPerMinute around the run")
    run.add_argument("--rate-limit-gp", default="600", help="Temporary chartsearchai.rateLimitPerMinute when --configure-gp is set (default: 600)")
    run.add_argument("--min-interval-s", type=float, default=None, help="Minimum interval between requests in seconds")
    run.add_argument("--git-sha", help="Optional target/runner revision")
    run.add_argument("--target-provenance", help="Optional JSON file of target provenance entries")
    run.add_argument("--corpus-provenance", help="Optional JSON file of corpus provenance metadata")
    run.add_argument("--trace-file", help="Optional trace JSONL file to capture")
    run.add_argument("--resume", help="Prior run directory to resume cleanly completed scenario×backend pairs from")

    exp = sub.add_parser("expect", help="Run deterministic turn checks on a completed run")
    exp.add_argument("run_id", nargs="?")
    exp.add_argument("--run-dir", help="Explicit run directory (overrides run_id)")
    exp.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)

    jdg = sub.add_parser("judge", help="Run blind or multi-judge LLM scoring on a completed run")
    jdg.add_argument("run_id", nargs="?")
    jdg.add_argument("--run-dir", help="Explicit run directory (overrides run_id)")
    jdg.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    jdg.add_argument("--judge", dest="judges", action="append", metavar="AGENT:MODEL:EFFORT[:PASSES]")
    jdg.add_argument("--judge-passes", type=int, default=1)
    jdg.add_argument("--blind", action="store_true")
    jdg.add_argument("--add", action="store_true")
    jdg.add_argument("--agent", default="claude", choices=("claude", "codex", "gemini", "human"))
    jdg.add_argument("--work-dir")

    cite = sub.add_parser("score-citations", help="Score citations against a gold-reference JSONL file")
    cite.add_argument("run_id", nargs="?")
    cite.add_argument("--run-dir", help="Explicit run directory (overrides run_id)")
    cite.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    cite.add_argument("--gold", required=True)
    cite.add_argument("--adjudication")

    adj = sub.add_parser("adjudicate", help="Guided human adjudication of a judged run")
    adj.add_argument("run_id")
    adj.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    adj.add_argument("--review", default="triage")
    adj.add_argument("--reviewer", default="local")
    adj.add_argument("--tier", default="owner", choices=("owner", "domain", "clinical"))
    adj.add_argument("--seed", type=int, default=0)
    adj.add_argument("--from", dest="from_answers")

    rep = sub.add_parser("report", help="Emit v2 JSON report packet (report-data.json, run-summary.json)")
    rep.add_argument("run_id", nargs="?")
    rep.add_argument("--run-dir", help="Explicit run directory (overrides run_id)")
    rep.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)

    conc = sub.add_parser("concurrency", help="Run multi-clinician concurrent load benchmark")
    conc.add_argument("comparison_set", nargs="?", default=DEFAULT_COMPARISON_SET)
    conc.add_argument("--data-root", help="Evaluation pack root directory")
    conc.add_argument("--output-dir", default=DEFAULT_CONCURRENCY_OUTPUT_DIR)
    conc.add_argument("--users", type=int, default=1)
    conc.add_argument("--turns-per-user", type=int, default=1)
    conc.add_argument("--backend-id")
    conc.add_argument("--base-url", default=None)
    conc.add_argument("--user", default=None)
    conc.add_argument("--password", default=None)
    conc.add_argument("--reference-date", default=DEFAULT_REFERENCE_DATE)
    conc.add_argument("--configure-gp", action="store_true")
    conc.add_argument("--rate-limit-gp", default="600")
    conc.add_argument("--hardware-metadata")
    conc.add_argument("--ttft-slo-ms", type=float, default=3000.0)
    conc.add_argument("--answer-done-slo-ms", type=float, default=10000.0)
    conc.add_argument("--tpot-slo-ms", type=float, default=50.0)

    return parser


def main(argv: list[str] | None = None) -> int:
    register_chartsearchai_transport()
    args = _build_parser().parse_args(argv)

    if args.command == "verify":
        data_root = resolve_data_root(args.data_root)
        script = data_root / "scripts" / "verify_pack.py"
        if not script.is_file():
            raise SystemExit(f"verify script not found at {script}")
        spec = importlib.util.spec_from_file_location("chartsearchai_verify_pack", script)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.verify()
        print("openmrs-chartsearchai-evals pack integrity & hygiene: OK")
        return 0

    if args.command == "seed":
        data_root = resolve_data_root(None)
        script = data_root / "scripts" / "seed_demo_slice.py"
        if not script.is_file():
            raise SystemExit(f"seed script not found at {script}")
        seed_args = list(args.seed_args or [])
        if seed_args and seed_args[0] == "--":
            seed_args = seed_args[1:]
        proc = subprocess.run([sys.executable, str(script), *seed_args], check=False)
        return proc.returncode

    if args.command == "check":
        data_root = resolve_data_root(args.data_root)
        if args.all:
            cset_ids = sorted(p.stem for p in (data_root / "comparison_sets").glob("*.json"))
        else:
            cset_ids = [args.comparison_set]
        for cid in cset_ids:
            transport, n_backends, n_scenarios = _check_one(cid, data_root)
            print(f"check {cid}: {transport} transport, {n_backends} arms, {n_scenarios} scenarios")
        return 0

    if args.command == "run":
        data_root = resolve_data_root(args.data_root)
        cset = load_comparison_set(data_root / "comparison_sets" / f"{args.comparison_set}.json")
        backends = resolve_backends(cset.backend_ids, data_root / "backends.json")
        validate_execution_contract(cset, backends)
        arm_meta = resolve_arm_metadata(data_root, args.comparison_set, args.arm_metadata)
        min_interval_s = (
            0.0 if (args.configure_gp and args.min_interval_s is None) else args.min_interval_s
        )
        if cset.transport == "openai-compatible":
            client: Any = OpenAICompatibleClient(
                base_url=args.base_url,
                min_interval_s=min_interval_s,
            )
            gp_guard: Any = nullcontext()
        else:
            client = ChartSearchAiTransport(
                base_url=args.base_url,
                user=args.user,
                password=args.password,
                min_interval_s=min_interval_s,
            )
            gp_guard = (
                OpenMrsGlobalPropertyGuard(
                    base_url=args.base_url,
                    user=args.user,
                    password=args.password,
                    reference_date=args.reference_date,
                    rate_limit_per_minute=args.rate_limit_gp,
                )
                if args.configure_gp
                else nullcontext()
            )
        with gp_guard:
            result = run_comparison(
                comparison_set_id=args.comparison_set,
                client=client,
                data_root=data_root,
                output_dir=args.output_dir,
                git_sha=args.git_sha,
                target_provenance=(
                    json.loads(Path(args.target_provenance).read_text(encoding="utf-8"))
                    if args.target_provenance
                    else None
                ),
                arm_metadata=arm_meta,
                corpus_provenance=(
                    json.loads(Path(args.corpus_provenance).read_text(encoding="utf-8"))
                    if args.corpus_provenance
                    else None
                ),
                resume_from=Path(args.resume) if args.resume else None,
                reference_date=args.reference_date,
                trace_file=args.trace_file,
                dataset_id=DEFAULT_DATASET_ID,
                dataset_version=DEFAULT_DATASET_VERSION,
                schema_mapping_version=DEFAULT_SCHEMA_MAPPING_VERSION,
                project_name="openmrs-chartsearchai-evals",
            )
        print(
            f"run {args.comparison_set}: {result.result_count} results -> {result.results_path}\n"
            f"report -> {result.report_path}"
        )
        return 0

    if args.command == "expect":
        run_dir = _resolve_run_dir(args)
        outcomes = check_run(run_dir)
        for o in outcomes:
            mark = "pass" if o["passed"] else "FAIL"
            print(
                f"{mark} {o['scenario_id']} turn {o['turn']} {o['backend_id']}"
                + "".join(f"\n     {f}" for f in o["failures"])
            )
        failed = sum(not o["passed"] for o in outcomes)
        print(f"{len(outcomes) - failed} of {len(outcomes)} checked turns passed -> {run_dir / 'expectations.jsonl'}")
        return 1 if failed or not outcomes else 0

    if args.command == "judge":
        return run_judge_command(args)

    if args.command == "score-citations":
        run_dir = _resolve_run_dir(args)
        out = score_run(
            run_dir,
            Path(args.gold),
            Path(args.adjudication) if args.adjudication else None,
        )
        print(json.dumps(out["summary"], indent=1))
        return 0 if out["summary"] else 1

    if args.command == "adjudicate":
        run_dir = Path(args.output_dir) / args.run_id
        if args.review.isdigit():
            mode, n = "budget", int(args.review)
        else:
            mode, n = args.review, None
        answers = (
            json.loads(Path(args.from_answers).read_text(encoding="utf-8"))
            if args.from_answers
            else None
        )
        written = run_adjudication(
            run_dir=run_dir,
            mode=mode,
            n=n,
            reviewer_id=args.reviewer,
            reviewer_tier=args.tier,
            seed=args.seed,
            answers=answers,
        )
        print(f"adjudicate {args.run_id}: {written} cell(s) reviewed -> {run_dir / 'adjudication.jsonl'}")
        return 0

    if args.command == "report":
        run_dir = _resolve_run_dir(args)
        out = build_report(run_dir)
        print(f"report -> {out}")
        return 0

    if args.command == "concurrency":
        data_root = resolve_data_root(args.data_root)
        hw_meta = (
            json.loads(Path(args.hardware_metadata).read_text(encoding="utf-8"))
            if args.hardware_metadata
            else None
        )
        cset = load_comparison_set(data_root / "comparison_sets" / f"{args.comparison_set}.json")

        def _client_factory(user: str, password: str) -> Any:
            if cset.transport == "openai-compatible":
                return OpenAICompatibleClient(base_url=args.base_url, min_interval_s=0.0)
            return ChartSearchAiTransport(
                base_url=args.base_url,
                user=args.user or user,
                password=args.password or password,
                min_interval_s=0.0,
            )

        gp_guard: Any = (
            OpenMrsGlobalPropertyGuard(
                base_url=args.base_url,
                user=args.user,
                password=args.password,
                reference_date=args.reference_date,
                rate_limit_per_minute=args.rate_limit_gp,
            )
            if args.configure_gp and cset.transport == "chartsearchai"
            else nullcontext()
        )
        with gp_guard:
            out = run_concurrency_benchmark(
                comparison_set_id=args.comparison_set,
                n_users=args.users,
                turns_per_user=args.turns_per_user,
                backend_id=args.backend_id,
                data_root=data_root,
                output_dir=args.output_dir,
                accounts=DEFAULT_CLINICAL_ACCOUNTS,
                client_factory=_client_factory,
                reference_date=args.reference_date,
                hardware_metadata=hw_meta,
                ttft_slo_ms=args.ttft_slo_ms,
                answer_done_slo_ms=args.answer_done_slo_ms,
                tpot_slo_ms=args.tpot_slo_ms,
            )
        print(json.dumps(out.summary, indent=2))
        return 0 if out.summary["error_turns"] == 0 else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
