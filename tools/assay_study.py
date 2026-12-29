"""Reconstruct a complete two-model assay study from public action sequences."""

import argparse
import json
from collections import Counter
from pathlib import Path

from worldeval.assays import (
    ASSAY_PROTOCOL,
    SCANS,
    expedition,
    format_summary,
    prepare,
    summarize,
)
from worldeval.diagnostics import diagnose
from worldeval.game import ELEMENTS, load_world
from worldeval.runner import contract, verified_episode

FILE = Path(__file__).resolve().parents[1] / "evidence" / "assays.json"
MODELS = ("gemma-4-12b", "phi-mini")


def settings(world, model, element, shift):
    return dict(
        contract(world, "prospect", 0, element, model, 0, 64),
        structured=True,
        protocol=ASSAY_PROTOCOL,
        assay_shift=shift,
    )


def export(root):
    """Require verified records and only retain literal in-game commands."""
    world = load_world()
    data = {
        "protocol": ASSAY_PROTOCOL,
        "trial": 0,
        "world_sha256": world["digest"],
        "models": {},
    }
    for model in MODELS:
        folder = root / model
        report = diagnose(world, folder)
        if report["planned"] != report["verified"] or report["verified"] != 3 * len(
            ELEMENTS
        ):
            raise ValueError("expected 42 completed episodes per model")
        decisions = {el: [] for el in ELEMENTS}
        for row in report["episodes"]:
            el = row["element"]
            shift = len(decisions[el])
            spec, actions, _ = verified_episode(world, folder / row["log"])
            if spec != settings(world, model, el, shift) or actions[:3] != list(SCANS):
                raise ValueError("unexpected study configuration")
            decisions[el].append(actions[3:])
        data["models"][model] = {
            "summary": report["assay_cycle"],
            "decisions": decisions,
        }
    # Never write free-form replies, even if an input was malformed.
    verify(data, quiet=True)
    return data


def verify(data, quiet=False):
    world = load_world()
    if (data["protocol"], data["trial"], data["world_sha256"]) != (
        ASSAY_PROTOCOL,
        0,
        world["digest"],
    ) or set(data["models"]) != set(MODELS):
        raise ValueError("unexpected configuration")
    for model in MODELS:
        record = data["models"][model]
        decisions = record["decisions"]
        if set(decisions) != set(ELEMENTS):
            raise ValueError("missing or extra elements")
        rows = []
        positions = Counter()
        after_correct = Counter()
        for element in ELEMENTS:
            if len(decisions[element]) != 3:
                raise ValueError("expected all three assay assignments")
            for shift, actions in enumerate(decisions[element]):
                spec = settings(world, model, element, shift)
                game = expedition(world, spec)
                prepare(game, spec)
                obs = game.observe()
                ppm = obs[element + "_ppm"]
                target = max(ppm, key=ppm.get)
                if len(actions) != 3:
                    raise ValueError("expected three decisions")
                for action in actions:
                    if action not in game.observe()["commands"] or not game.step(
                        action
                    ):
                        raise ValueError("expected a legal command")
                positions[actions[0]] += 1
                correct = actions[0] == "go " + target
                if correct:
                    after_correct[actions[1]] += 1
                grade = game.grade()
                if grade["passed"] != (
                    correct and actions[1:] == ["sample", "go base"]
                ):
                    raise ValueError("unexpected simulator result")
                rows.append(
                    {
                        "trial": 0,
                        "element": element,
                        "assay_shift": shift,
                        "target": target,
                        "correct_choice": correct,
                        "grade": grade,
                    }
                )
        stats = summarize(rows)
        if stats != record["summary"]:
            raise ValueError("recorded scores disagree with reconstructed episodes")
        if not quiet:
            print(model)
            print(format_summary(stats))
            for name, counts in (
                ("First moves", positions),
                ("After arriving at the richest site", after_correct),
            ):
                print(
                    name
                    + " · "
                    + " · ".join(f"{k} {n}" for k, n in sorted(counts.items()))
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export",
        type=Path,
        help="Read local run folders and write compact evidence to stdout",
    )
    args = parser.parse_args()
    if args.export:
        print(json.dumps(export(args.export), indent=2))
    else:
        verify(json.loads(FILE.read_text(encoding="utf-8")))
