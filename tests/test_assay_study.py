"""Protect the published control results from changes to the simulator."""

import json
import unittest

from tools.assay_study import FILE, MODELS, verify


class PublishedAssays(unittest.TestCase):
    def test_complete_evidence(self):
        data = json.loads(FILE.read_text(encoding="utf-8"))
        verify(data, quiet=True)
        data["models"][MODELS[0]]["summary"]["passed_all_three"] += 1
        with self.assertRaisesRegex(ValueError, "recorded scores"):
            verify(data, quiet=True)

    def test_missing_assignments_and_free_text(self):
        data = json.loads(FILE.read_text(encoding="utf-8"))
        decisions = data["models"][MODELS[0]]["decisions"]["Cu"]
        decisions[0][0] = "an unrecognized action"
        with self.assertRaisesRegex(ValueError, "legal command"):
            verify(data, quiet=True)
        decisions.pop()
        with self.assertRaisesRegex(ValueError, "all three"):
            verify(data, quiet=True)
