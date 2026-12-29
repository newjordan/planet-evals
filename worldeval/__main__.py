"""Planet Evals · Run and replay model expeditions on a generated world."""

import argparse
import itertools
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from . import cores
from .assays import ASSAY_PROTOCOL, format_summary
from .game import DEFAULT, ELEMENTS, TASKS, load_world
from .runner import contract, play, reference, replay


def human(obs):
    print(json.dumps(obs, indent=2))
    return input("> ")


def execute():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for command in ("run", "demo", "play", "replay", "diagnose"):
        p = sub.add_parser(command)
        p.add_argument(
            "--world",
            default=DEFAULT,
            help="Path to realm.json or cores.json, survey for the dense map, cores for boreholes",
        )
        if command == "diagnose":
            p.add_argument(
                "path", type=Path, help="Run directory or completed JSONL trace"
            )
            p.add_argument(
                "--json", action="store_true", help="Write a machine-readable report"
            )
            continue
        if command == "replay":
            p.add_argument("logs", type=Path, nargs="+")
            continue
        p.add_argument(
            "--task",
            choices=(*TASKS, "all"),
            default=None,
        )
        p.add_argument("--element", choices=(*ELEMENTS, "all"), default="Cu")
        p.add_argument("--trial", type=int, default=0, help="First layout number")
        p.add_argument(
            "--trials", type=int, default=1, help="Number of consecutive layouts"
        )
        variant = p.add_mutually_exclusive_group()
        variant.add_argument(
            "--assay-cycle",
            action="store_true",
            help="Prospect after three scripted scans. Run the original and two reassigned assays.",
        )
        variant.add_argument(
            "--rotate",
            action="store_true",
            help="Run each case three times, rotating the A/B/C labels",
        )
        p.add_argument("--out", type=Path, help="New directory for local episode logs")
        if command == "run":
            p.add_argument("--model", required=True)
            p.add_argument(
                "--structured",
                action="store_true",
                help="Require JSON schema output on compatible servers",
            )
            p.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
            p.add_argument(
                "--key-env",
                help="Optional environment variable holding the endpoint API key",
            )
            p.add_argument("--temperature", type=float, default=0.0)
            p.add_argument("--max-tokens", type=int, default=64)
            p.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    world = load_world(args.world)
    if args.cmd == "diagnose":
        from .diagnostics import diagnose, render

        report = diagnose(world, args.path)
        print(json.dumps(report, indent=2) if args.json else render(report))
        return
    if args.cmd == "replay":
        for path in args.logs:
            print(path, replay(world, path))
        return
    if cores.is_survey(world):
        if args.assay_cycle or args.task not in (None, "prospect"):
            parser.error("core surveys support prospect with optional --rotate only")
        args.task = "prospect"
    if args.task is None:
        args.task = "all" if args.cmd == "demo" and not args.assay_cycle else "prospect"
    if args.assay_cycle and args.task != "prospect":
        parser.error("--assay-cycle only supports prospect")
    if args.trials < 1:
        parser.error("use at least one trial")
    is_model = args.cmd == "run"
    key = None
    if is_model:
        if args.key_env:
            key = os.getenv(args.key_env)
            if not key:
                parser.error("missing key environment variable")
        if not (
            0 <= args.temperature <= 2 and args.max_tokens > 0 and args.timeout > 0
        ):
            parser.error("invalid generation settings")
    policy = {"demo": reference, "play": human, "run": None}[args.cmd]
    jobs = []
    if args.task == "all":
        tasks = list(TASKS)
        if not any("phase_fraction" in c for c in world["column_list"]):
            print("This map has no surface mineral fractions. Skipping iron.")
            tasks.remove("iron")
    else:
        tasks = [args.task]
    cases = []
    for task in tasks:
        elements = [args.element] if task == "prospect" else ["Cu"]
        if task == "prospect" and args.element == "all":
            elements = ELEMENTS
        cases.extend((task, el) for el in elements)
    trials = range(args.trial, args.trial + args.trials)
    variants = range(3 if args.rotate or args.assay_cycle else 1)
    for trial, (task, el), variant in itertools.product(trials, cases, variants):
        spec = contract(
            world,
            task,
            trial,
            el,
            getattr(args, "model", args.cmd),
            getattr(args, "temperature", 0),
            getattr(args, "max_tokens", 0),
        )
        if args.rotate:
            spec["rotation"] = variant
        if args.assay_cycle:
            spec.update(protocol=ASSAY_PROTOCOL, assay_shift=variant)
        with tempfile.TemporaryDirectory() as d:
            check = Path(d) / "witness.jsonl"
            baseline = dict(spec, model="scripted")
            play(world, baseline, check, reference, verbose=False)
            if not replay(world, check)["passed"]:
                raise ValueError("reference failed for " + task)
        if is_model and args.structured:
            spec["structured"] = True
        jobs.append(spec)
    out = args.out or Path("runs") / f"{args.cmd}-{time.time_ns()}"
    out.mkdir(parents=True, exist_ok=False)
    print(
        f"Planet {world['seed']} · {world['columns']} sites · logs in {out}", flush=True
    )
    summary = [
        {
            "task": s["task"],
            "trial": s["trial"],
            "rotation": s.get("rotation", 0),
            "model": s["model"],
            "world_sha256": s["world_sha256"],
            "element": s["element"] if s["task"] == "prospect" else None,
            "status": "not_run",
        }
        for s in jobs
    ]

    if cores.is_survey(world):
        for slot in summary:
            slot["protocol"] = cores.PROTOCOL

    if args.assay_cycle:
        for spec, slot in zip(jobs, summary):
            slot.update(protocol=ASSAY_PROTOCOL, assay_shift=spec["assay_shift"])
        print(
            "Assay cycle · scripted scans · shift 0 original · shifts 1 and 2 reassigned"
        )

    def update():
        (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    update()
    for spec, slot in zip(jobs, summary):
        task = spec["task"]
        if task == "prospect":
            task += "-" + spec["element"]
        if args.trials > 1:
            task += f"-trial{spec['trial']}"
        if args.rotate:
            task += f"-r{spec['rotation']}"
        if args.assay_cycle:
            task += f"-assay{spec['assay_shift']}"
        slot["log"] = task + ".jsonl"
        log = out / slot["log"]
        print(task, flush=True)
        slot["status"] = "interrupted"
        update()
        play(
            world,
            spec,
            log,
            policy,
            getattr(args, "base_url", None),
            key,
            getattr(args, "timeout", 120),
        )
        slot["status"] = "invalid"
        update()
        grade = replay(world, log)
        slot.update(status="passed" if grade["passed"] else "failed", grade=grade)
        update()
        print(slot["status"], grade, flush=True)
    if args.assay_cycle:
        from .diagnostics import diagnose

        report = diagnose(world, out)
        print(format_summary(report["assay_cycle"], report["episodes"]))
    successes = sum(slot["status"] == "passed" for slot in summary)
    if args.rotate:
        groups = [summary[i : i + 3] for i in range(0, len(summary), 3)]
        robust = sum(all(s["status"] == "passed" for s in group) for group in groups)
        print(f"{robust}/{len(groups)} cases passed under all three site labelings")
    print(f"{successes}/{len(jobs)} passed · {out / 'summary.json'}")


def main():
    try:
        execute()
    except (ValueError, OSError, KeyError, IndexError, TypeError, EOFError) as err:
        sys.exit(f"worldeval: {err}")


if __name__ == "__main__":
    main()
