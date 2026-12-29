"""Protect the measurements in the compact local borehole study."""

import json
import unittest

from tools.core_study import FILE, verify
from worldeval import Expedition, load_world
from worldeval.diagnostics import core_result, core_totals


class CoreStudy(unittest.TestCase):
    def test_evidence_replays(self):
        data = json.loads(FILE.read_text())
        totals = verify(data)
        self.assertEqual(totals["phi-mini"]["episodes"], 42)
        for model, result in totals.items():
            self.assertEqual(result["episodes"], len(data["models"][model]["episodes"]))
            self.assertLessEqual(result["passed"], result["correct_bed"])
            self.assertLessEqual(result["correct_bed"], result["sampled"])

    def test_reject_wrong_commands_totals_and_duplicates(self):
        for edit in ("extra", "score", "duplicate", "missing"):
            with self.subTest(edit=edit):
                data = json.loads(FILE.read_text())
                model = data["models"]["phi-mini"]
                if edit == "extra":
                    model["episodes"][0]["commands"][0] = "free form"
                elif edit == "score":
                    model["summary"]["passed"] += 1
                elif edit == "duplicate":
                    model["episodes"][1] = model["episodes"][0]
                else:
                    model["episodes"].pop()
                with self.assertRaises(ValueError):
                    verify(data)

    def test_first_descent_and_completed_denominator(self):
        game = Expedition(load_world("cores"))

        def episode(commands):
            record, grade = core_result(game, commands)
            return {"core": record, "grade": grade, "first_loss": None}

        no_move = episode(["scan A", "scan B", "scan C", "wait", "wait", "wait"])
        self.assertIsNone(no_move["core"]["scans_before_descent"])
        self.assertIsNone(no_move["core"]["first_bed"])
        guess = episode(["go C", "sample", "go base"])
        full = episode(["scan C", "scan A", "scan B", "go C", "sample", "go base"])
        missing = episode(["bad command", "go C", "go base", "wait", "wait", "wait"])
        stats = core_totals([{"status": "not_run"}, no_move, guess, full, missing])
        self.assertEqual(
            stats,
            {
                "episodes": 4,
                "calls": 21,
                "passed": 2,
                "correct_bed": 2,
                "sampled": 2,
                "first_descent_correct": 3,
                "surveyed_before_descent": 1,
                "lost_to_fuel": 0,
            },
        )
        self.assertEqual(game.turn, 0)
