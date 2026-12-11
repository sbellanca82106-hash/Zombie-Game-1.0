"""Fixes from the stress test: settings check, DB error wording, sector warning, counts."""

from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

import main  # noqa: E402
from config import simulation_config as cfg  # noqa: E402
from db.errors import describe_db_error  # noqa: E402
from src.config_check import check_settings  # noqa: E402


def settings_with(**overrides):
    """A copy of the real settings with some values replaced."""
    values = {name: getattr(cfg, name) for name in dir(cfg) if name.isupper()}
    values.update(overrides)
    return SimpleNamespace(**values)


class SettingsCheckTests(unittest.TestCase):
    def test_the_shipped_settings_have_no_problems(self):
        self.assertEqual(check_settings(settings_with()), [])

    def _assert_names(self, problems, *names):
        text = "\n".join(problems)
        self.assertTrue(problems, "expected a problem to be reported")
        for name in names:
            self.assertIn(name, text)

    def test_a_zero_group_cell_is_reported(self):
        self._assert_names(check_settings(settings_with(GROUP_CELL=0)), "GROUP_CELL")

    def test_a_negative_group_cell_is_reported(self):
        self._assert_names(check_settings(settings_with(GROUP_CELL=-3.0)), "GROUP_CELL")

    def test_group_cell_is_ignored_when_grouping_and_focus_fire_are_off(self):
        problems = check_settings(settings_with(
            GROUP_CELL=0, GROUPING_ENABLED=False, FOCUS_FIRE_ENABLED=False))
        self.assertEqual(problems, [])

    def test_empty_mutations_with_a_chance_are_reported(self):
        self._assert_names(
            check_settings(settings_with(ZOMBIE_MUTATIONS={})),
            "ZOMBIE_MUTATIONS", "ZOMBIE_MUTATION_CHANCE")

    def test_empty_mutations_are_fine_when_mutations_are_off_or_chance_is_zero(self):
        self.assertEqual(check_settings(settings_with(
            ZOMBIE_MUTATIONS={}, MUTATIONS_ENABLED=False)), [])
        self.assertEqual(check_settings(settings_with(
            ZOMBIE_MUTATIONS={}, ZOMBIE_MUTATION_CHANCE=0)), [])

    def test_empty_weapon_kinds_are_reported(self):
        self._assert_names(
            check_settings(settings_with(HUMAN_WEAPON_KINDS={})), "HUMAN_WEAPON_KINDS")
        self.assertEqual(check_settings(settings_with(
            HUMAN_WEAPON_KINDS={}, SURVIVOR_GEAR_ENABLED=False)), [])

    def test_empty_modifiers_with_a_chance_are_reported(self):
        self._assert_names(
            check_settings(settings_with(HUMAN_MODIFIERS={})),
            "HUMAN_MODIFIERS", "HUMAN_MODIFIER_CHANCE")
        self.assertEqual(check_settings(settings_with(
            HUMAN_MODIFIERS={}, HUMAN_MODIFIER_CHANCE=0)), [])

    def test_an_inverted_range_is_reported_by_name(self):
        for name in ("HUMAN_HEALTH_RANGE", "HUMAN_SPEED_RANGE", "ZOMBIE_HEALTH_RANGE",
                     "ZOMBIE_SPEED_RANGE", "CHAMPION_STAT_UPGRADE_RANGE"):
            with self.subTest(name=name):
                self._assert_names(check_settings(settings_with(**{name: (9, 2)})), name)

    def test_a_tier_or_strength_range_below_one_is_reported(self):
        self._assert_names(
            check_settings(settings_with(HUMAN_WEAPON_TIER_RANGE=(0, 0))),
            "HUMAN_WEAPON_TIER_RANGE")
        self._assert_names(
            check_settings(settings_with(ZOMBIE_STRENGTH_RANGE=(0, 3))),
            "ZOMBIE_STRENGTH_RANGE")

    def test_every_problem_is_listed_not_just_the_first(self):
        problems = check_settings(settings_with(GROUP_CELL=0, HUMAN_MODIFIERS={}))
        self.assertEqual(len(problems), 2)

    def test_a_range_that_is_not_a_pair_is_reported(self):
        self._assert_names(
            check_settings(settings_with(HUMAN_HEALTH_RANGE=(100,))), "HUMAN_HEALTH_RANGE")


class RunRefusesBadSettingsTests(unittest.TestCase):
    def test_handle_simulation_stops_before_touching_the_database(self):
        args = main.build_arg_parser().parse_args(["--run", "--headless"])
        out = io.StringIO()
        with patch.object(cfg, "GROUP_CELL", 0), \
                patch.object(main, "ensure_database") as ensure, \
                redirect_stdout(out):
            result = main.handle_simulation({}, args)
        self.assertFalse(result)
        ensure.assert_not_called()
        self.assertIn("GROUP_CELL", out.getvalue())
        self.assertIn("simulation_config.py", out.getvalue())


class DbErrorWordingTests(unittest.TestCase):
    def test_a_connection_failure_still_says_could_not_reach(self):
        lines = describe_db_error(psycopg.OperationalError("connection refused"))
        self.assertIn("Could not reach PostgreSQL", lines[0])
        self.assertIn("connection refused", "\n".join(lines))

    def test_a_check_violation_is_not_called_a_connection_problem(self):
        exc = psycopg.errors.CheckViolation(
            'new row violates check constraint "humans_weapon_tier_check"')
        text = "\n".join(describe_db_error(exc))
        self.assertNotIn("Could not reach", text)
        self.assertIn("humans_weapon_tier_check", text)
        self.assertIn("simulation_config.py", text)

    def test_other_database_errors_get_a_neutral_heading(self):
        text = "\n".join(describe_db_error(psycopg.errors.SyntaxError("bad sql")))
        self.assertNotIn("Could not reach", text)
        self.assertIn("bad sql", text)


class SingleSectorWarningTests(unittest.TestCase):
    def test_no_warning_for_small_runs_or_automatic_sectors(self):
        self.assertIsNone(main._single_sector_warning(1, 400))
        self.assertIsNone(main._single_sector_warning(0, 100_000))
        self.assertIsNone(main._single_sector_warning(None, 100_000))
        self.assertIsNone(main._single_sector_warning(4, 100_000))

    def test_a_big_single_sector_run_is_warned_about(self):
        text = main._single_sector_warning(1, 20_000)
        self.assertIn("--sectors 1", text)
        self.assertIn("20,000", text)
        self.assertIn("--sectors 0", text)


class NegativeCountTests(unittest.TestCase):
    def test_negative_counts_are_rejected_by_the_argument_parser(self):
        for flag in ("--humans", "--zombies"):
            with self.subTest(flag=flag), redirect_stdout(io.StringIO()), \
                    patch("sys.stderr", new_callable=io.StringIO) as err:
                with self.assertRaises(SystemExit) as caught:
                    main.build_arg_parser().parse_args(["--run", flag, "-5"])
                self.assertEqual(caught.exception.code, 2)
                self.assertIn("0 or more", err.getvalue())

    def test_zero_and_positive_counts_still_parse(self):
        args = main.build_arg_parser().parse_args(["--run", "--humans", "0", "--zombies", "7"])
        self.assertEqual((args.humans, args.zombies), (0, 7))


if __name__ == "__main__":
    unittest.main()
