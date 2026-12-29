"""Verify compact, legal command sequences for underground expeditions."""

import argparse
import json
from pathlib import Path

from worldeval import ELEMENTS, Expedition, cores, load_world
from worldeval.diagnostics import core_result, core_totals, diagnose, first_loss
from worldeval.runner import contract, verified_episode

FILE = Path(__file__).resolve().parents[1] / "evidence" / "cores.json"
MODELS = ("phi-mini", "gemma-4-12b")


def totals(world, episodes):
    records = []
    for i, session in enumerate(episodes):
        element = ELEMENTS[i // 3]
        rotation = i % 3
        if (session["element"], session["rotation"]) != (element, rotation):
            raise ValueError("missing or duplicated study case")
        game = Expedition(world, element=element, rotation=rotation)
        actions = session["commands"]
        if not isinstance(actions, list):
            raise TypeError("expected a command sequence")
        core, grade = core_result(game, actions, require_legal=True)
        records.append(
            {"core": core, "grade": grade, "first_loss": first_loss(game, actions)}
        )
    return core_totals(records)


def verify(data):
    world = load_world("cores")
    if (data["protocol"], data["world_sha256"], data["trial"]) != (
        cores.PROTOCOL,
        world["digest"],
        0,
    ) or set(data["models"]) != set(MODELS):
        raise ValueError("unexpected survey or model configuration")
    results = {}
    for model in MODELS:
        record = data["models"][model]
        episodes = record["episodes"]
        if not 0 < len(episodes) <= 3 * len(ELEMENTS):
            raise ValueError("invalid study size")
        summary = totals(world, episodes)
        if record["summary"] != summary:
            raise ValueError("incorrect study totals")
        results[model] = summary
    return results


def export(root):
    """Publish only the completed prefix of each run and replay every command."""
    world = load_world("cores")
    data = {
        "protocol": cores.PROTOCOL,
        "world_sha256": world["digest"],
        "trial": 0,
        "models": {},
    }
    for model in MODELS:
        folder = root / model
        report = diagnose(world, folder)
        if report["planned"] != 3 * len(ELEMENTS):
            raise ValueError("expected trial zero with label rotations")
        episodes = []
        for row in report["episodes"]:
            if "grade" not in row:
                continue
            spec, commands, _ = verified_episode(world, folder / row["log"])
            i = len(episodes)
            el = ELEMENTS[i // 3]
            expected = dict(
                contract(world, "prospect", 0, el, model, 0, 64),
                structured=True,
                rotation=i % 3,
            )
            if spec != expected:
                raise ValueError("unexpected run settings or order")
            episodes.append({"element": el, "rotation": i % 3, "commands": commands})
        if report["boreholes"] != totals(world, episodes):
            raise ValueError("replay totals disagree")
        data["models"][model] = {
            "episodes": episodes,
            "summary": report["boreholes"],
        }
    verify(data)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export",
        type=Path,
        help="Root containing the two local model run directories",
    )
    args = parser.parse_args()
    if args.export:
        print(json.dumps(export(args.export), indent=2))
    else:
        print(
            json.dumps(verify(json.loads(FILE.read_text(encoding="utf-8"))), indent=2)
        )
