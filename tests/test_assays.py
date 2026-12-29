"""Matched controls for measured chemistry versus site identity."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from worldeval.__main__ import execute
from worldeval.assays import ASSAY_PROTOCOL, SCANS, expedition, prepare, summarize
from worldeval.diagnostics import diagnose, render
from worldeval.game import ELEMENTS, PROTOCOL, load_world
from worldeval.runner import contract, make_request, play, reference, verified_episode


def control(world, shift, element="Cu"):
    base = contract(world, "prospect", 0, element, "example", 0, 64)
    return dict(base, protocol=ASSAY_PROTOCOL, assay_shift=shift)


class AssayCycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = load_world()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.log = self.folder / "Cu.jsonl"

    def test_only_the_chemical_evidence_changes(self):
        for world in (self.world, load_world("survey")):
            before = deepcopy(world)
            for element in ELEMENTS:
                normal = contract(world, "prospect", 0, element, "example", 0, 64)
                field = expedition(world, normal)
                for command in SCANS:
                    self.assertTrue(field.step(command))
                obs = field.observe()
                targets = set()
                for shift in range(3):
                    spec = control(world, shift, element)
                    game = expedition(world, spec)
                    prepare(game, spec)
                    altered = game.observe()
                    if shift == 0:
                        self.assertEqual(
                            make_request(spec, altered), make_request(normal, obs)
                        )
                    values = [obs[game.metric][k] for k in "ABC"]
                    moved = altered.pop(game.metric)
                    self.assertEqual(
                        [moved[k] for k in "ABC"], values[shift:] + values[:shift]
                    )
                    self.assertEqual(
                        altered, {k: v for k, v in obs.items() if k != game.metric}
                    )
                    self.assertEqual(game.required, [max(moved, key=moved.get)])
                    targets.add(game.required[0])
                    for _ in range(3):
                        self.assertTrue(game.step(reference(game.observe())))
                    self.assertTrue(game.grade()["passed"])
                self.assertEqual(targets, set("ABC"))
            self.assertEqual(before, world)

    def test_trajectory_replay_and_lost_sample(self):
        spec = control(self.world, 1)
        actions = iter(["go A", "go base", "wait"])
        play(self.world, spec, self.log, lambda obs: next(actions), verbose=False)
        spec, commands, grade = verified_episode(self.world, self.log)
        self.assertEqual(commands[:3], list(SCANS))
        self.assertFalse(grade["passed"])
        report = diagnose(self.world, self.log)
        row = report["episodes"][0]
        self.assertTrue(row["correct_choice"])
        self.assertEqual(row["first_loss"]["turn"], 5)
        self.assertEqual(row["first_loss"]["alternative"], ["sample", "go base"])
        self.assertEqual(report["assay_cycle"]["complete_triples"], 0)
        self.assertEqual(report["assay_cycle"]["reassigned"]["correct_samples"], 0)
        self.assertIn("Reassigned", render(report))
        data = list(map(json.loads, self.log.read_text().splitlines()))
        self.assertEqual(len([r for r in data if "request" in r]), 3)
        for change in (
            {"protocol": PROTOCOL},
            {"assay_shift": 0},
            {"assay_shift": False},
            {"assay_shift": 3},
            {"task": "iron"},
            {"rotation": 1},
        ):
            data[0]["header"] = dict(spec, **change)
            self.log.write_text("\n".join(map(json.dumps, data)))
            with self.assertRaises(ValueError):
                verified_episode(self.world, self.log)

    def test_fixed_destination_wins_once_per_triple(self):
        root = self.folder / "run"

        def decide(url, key, payload, timeout):
            obs = json.loads(payload["messages"][1]["content"])
            self.assertEqual(len(obs["Cu_ppm"]), 3)
            return json.dumps(
                {"action": {3: "go A", 2: "sample", 1: "go base"}[obs["turns_left"]]}
            ), {}

        args = [
            "worldeval",
            "run",
            "--model",
            "fixed",
            "--structured",
            "--assay-cycle",
            "--trials",
            "2",
            "--out",
            str(root),
        ]
        with (
            patch("sys.argv", args),
            patch("worldeval.runner.ask", side_effect=decide) as ask,
            redirect_stdout(io.StringIO()),
        ):
            execute()
        self.assertEqual(ask.call_count, 18)
        result = diagnose(self.world, root)
        self.assertEqual(result["counts"]["passed"], 2)
        stats = result["assay_cycle"]
        self.assertEqual(stats["complete_triples"], 2)
        self.assertEqual(stats["passed_all_three"], 0)
        self.assertIn("B A C    A A A    1/3", render(result))
        self.assertEqual(stats["chose_all_three"], 0)
        with self.assertRaises(ValueError):
            summarize(result["episodes"] * 2)

    def test_interrupted_slots_do_not_count_as_a_matched_group(self):
        root = self.folder / "partial"
        args = [
            "worldeval",
            "run",
            "--model",
            "unavailable",
            "--assay-cycle",
            "--out",
            str(root),
        ]
        with (
            patch("sys.argv", args),
            patch(
                "worldeval.runner.ask",
                side_effect=[
                    ("go B", {}),
                    ("sample", {}),
                    ("go base", {}),
                    TimeoutError(),
                ],
            ) as ask,
            redirect_stdout(io.StringIO()),
            self.assertRaises(TimeoutError),
        ):
            execute()
        self.assertEqual(ask.call_count, 4)
        result = diagnose(self.world, root)
        self.assertEqual(result["protocol"], ASSAY_PROTOCOL)
        self.assertEqual(result["verified"], 1)
        self.assertEqual(result["assay_cycle"]["original"]["passed"], 1)
        self.assertEqual(result["assay_cycle"]["complete_triples"], 0)
        self.assertEqual(result["counts"]["interrupted"], 1)
        self.assertEqual(result["counts"]["not_run"], 1)

    def test_directory_rejects_mixed_models_and_different_protocols(self):
        summary = []
        for shift in range(3):
            spec = control(self.world, shift)
            spec["model"] = "other" if shift == 2 else "example"
            log = self.folder / f"test-{shift}.jsonl"
            grade = play(self.world, spec, log, reference, verbose=False)
            summary.append(dict(spec, grade=grade, status="passed", log=log.name))
        index = self.folder / "summary.json"
        index.write_text(json.dumps(summary))
        with self.assertRaisesRegex(ValueError, "mixed assay model settings"):
            diagnose(self.world, self.folder)
        summary[-1] = {"task": "prospect", "element": "Cu", "status": "interrupted"}
        index.write_text(json.dumps(summary))
        with self.assertRaisesRegex(ValueError, "mixed run protocols"):
            diagnose(self.world, self.folder)

    def test_incompatible_options_are_rejected_before_calls(self):
        for flags in (["--rotate"], ["--task", "all"], ["--task", "watershed"]):
            args = ["worldeval", "run", "--model", "dummy", "--assay-cycle", *flags]
            with (
                patch("sys.argv", args),
                patch("worldeval.runner.ask") as ask,
                redirect_stderr(io.StringIO()),
            ):
                with self.assertRaises(SystemExit):
                    execute()
                ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
