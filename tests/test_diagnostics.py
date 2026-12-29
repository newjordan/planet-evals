"""Recovery tests use the simulator to execute candidate continuations offline."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from worldeval.__main__ import execute
from worldeval.diagnostics import completion, diagnose, first_loss, render
from worldeval.game import ELEMENTS, TASKS, Expedition, load_world
from worldeval.runner import contract, play, reference


class Diagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = load_world()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.log = self.root / "prospect-Cu.jsonl"
        self.spec = contract(self.world, "prospect", 0, "Cu", "dummy", 0, 64)

    def test_win_paths_all_elements_tasks_and_labelings(self):
        for world in [self.world, load_world("survey")]:
            for task in TASKS:
                if world is not self.world and task == "iron":
                    continue
                for el in ELEMENTS if task == "prospect" else ["Cu"]:
                    for rotation in range(3):
                        game = Expedition(world, task, 0, el, rotation)
                        plan, reason = completion(game)
                        self.assertIsNone(reason)
                        for action in plan:
                            self.assertTrue(game.step(action))
                        self.assertTrue(game.grade()["passed"])
                        self.assertEqual(completion(game), ([], None))

    def test_reachability_agrees_with_exhaustive_field_play(self):
        # Independent search. All site choices, samples, returns, and time
        # losses are possible. Scans and rejected commands cost the same as
        # waiting and cannot affect any physical resource or objective.
        for task in ("prospect", "watershed", "transect"):
            self.assertTrue(self.check_all_states(Expedition(self.world, task), {}))

    def check_all_states(self, game, seen):
        key = game.where, game.turn, game.fuel, tuple(game.samples)
        if key not in seen:
            if game.done:
                reachable = game.grade()["passed"]
            else:
                reachable = False
                for command in game.observe()["commands"]:
                    if command.startswith("scan "):
                        continue
                    child = deepcopy(game)
                    self.assertTrue(child.step(command))
                    reachable |= self.check_all_states(child, seen)
            seen[key] = reachable
            self.assertEqual(
                completion(game)[0] is not None, reachable, (game.task, key)
            )
        return seen[key]

    def test_rejects_the_first_truly_fatal_choice(self):
        # The first move is a recoverable detour for trial 1.
        game = Expedition(self.world, trial=1)
        loss = first_loss(game, ["go B", "sample", "wait", "wait", "wait", "wait"])
        self.assertEqual((loss["turn"], loss["reason"]), (2, "sample"))
        self.assertEqual(loss["alternative"], ["go A", "sample", "go base"])
        # On trial 0 the initial move alone already rules out returning with B.
        loss = first_loss(
            Expedition(self.world),
            ["go A", "sample", "go base", "wait", "wait", "wait"],
        )
        self.assertEqual((loss["turn"], loss["reason"]), (1, "fuel"))

    def test_iron_partial_orders_and_water_floor(self):
        game = Expedition(self.world, "iron")
        for action in ("split 400", "go C", "sample", "go base", "reduce 400"):
            self.assertTrue(game.step(action))
        self.assertEqual(completion(game), (["split 406", "reduce 406"], None))
        self.assertTrue(game.step("split 450"))
        self.assertEqual(completion(game), (["reduce 406"], None))
        self.assertTrue(game.step("split 1"))
        self.assertEqual(completion(game), (None, "reserve"))
        loss = first_loss(Expedition(self.world, "iron"), ["split 851"] + ["wait"] * 7)
        self.assertEqual(loss["reason"], "reserve")
        self.assertEqual(loss["turn"], 1)
        self.assertEqual(loss["alternative"][-2:], ["split 806", "reduce 806"])

    def test_rejections_consume_turns_without_leaking_raw_output(self):
        actions = iter(["wait"] * 3 + ["irrelevant text"] + ["wait"] * 2)
        play(self.world, self.spec, self.log, lambda obs: next(actions), verbose=False)
        report = diagnose(self.world, self.log)
        loss = report["episodes"][0]["first_loss"]
        self.assertFalse(loss["accepted"])
        self.assertIsNone(loss["action"])
        self.assertEqual((loss["turn"], loss["reason"]), (4, "turns"))
        self.assertNotIn("irrelevant text", json.dumps(report))
        self.assertIn("[rejected]", render(report))

    def test_directory_checks_legacy_scores_and_accounts_for_absent_slots(self):
        grade = play(self.world, self.spec, self.log, reference, verbose=False)
        row = {"task": "prospect", "element": "Cu", "status": "passed", "grade": grade}
        summary = self.root / "summary.json"
        other = [
            {"task": "watershed", "element": None, "status": s}
            for s in ("interrupted", "invalid", "not_run")
        ]
        summary.write_text(json.dumps([row, *other]))
        report = diagnose(self.world, self.root)
        self.assertEqual(report["verified"], 1)
        self.assertEqual(report["counts"]["passed"], 1)
        self.assertEqual(report["counts"]["failed"], 0)
        self.assertIn("1/4 verified", render(report))
        for bad in [
            [row, row],
            [dict(row, status="failed")],
            [dict(row, trial=4)],
            [dict(row, grade={})],
            [dict(row, log="../outside.jsonl")],
        ]:
            summary.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                diagnose(self.world, self.root)

    def test_cli_and_tampered_trace(self):
        actions = iter(["scan A", "scan B", "scan C", "go B", "go base", "wait"])
        play(self.world, self.spec, self.log, lambda obs: next(actions), verbose=False)
        output = io.StringIO()
        with (
            patch("sys.argv", ["worldeval", "diagnose", str(self.log), "--json"]),
            redirect_stdout(output),
        ):
            execute()
        report = json.loads(output.getvalue())
        loss = report["episodes"][0]["first_loss"]
        self.assertEqual((loss["turn"], loss["reason"]), (5, "both"))
        self.assertEqual(loss["alternative"], ["sample", "go base"])
        self.assertEqual(report["decisions"]["missed_pickups_after_all_scans"], 1)
        with self.assertRaises(ValueError):
            diagnose(load_world("survey"), self.log)
        data = self.log.read_text().splitlines()
        row = json.loads(data[2])
        row["after"]["fuel"] += 1
        data[2] = json.dumps(row)
        self.log.write_text("\n".join(data))
        with self.assertRaises(ValueError):
            diagnose(self.world, self.log)


if __name__ == "__main__":
    unittest.main()
