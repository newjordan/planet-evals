"""Vertical sampling on an unmodified World Physics chemical survey."""

import hashlib
import math

FORMAT = "world-physics-cores-1"
PROTOCOL = "core-prospect-v1"


def is_survey(world):
    return world.get("format") == FORMAT


def _number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def survey(data, digest):
    """Validate only the inputs the mission uses. Keep all bed indices intact."""
    columns = data["columns"]
    if type(data["seed"]) is not int or not isinstance(columns, list) or not columns:
        raise ValueError("invalid core survey")
    seen = set()
    for core in columns:
        xy = core["x"], core["y"]
        if not all(type(v) is int and v >= 0 for v in xy) or xy in seen:
            raise ValueError("invalid or duplicate core location")
        seen.add(xy)
        if not isinstance(core["stack"], list):
            raise TypeError("invalid core log")
        depth = 0.0
        for bed in core["stack"]:
            thickness = bed["thickness_m"]
            if not _number(thickness):
                raise ValueError("invalid bed thickness")
            depth += thickness
            if not math.isfinite(depth * 1000):
                raise ValueError("invalid core depth")
            assays = bed["trace_ppm"]
            if not isinstance(assays, dict) or any(
                not _number(v) for v in assays.values()
            ):
                raise ValueError("invalid bed chemistry")
    return {
        "seed": data["seed"],
        "format": FORMAT,
        "digest": digest,
        "column_list": columns,
        "columns": len(columns),
    }


def _candidates(core, element):
    depth = 0
    for index, bed in enumerate(core["stack"], 1):
        thickness = bed["thickness_m"]
        if thickness >= 1 and element in bed["trace_ppm"]:
            yield {
                "bed": index,
                "depth_mm": round((depth + thickness / 2) * 1000),
                "thickness_m": thickness,
                "trace_ppm": bed["trace_ppm"],
            }
        # A skipped layer still separates its neighbours.
        depth += thickness


def case(world, task, trial, element):
    if task != "prospect" or type(trial) is not int or trial < 0:
        raise ValueError("core surveys require prospect and a nonnegative trial")

    def ppm(site):
        return site["trace_ppm"][element]

    choices = []
    for core in world["column_list"]:
        beds = sorted(_candidates(core, element), key=ppm, reverse=True)[:3]
        if len(beds) < 3 or ppm(beds[0]) <= 0 or ppm(beds[1]) > 0.995 * ppm(beds[0]):
            continue
        choices.append((-ppm(beds[0]), core["y"], core["x"], beds))
    if trial >= len(choices):
        raise ValueError(
            f"no core trial {trial} for {element} ({len(choices)} available)"
        )
    _, y, x, beds = sorted(choices)[trial]

    def order(bed):
        tag = f"{PROTOCOL}/{world['seed']}/{element}/{x}/{y}/{bed['bed']}"
        return hashlib.sha256(tag.encode()).digest()

    return {
        "base": {"x": x, "y": y, "depth_mm": 0},
        **dict(zip("ABC", sorted(beds, key=order))),
    }


def cost(a, b):
    # Round each cable movement up to the next ten metres.
    return (abs(a["depth_mm"] - b["depth_mm"]) + 9999) // 10000


def sites(stations):
    return {
        key: {
            "depth_m": site["depth_mm"] / 1000,
            **(
                {"bed": site["bed"], "thickness_m": site["thickness_m"]}
                if key != "base"
                else {}
            ),
        }
        for key, site in stations.items()
    }
