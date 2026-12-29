"""Offline, full-information failure analysis for expedition-v2.

This module is never imported by the player or the model request path.
"""

import itertools
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from .assays import ASSAY_PROTOCOL, choice, expedition, format_summary, summarize
from .game import MIN_REDUCTION_BATCHES, PROTOCOL, WATER_RESERVE
from .runner import verified_episode

REASONS = {
    "sample": "irreversible sample choice",
    "reserve": "water reserve violated",
    "fuel": "no route fits the fuel budget",
    "turns": "too few turns left",
    "both": "insufficient fuel and turns",
}


def completion(game):
    """Return one shortest winning suffix or the constraint that prevents one.

    Each task has a unique required set. Route costs obey the triangle
    inequality, so skipping a detour can only save fuel and turns. Try both
    possible orders for the transect. With full information scans are free
    to omit. At the reactor the remaining operations can each be batched once.
    """
    if not set(game.samples).issubset(game.required):
        return None, "sample"
    processing = []
    if game.task == "iron":
        stock = game.stock
        # Only the required site can supply enough fayalite. Hydrogen and
        # water change solely through splitting water and reducing fayalite.
        reduce = max(0, MIN_REDUCTION_BATCHES - stock["iron"] // 2)
        split = max(0, reduce - stock["hydrogen"] // 2)
        if stock["water"] - 2 * split < WATER_RESERVE:
            return None, "reserve"
        if split:
            processing.append(f"split {split}")
        if reduce:
            processing.append(f"reduce {reduce}")

    routes = []
    missing = [s for s in game.required if s not in game.samples]
    for order in itertools.permutations(missing):
        at, fuel, actions = game.where, 0, []
        for dest in (*order, "base"):
            if at != dest:
                fuel += game.cost(at, dest)
                actions.append("go " + dest)
                at = dest
            if dest != "base":
                actions.append("sample")
        plan = actions + processing
        routes.append((len(plan), fuel, plan))
    left = game.limit - game.turn
    for turns, fuel, plan in sorted(routes):
        if turns <= left and fuel <= game.fuel:
            return plan, None
    if all(fuel > game.fuel for _, fuel, _ in routes):
        return None, "both" if all(n > left for n, _, _ in routes) else "fuel"
    return None, "turns"


def first_loss(game, commands):
    """Use a fresh game. Verify the alternative from the last solvable state."""
    if game.turn:
        raise ValueError("expected a fresh expedition")
    plan, _ = completion(game)
    if plan is None:
        raise ValueError("infeasible starting case")
    for action in commands:
        before = deepcopy(game)
        accepted = game.step(action)
        suffix, reason = completion(game)
        if reason:
            fuel_before = before.fuel
            moved = before.where != game.where
            missed_pickup = (
                moved
                and before.where in before.required
                and before.where not in before.samples
            )
            all_scanned = len(before.readings) == 3
            # A diagnosis must exhibit a real winning continuation, including
            # every movement, inventory debit and return to base.
            for step in plan:
                if before.done or not before.step(step):
                    raise ValueError("invalid alternative command")
            if not before.grade()["passed"]:
                raise ValueError("alternative does not meet all objectives")
            return {
                "turn": game.turn,
                "action": " ".join(action.split()) if accepted else None,
                "accepted": accepted,
                "reason": reason,
                "moved": moved,
                "left_required_site_unsampled": missed_pickup,
                "all_sites_scanned": all_scanned if game.task != "transect" else None,
                "turns_left": game.limit - game.turn,
                "fuel_left": game.fuel,
                "alternative": plan,
                "alternative_fuel": fuel_before - before.fuel,
            }
        plan = suffix
    if not game.grade()["passed"]:
        raise ValueError("incomplete episode or unsupported mission")
    return None


def _episode(world, path, slot):
    spec, commands, grade = verified_episode(world, path)
    task = spec["task"]
    rotation = spec.get("rotation", 0)
    result = {
        "task": task,
        "element": spec["element"] if task == "prospect" else None,
        "trial": spec["trial"],
        "rotation": rotation,
        "model": spec["model"],
        "world_sha256": spec["world_sha256"],
        "status": "passed" if grade["passed"] else "failed",
    }
    game = expedition(world, spec)
    if spec["protocol"] == ASSAY_PROTOCOL:
        result.update(
            protocol=ASSAY_PROTOCOL,
            assay_shift=spec["assay_shift"],
            structured=spec.get("structured", False),
            temperature=spec["temperature"],
            max_tokens=spec["max_tokens"],
            **choice(game, commands),
        )
    if slot is not None and (
        slot.get("protocol", PROTOCOL) != spec["protocol"]
        or slot.get("assay_shift") != spec.get("assay_shift")
        or any(slot[k] != v for k, v in result.items() if k in slot)
        or slot["grade"] != grade
    ):
        raise ValueError(f"summary disagrees with {path.name}")
    loss = first_loss(game, commands) if not grade["passed"] else None
    return dict(result, log=path.name, grade=grade, first_loss=loss)


def _directory(world, path):
    slots = json.loads((path / "summary.json").read_text(encoding="utf-8"))
    if not isinstance(slots, list) or not slots:
        raise ValueError("expected a non-empty run summary")
    logs = set()
    for slot in slots:
        if (
            not isinstance(slot, dict)
            or not {"task", "element", "status"} <= slot.keys()
        ):
            raise ValueError("invalid summary entry")
        if slot.get("world_sha256", world["digest"]) != world["digest"]:
            raise ValueError("summary world mismatch")
        status = slot["status"]
        if status in ("not_run", "interrupted", "invalid"):
            yield {
                k: slot.get(k)
                for k in (
                    "task",
                    "element",
                    "trial",
                    "rotation",
                    "status",
                    "protocol",
                    "assay_shift",
                )
                if k in slot
            }
            continue
        if status not in ("passed", "failed"):
            raise ValueError("unrecognized slot status")
        # Early single-trial runs named their logs by task and element only.
        name = slot.get("log") or (
            slot["task"] + ("-" + slot["element"] if slot["element"] else "") + ".jsonl"
        )
        if Path(name).name != name or not name.endswith(".jsonl") or name in logs:
            raise ValueError("invalid or duplicate log name")
        logs.add(name)
        yield _episode(world, path / name, slot)


def diagnose(world, path):
    """Only completed, replay-verified episodes contribute to the diagnosis."""
    path = Path(path)
    episodes = (
        list(_directory(world, path))
        if path.is_dir()
        else [_episode(world, path, None)]
    )
    counts = Counter(row["status"] for row in episodes)
    reasons = Counter(
        row["first_loss"]["reason"] for row in episodes if row.get("first_loss")
    )
    protocols = {row.get("protocol", PROTOCOL) for row in episodes}
    if len(protocols) != 1 or not protocols <= {PROTOCOL, ASSAY_PROTOCOL}:
        raise ValueError("unknown or mixed run protocols")
    protocol = protocols.pop()
    extra = {}
    if protocol == ASSAY_PROTOCOL:
        completed = [r for r in episodes if "grade" in r]
        configurations = {
            (row["model"], row["structured"], row["temperature"], row["max_tokens"])
            for row in completed
        }
        if len(configurations) > 1:
            raise ValueError("mixed assay model settings")
        extra["assay_cycle"] = summarize(completed)
    return {
        **extra,
        "protocol": protocol,
        "world_sha256": world["digest"],
        "planned": len(episodes),
        "verified": counts["passed"] + counts["failed"],
        "counts": {
            key: counts[key]
            for key in ("passed", "failed", "interrupted", "invalid", "not_run")
        },
        "failure_counts": {key: reasons[key] for key in REASONS},
        "decisions": decision_counts(
            [row["first_loss"] for row in episodes if row.get("first_loss")]
        ),
        "episodes": episodes,
    }


def decision_counts(losses):
    departures = [loss for loss in losses if loss["left_required_site_unsampled"]]
    return {
        "moves": sum(loss["moved"] for loss in losses),
        "missed_pickups": len(departures),
        "missed_pickups_after_all_scans": sum(
            loss["all_sites_scanned"] is True for loss in departures
        ),
    }


def render(report):
    counts = report["counts"]
    lines = [
        f"{report['verified']}/{report['planned']} verified · {counts['passed']} passed · {counts['failed']} failed"
    ]
    if report["planned"] != report["verified"]:
        lines.append(
            f"Excluded {counts['interrupted']} interrupted · {counts['invalid']} invalid · {counts['not_run']} unrun"
        )
    if "assay_cycle" in report:
        lines.append(format_summary(report["assay_cycle"], report["episodes"]))
    if not counts["failed"]:
        return "\n".join(lines)
    if counts["failed"] > 1:
        labels = {
            "sample": "Sample choice",
            "reserve": "Water reserve",
            "fuel": "Fuel only",
            "turns": "Turns only",
            "both": "Fuel and turns",
        }
        lines.append(
            " · ".join(
                f"{labels[k]} {n}" for k, n in report["failure_counts"].items() if n
            )
        )
        decisions = report["decisions"]
        if decisions["moves"]:
            lines.append(
                f"Decisive moves {decisions['moves']} · "
                f"Missed pickups {decisions['missed_pickups']} · "
                f"Of those, after all scans {decisions['missed_pickups_after_all_scans']}"
            )
    lines.append("First turn that ruled out success, even with the full map")
    for row in report["episodes"]:
        loss = row.get("first_loss")
        if loss:
            action = loss["action"] or "[rejected]"
            lines.append(
                f"  {row['log']} · turn {loss['turn']} · {action} · {REASONS[loss['reason']]}"
            )
            lines.append(
                f"    Winning alternative ({loss['alternative_fuel']} fuel)  "
                + " → ".join(loss["alternative"])
            )
    return "\n".join(lines)
