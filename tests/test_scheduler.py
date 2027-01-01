"""Basic tests. Run: python -m unittest -v"""
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import model as model_module
from src.config import load_config
from src.model import Model
from src.output import save_csv
from src.parallel import Computation
from src.solver import solve
from src.template import create_template


def make_input(rules=(), doctors=("Adam", "Barbora"), days=2):
    """
    Creates a small input; without parameters it is the example VO1.

    :param rules: Rules added to the limit of one shift a day.
    :param doctors: Names of the doctors.
    :param days: Number of days.
    :return: Dictionary with input data.
    """

    max_one_daily = {"type": "max_shifts", "doctor": "*", "count": 1, "per": "day"}

    return {
        "period": {"from": "2027-01-04", "length": days},  # 4 January 2027 is a Monday
        "shifts": ["day", "night"],
        "doctors": list(doctors),
        "staffing": {"day": 1, "night": 1},
        "rules": [max_one_daily, *rules],
    }


def solve_all(data):
    """
    Solves an input in a single process.

    :param data: Input data.
    :return: List of all schedules.
    """

    return list(solve(Model(data)))


class TestSolver(unittest.TestCase):

    def test_vo1_has_four_schedules(self):
        """
        Checks that VO1 has four different schedules.
        """

        solutions = solve_all(make_input())

        self.assertEqual(len(solutions), 4)
        self.assertEqual(len(set(solutions)), 4)  # no duplicates

    def test_prefix_split_loses_and_duplicates_nothing(self):
        """
        Checks that splitting into prefixes gives the same schedules.
        """

        model = Model(make_input(days=4))
        by_parts = []

        for prefix in solve(model, depth=3):
            by_parts.extend(solve(model, prefix))

        self.assertEqual(sorted(by_parts), sorted(solve(model)))


class TestRules(unittest.TestCase):

    THREE = ("Adam", "Barbora", "Cyril")

    def test_unavailability(self):
        """
        Checks the unavailability rule.
        """

        rule = {"type": "unavailability", "doctor": "Adam", "days": ["mon"]}
        solutions = solve_all(make_input([rule], self.THREE))

        self.assertEqual(len(solutions), 12)
        for schedule in solutions:
            monday = schedule[0] + schedule[1]  # day and night of the first day
            self.assertNotIn("Adam", monday)

    def test_only_shift_and_forbid_after(self):
        """
        Checks the rules only_shift and forbid_after together.
        """

        rules = [
            {"type": "only_shift", "doctor": "Cyril", "shift": "night"},
            {"type": "forbid_after", "doctor": "*", "first": "night", "second": "day"},
        ]

        self.assertEqual(len(solve_all(make_input(rules, self.THREE))), 12)

    def test_min_shifts(self):
        """
        Checks the minimum number of shifts.
        """

        rule = {"type": "min_shifts", "doctor": "Cyril", "count": 2, "per": "period"}

        self.assertEqual(len(solve_all(make_input([rule], self.THREE))), 16)

    def test_max_consecutive_days(self):
        """
        Checks the maximum number of days in a row.
        """

        rule = {"type": "max_consecutive_days", "doctor": "*", "shift": "night", "count": 1}

        self.assertEqual(len(solve_all(make_input([rule], self.THREE, days=3))), 96)

    def test_preferences_order_but_forbid_nothing(self):
        """
        Checks that preferences only change the order.
        """

        data = make_input(days=1)
        data["preferences"] = [{"doctor": "Adam", "shift": "night"}]
        model = Model(data)
        solutions = list(solve(model))

        self.assertEqual(len(solutions), 2)
        self.assertEqual(solutions[0], (("Barbora",), ("Adam",)))
        self.assertEqual(model.score(solutions[0]), 1)


class TestInput(unittest.TestCase):

    def setUp(self):
        """
        Creates a temporary folder for one test.
        """

        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def test_unknown_rule_type(self):
        """
        Checks that an unknown rule type is rejected.
        """

        with self.assertRaises(ValueError):
            Model(make_input([{"type": "nonsense"}]))

    def test_unknown_doctor(self):
        """
        Checks that an unknown doctor is rejected.
        """

        rule = {"type": "unavailability", "doctor": "Zdenek", "days": ["mon"]}

        with self.assertRaises(ValueError):
            Model(make_input([rule]))

    def test_missing_key_in_file(self):
        """
        Checks that a file with a missing key is rejected.
        """

        data = make_input()
        del data["staffing"]
        path = self.folder / "bad.json"
        path.write_text(json.dumps(data), encoding="utf-8")

        with self.assertRaises(ValueError):
            load_config(path)

    def test_template_contains_all_rules(self):
        """
        Checks that the template has every rule type.
        """

        path = self.folder / "template.json"
        create_template(path)
        data = json.loads(path.read_text(encoding="utf-8"))

        types = {p["type"] for p in data["rules"]}
        self.assertEqual(types, set(model_module.RULES))

    def test_save_to_csv(self):
        """
        Checks the number of rows in the CSV file.
        """

        model = Model(make_input())
        path = self.folder / "schedules.csv"
        save_csv(path, model, list(solve(model)))

        with open(path, encoding="utf-8-sig", newline="") as file:
            rows = list(csv.reader(file, delimiter=";"))

        self.assertEqual(len(rows), 1 + 4 * 4)  # header + 4 schedules with 4 shifts


class TestParallelComputation(unittest.TestCase):

    def setUp(self):
        """
        Redirects the logs of the test into a temporary folder.
        """

        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)

        # Test logs do not belong into the real runs folder.
        replacement = patch("parallel.ROOT", folder)
        replacement.start()
        self.addCleanup(replacement.stop)

    def compute(self, data, **options):
        """
        Runs a computation with two processes and waits for its end.

        :param data: Input data.
        :param options: Optional limit and timeout.
        :return: The finished Computation.
        """

        computation = Computation(data, 2, **options)
        self.addCleanup(computation.shutdown)
        computation.collector.join(timeout=60)  # wait for the computation to end

        self.assertFalse(computation.collector.is_alive(), "The computation did not end in time.")
        return computation

    def test_same_result_as_in_one_process(self):
        """
        Compares the parallel result with a single process.
        """

        data = make_input(days=8)
        computation = self.compute(data)

        self.assertEqual(computation.status, "finished")
        self.assertEqual(computation.found_count(), 256)
        self.assertEqual(sorted(computation.solutions), sorted(solve_all(data)))

    def test_limit(self):
        """
        Checks that the limit is exact.
        """

        computation = self.compute(make_input(days=8), limit=10)

        self.assertEqual(computation.status, "limit")
        self.assertEqual(computation.found_count(), 10)
        self.assertEqual(len(set(computation.solutions)), 10)


if __name__ == "__main__":
    unittest.main()
