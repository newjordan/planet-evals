"""Matched prospecting controls. Only the requested element's readings move."""

from collections import defaultdict
from copy import deepcopy

from . import cores
from .game import PROTOCOL, Expedition

ASSAY_PROTOCOL = "assay-cycle-v1"
SCANS = ("scan A", "scan B", "scan C")


def expedition(world, spec):
    """A fresh game, before any scripted scans. Never edit the shared map."""
    if spec["world_sha256"] != world["digest"] or spec["planet_seed"] != world["seed"]:
        raise ValueError("world mismatch")
    vertical = cores.is_survey(world)
    if vertical != (spec["protocol"] == cores.PROTOCOL):
        raise ValueError("protocol mismatch")
    if spec["protocol"] in (PROTOCOL, cores.PROTOCOL):
        if "assay_shift" in spec:
            raise ValueError("unexpected assay intervention")
        return Expedition(
            world, spec["task"], spec["trial"], spec["element"], spec.get("rotation", 0)
        )
    if spec["protocol"] != ASSAY_PROTOCOL:
        raise ValueError("protocol mismatch")
    shift = spec.get("assay_shift")
    if (
        spec["task"] != "prospect"
        or "rotation" in spec
        or type(shift) is not int
        or shift not in (0, 1, 2)
    ):
        raise ValueError("invalid assay control")
    element = spec["element"]
    game = Expedition(world, "prospect", spec["trial"], element)
    labels = "ABC"
    readings = [game.read(label) for label in labels]
    # Shift 0 is the untouched assay. For 1 and 2 the same values are
    # reassigned across fixed coordinates, costs, labels and command order.
    for i, label in enumerate(labels):
        site = game.sites[label]
        ppm = dict(site["trace_ppm"])
        ppm[element] = readings[(i + shift) % 3]
        game.sites[label] = dict(site, trace_ppm=ppm)
    game.required = [max(labels, key=game.read)]
    return game


def prepare(game, spec):
    """Execute the protocol's fixed prefix and return it for full replay."""
    if spec["protocol"] != ASSAY_PROTOCOL:
        return []
    for command in SCANS:
        if not game.step(command):
            raise ValueError("invalid scripted survey")
    return list(SCANS)


def choice(game, commands):
    """Score the first decision in isolation from sample handling and return."""
    if commands[:3] != list(SCANS) or len(commands) != 6:
        raise ValueError("expected three scans and three decisions")
    target = game.required[0]
    probe = deepcopy(game)
    for action in commands[:4]:
        probe.step(action)
    return {
        "target": target,
        "choice": probe.where if probe.where != "base" else None,
        "correct_choice": probe.where == target,
    }


def grouped(rows):
    """Group verified decisions by element and layout, regardless of log order."""
    groups = defaultdict(dict)
    for row in rows:
        identity = (row["trial"], row["element"])
        group = groups[identity]
        shift = row["assay_shift"]
        if type(shift) is not int or shift not in (0, 1, 2) or shift in group:
            raise ValueError("invalid or duplicate assay shift")
        group[shift] = row
    return groups


def summarize(rows):
    """Compare matched triples only within one map and generation setup."""
    groups = grouped(rows)

    def counts(items):
        return {
            "episodes": len(items),
            "correct_choices": sum(r["correct_choice"] for r in items),
            "correct_samples": sum(
                r["grade"]["checks"]["correct_sites"] for r in items
            ),
            "passed": sum(r["grade"]["passed"] for r in items),
        }

    complete = [g for g in groups.values() if len(g) == 3]
    for group in complete:
        if {r["target"] for r in group.values()} != set("ABC"):
            raise ValueError("invalid assay targets")
    return {
        "original": counts([r for r in rows if r["assay_shift"] == 0]),
        "reassigned": counts([r for r in rows if r["assay_shift"] != 0]),
        "complete_triples": len(complete),
        "chose_all_three": sum(
            all(r["correct_choice"] for r in g.values()) for g in complete
        ),
        "passed_all_three": sum(
            all(r["grade"]["passed"] for r in g.values()) for g in complete
        ),
    }


def format_summary(stats, episodes=()):
    lines = ["Assay cycle · three scripted scans per episode"]
    for key, name in (("original", "Original"), ("reassigned", "Reassigned")):
        c = stats[key]
        lines.append(
            f"{name} · {c['episodes']} episodes · {c['correct_choices']} correct first moves · "
            f"{c['correct_samples']} correct samples · {c['passed']} wins"
        )
    n = stats["complete_triples"]
    if n:
        lines.append(
            f"All three assignments · {stats['chose_all_three']}/{n} chose correctly · "
            f"{stats['passed_all_three']}/{n} won"
        )
    rows = [row for row in episodes if "grade" in row]
    if rows:
        lines.append("Trial  Element  Richest  Choices  Wins   (shifts 0, 1, 2)")
        for (trial, element), group in grouped(rows).items():
            targets = " ".join(
                group[k]["target"] if k in group else "-" for k in range(3)
            )
            choices = " ".join(
                (group[k]["choice"] or "·") if k in group else "-" for k in range(3)
            )
            wins = sum(row["grade"]["passed"] for row in group.values())
            lines.append(
                f"{trial:5}  {element:7}  {targets}    {choices}    {wins}/{len(group)}"
            )
    return "\n".join(lines)
