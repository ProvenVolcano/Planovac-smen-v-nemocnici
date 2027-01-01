"""Basic tests. Run: python -m unittest -v"""
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import model as model_module
from config import load_config
from model import Model
from output import save_csv
from parallel import Computation
from solver import solve
from template import create_template


def make_input(rules=(), doctors=("Adam", "Barbora"), days=2):
    """Creates a small input. Without parameters, it is the example VO1."""

    max_one_daily = {"type": "max_shifts", "doctor": "*", "count": 1, "per": "day"}

    return {
        "period": {"from": "2027-01-04", "length": days},  # 4 January 2027 is a Monday
        "shifts": ["day", "night"],
        "doctors": list(doctors),
        "staffing": {"day": 1, "night": 1},
        "rules": [max_one_daily, *rules],
    }


def solve_all(data):
    return list(solve(Model(data)))


class TestSolver(unittest.TestCase):

    def test_vo1_has_four_schedules(self):
        solutions = solve_all(make_input())

        self.assertEqual(len(solutions), 4)
        self.assertEqual(len(set(solutions)), 4)  # no duplicates

    def test_prefix_split_loses_and_duplicates_nothing(self):
        model = Model(make_input(days=4))
        by_parts = []

        for prefix in solve(model, depth=3):
            by_parts.extend(solve(model, prefix))

        self.assertEqual(sorted(by_parts), sorted(solve(model)))


class TestRules(unittest.TestCase):

    THREE = ("Adam", "Barbora", "Cyril")

    def test_unavailability(self):
        rule = {"type": "unavailability", "doctor": "Adam", "days": ["mon"]}
        solutions = solve_all(make_input([rule], self.THREE))

        self.assertEqual(len(solutions), 12)
        for schedule in solutions:
            monday = schedule[0] + schedule[1]  # day and night of the first day
            self.assertNotIn("Adam", monday)

    def test_only_shift_and_forbid_after(self):
        rules = [
            {"type": "only_shift", "doctor": "Cyril", "shift": "night"},
            {"type": "forbid_after", "doctor": "*", "first": "night", "second": "day"},
        ]

        self.assertEqual(len(solve_all(make_input(rules, self.THREE))), 12)

    def test_min_shifts(self):
        rule = {"type": "min_shifts", "doctor": "Cyril", "count": 2, "per": "period"}

        self.assertEqual(len(solve_all(make_input([rule], self.THREE))), 16)

    def test_max_consecutive_days(self):
        rule = {"type": "max_consecutive_days", "doctor": "*", "shift": "night", "count": 1}

        self.assertEqual(len(solve_all(make_input([rule], self.THREE, days=3))), 96)

    def test_preferences_order_but_forbid_nothing(self):
        data = make_input(days=1)
        data["preferences"] = [{"doctor": "Adam", "shift": "night"}]
        model = Model(data)
        solutions = list(solve(model))

        self.assertEqual(len(solutions), 2)
        self.assertEqual(solutions[0], (("Barbora",), ("Adam",)))
        self.assertEqual(model.score(solutions[0]), 1)


class TestInput(unittest.TestCase):

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def test_unknown_rule_type(self):
        with self.assertRaises(ValueError):
            Model(make_input([{"type": "nonsense"}]))

    def test_unknown_doctor(self):
        rule = {"type": "unavailability", "doctor": "Zdenek", "days": ["mon"]}

        with self.assertRaises(ValueError):
            Model(make_input([rule]))

    def test_missing_key_in_file(self):
        data = make_input()
        del data["staffing"]
        path = self.folder / "bad.json"
        path.write_text(json.dumps(data), encoding="utf-8")

        with self.assertRaises(ValueError):
            load_config(path)

    def test_template_contains_all_rules(self):
        path = self.folder / "template.json"
        create_template(path)
        data = json.loads(path.read_text(encoding="utf-8"))

        types = {p["type"] for p in data["rules"]}
        self.assertEqual(types, set(model_module.RULES))

    def test_save_to_csv(self):
        model = Model(make_input())
        path = self.folder / "schedules.csv"
        save_csv(path, model, list(solve(model)))

        with open(path, encoding="utf-8-sig", newline="") as file:
            rows = list(csv.reader(file, delimiter=";"))

        self.assertEqual(len(rows), 1 + 4 * 4)  # header + 4 schedules with 4 shifts


class TestParallelComputation(unittest.TestCase):

    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)

        # Test logs do not belong into the real runs folder.
        replacement = patch("parallel.ROOT", folder)
        replacement.start()
        self.addCleanup(replacement.stop)

    def compute(self, data, **options):
        computation = Computation(data, 2, **options)
        self.addCleanup(computation.shutdown)
        computation.collector.join(timeout=60)  # wait for the computation to end

        self.assertFalse(computation.collector.is_alive(), "The computation did not end in time.")
        return computation

    def test_same_result_as_in_one_process(self):
        data = make_input(days=8)
        computation = self.compute(data)

        self.assertEqual(computation.status, "finished")
        self.assertEqual(computation.found_count(), 256)
        self.assertEqual(sorted(computation.solutions), sorted(solve_all(data)))

    def test_limit(self):
        computation = self.compute(make_input(days=8), limit=10)

        self.assertEqual(computation.status, "limit")
        self.assertEqual(computation.found_count(), 10)
        self.assertEqual(len(set(computation.solutions)), 10)


if __name__ == "__main__":
    unittest.main()
