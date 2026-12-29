"""Check underground missions against the published core samples."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from worldeval import ELEMENTS, Expedition, cores, load_world
from worldeval.__main__ import execute
from worldeval.assays import ASSAY_PROTOCOL, expedition
from worldeval.diagnostics import completion, diagnose, render
from worldeval.game import FIXTURES, PROTOCOL
from worldeval.runner import contract, play, reference, replay


class Boreholes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = load_world("cores")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_copper_matches_the_chemical_atlas_without_revealing_assays(self):
        self.assertEqual(
            self.world["digest"],
            "3592e719fa4f43aa65259ee5a8f74749ee1932602bac85aebc4e76c2bba18862",
        )
        game = Expedition(self.world)
        obs = game.observe()
        self.assertEqual(obs["core_km"], [180, 12])
        self.assertEqual(obs["Cu_ppm"], {})
        self.assertNotIn("508.9427", json.dumps(obs))
        self.assertEqual(
            obs["sites"]["C"], {"depth_m": 137.074, "bed": 5, "thickness_m": 1.209297}
        )
        self.assertEqual(obs["fuel"], 28)
        self.assertEqual(obs["costs"]["base"]["C"], 14)
        game.step("scan C")
        self.assertEqual(game.observe()["Cu_ppm"], {"C": 508.9427})
        self.assertEqual(obs["Cu_ppm"], {})
        self.assertTrue(game.step("go C"))
        self.assertTrue(game.step("sample"))
        self.assertFalse(game.grade()["passed"])
        self.assertTrue(game.step("go base"))
        self.assertTrue(game.grade()["passed"])
        self.assertEqual(game.fuel, 0)

    def test_each_rotation_keeps_the_physics_and_replays(self):
        original = deepcopy(self.world)
        for element in ELEMENTS:
            targets, rocks = set(), set()
            for rotation in range(3):
                spec = dict(
                    contract(self.world, "prospect", 0, element, "test", 0, 64),
                    rotation=rotation,
                )
                self.assertEqual(spec["protocol"], cores.PROTOCOL)
                game = expedition(self.world, spec)
                key = game.required[0]
                targets.add(key)
                obs = game.observe()
                xy = obs["core_km"]
                column = next(
                    c for c in self.world["column_list"] if [c["x"], c["y"]] == xy
                )
                site = obs["sites"][key]
                rocks.add((*xy, site["bed"]))
                stack = column["stack"]
                self.assertEqual(
                    game.read(key),
                    max(
                        b["trace_ppm"][element] for b in stack if b["thickness_m"] >= 1
                    ),
                )
                for k in "ABC":
                    for j in "ABC":
                        self.assertLessEqual(
                            game.cost("base", k), game.cost("base", j) + game.cost(j, k)
                        )
                path = self.root / f"{element}-{rotation}.jsonl"
                play(self.world, spec, path, reference, verbose=False)
                self.assertTrue(replay(self.world, path)["passed"])
            self.assertEqual(targets, set("ABC"))
            self.assertEqual(len(rocks), 1)
        self.assertEqual(original, self.world)

    def test_diagnose_irreversible_choice_and_insufficient_fuel(self):
        spec = contract(self.world, "prospect", 1, "Cu", "script", 0, 64)
        log = self.root / "bad.jsonl"
        moves = iter(["go A", "sample", "go base", "wait", "wait", "wait"])
        play(self.world, spec, log, lambda obs: next(moves), verbose=False)
        report = diagnose(self.world, log)
        row = report["episodes"][0]
        self.assertIn("target bed 7", render(report))
        self.assertEqual(row["core"]["sampled_bed"], 6)
        self.assertEqual(row["first_loss"]["reason"], "sample")
        game = expedition(self.world, spec)
        game.step("go A")
        for move in row["first_loss"]["alternative"]:
            self.assertTrue(game.step(move))
        self.assertTrue(game.grade()["passed"])
        game = expedition(self.world, spec)
        game.step("go A")
        self.assertIsNotNone(completion(game)[0])
        game.step("go base")
        self.assertEqual(completion(game), (None, "fuel"))
        self.assertFalse(game.step("go C"))

    def test_rounding_a_short_detour_can_consume_the_last_fuel(self):
        game = Expedition(self.world)
        self.assertTrue(game.step("go B"))
        self.assertEqual(game.fuel, 24)
        self.assertEqual(game.cost("B", "C") + game.cost("C", "base"), 25)
        self.assertEqual(completion(game), (None, "fuel"))

    def test_reject_mixed_protocol_or_edited_observation(self):
        spec = contract(self.world, "prospect", 0, "Cu", "script", 0, 64)
        for protocol in (ASSAY_PROTOCOL, PROTOCOL):
            with self.assertRaisesRegex(ValueError, "protocol"):
                expedition(self.world, dict(spec, protocol=protocol))
        path = self.root / "test.jsonl"
        play(self.world, spec, path, reference, verbose=False)
        with self.assertRaisesRegex(ValueError, "world mismatch"):
            replay(load_world(), path)
        path.write_text(path.read_text().replace("137.074", "137.070"))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            replay(self.world, path)

    def test_single_core_with_thin_beds_and_missing_chemistry(self):
        col = {
            "x": 1,
            "y": 2,
            "stack": [
                {"thickness_m": m, "trace_ppm": {} if v is None else {"Cu": v}}
                for m, v in [(0, 800), (0.5, 900), (2, None), (1, 2), (1, 6), (1, 4)]
            ],
        }
        raw = {"format": cores.FORMAT, "seed": 11, "columns": [col]}
        path = self.root / "core.json"

        def read():
            path.write_text(json.dumps(raw))
            return load_world(path)

        game = Expedition(read())
        self.assertEqual(game.read(game.required[0]), 6)
        self.assertEqual(game.sites[game.required[0]]["depth_mm"], 4000)
        self.assertEqual(game.sites[game.required[0]]["bed"], 5)
        with self.assertRaisesRegex(ValueError, "no core trial"):
            Expedition(read(), trial=1)
        with self.assertRaisesRegex(ValueError, "no core trial"):
            Expedition(read(), element="Li")
        col["stack"][-1]["trace_ppm"]["Cu"] = 6
        with self.assertRaisesRegex(ValueError, "no core trial"):
            Expedition(read())
        for bad in [-1, float("nan"), float("inf"), True]:
            col["stack"][-1]["trace_ppm"]["Cu"] = bad
            with self.assertRaisesRegex(ValueError, "chemistry"):
                read()
        col["stack"][-1]["trace_ppm"]["Cu"] = 0
        col["stack"][0]["thickness_m"] = -1
        with self.assertRaisesRegex(ValueError, "thickness"):
            read()
        col["stack"][0]["thickness_m"] = 1
        raw["columns"].append(col)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            read()

    def test_external_file_and_preflight_before_network(self):
        file = FIXTURES.joinpath("cores-22-24.json")
        self.assertEqual(load_world(str(file)), self.world)
        for options in (["--task", "iron"], ["--assay-cycle"], ["--trial", "1000"]):
            out = self.root / "model"
            args = [
                "worldeval",
                "run",
                "--model",
                "example",
                "--world",
                "cores",
                "--out",
                str(out),
                *options,
            ]
            with (
                patch("sys.argv", args),
                patch("worldeval.runner.ask") as ask,
                redirect_stderr(io.StringIO()),
            ):
                with self.assertRaises((SystemExit, ValueError)):
                    execute()
                ask.assert_not_called()
            self.assertFalse(out.exists())
        out = self.root / "successful"
        with (
            patch(
                "sys.argv", ["worldeval", "demo", "--world", "cores", "--out", str(out)]
            ),
            redirect_stdout(io.StringIO()),
        ):
            execute()
        report = diagnose(self.world, out)
        self.assertEqual(report["protocol"], cores.PROTOCOL)
        self.assertEqual(report["verified"], 1)
        self.assertEqual(report["episodes"][0]["core"]["scanned"], 3)
