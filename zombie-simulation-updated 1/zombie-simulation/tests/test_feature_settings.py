"""Form settings for the game features: parsing, applying, and reaching workers."""

from __future__ import annotations

import pickle
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import simulation_config as cfg  # noqa: E402
from src import feature_settings as fs  # noqa: E402
from src.sector_task import build_sector_tasks, simulate_sector_task  # noqa: E402
from src.spawner import build_agents  # noqa: E402


def form(**changes):
    values = fs.form_values()
    values.update(changes)
    return values


class FormValuesTests(unittest.TestCase):
    def test_the_form_starts_with_the_current_config(self):
        values = fs.form_values()
        self.assertEqual(values["MUTATIONS_ENABLED"], cfg.MUTATIONS_ENABLED)
        self.assertEqual(values["ZOMBIE_MUTATION_CHANCE"], str(cfg.ZOMBIE_MUTATION_CHANCE))

    def test_every_setting_names_a_real_config_value(self):
        for setting in fs.SETTINGS:
            self.assertTrue(hasattr(cfg, setting.name), setting.name)

    def test_unedited_form_parses_to_the_current_config(self):
        self.assertEqual(fs.parse(fs.form_values()), fs.snapshot())


class ParseTests(unittest.TestCase):
    def test_numbers_are_parsed_to_their_types(self):
        parsed = fs.parse(form(ZOMBIE_MUTATION_CHANCE="0.5", CHAMPION_HUMAN_TIER_UPGRADE="2"))
        self.assertEqual(parsed["ZOMBIE_MUTATION_CHANCE"], 0.5)
        self.assertIsInstance(parsed["CHAMPION_HUMAN_TIER_UPGRADE"], int)
        self.assertEqual(parsed["CHAMPION_HUMAN_TIER_UPGRADE"], 2)

    def test_checkboxes_are_parsed_to_bools(self):
        parsed = fs.parse(form(GROUPING_ENABLED=True, HUMAN_RETREAT_ENABLED=False))
        self.assertIs(parsed["GROUPING_ENABLED"], True)
        self.assertIs(parsed["HUMAN_RETREAT_ENABLED"], False)

    def test_a_blank_number_keeps_the_current_value(self):
        parsed = fs.parse(form(HUMAN_RETREAT_DISTANCE="  "))
        self.assertEqual(parsed["HUMAN_RETREAT_DISTANCE"], cfg.HUMAN_RETREAT_DISTANCE)

    def test_text_that_is_not_a_number_is_rejected_by_label(self):
        with self.assertRaisesRegex(ValueError, "Mutation chance"):
            fs.parse(form(ZOMBIE_MUTATION_CHANCE="lots"))

    def test_a_chance_outside_zero_to_one_is_rejected(self):
        for bad in ("-0.1", "1.5"):
            with self.assertRaises(ValueError, msg=bad):
                fs.parse(form(ZOMBIE_MUTATION_CHANCE=bad))

    def test_the_bounds_themselves_are_accepted(self):
        for ok in ("0", "1"):
            self.assertEqual(
                fs.parse(form(HUMAN_MODIFIER_CHANCE=ok))["HUMAN_MODIFIER_CHANCE"], float(ok)
            )

    def test_a_negative_distance_is_rejected(self):
        with self.assertRaises(ValueError):
            fs.parse(form(GROUP_SPREAD="-1"))

    def test_nan_and_infinity_are_rejected(self):
        for bad in ("nan", "inf"):
            with self.assertRaises(ValueError, msg=bad):
                fs.parse(form(GROUP_SPREAD=bad))

    def test_a_fractional_tier_upgrade_is_rejected(self):
        with self.assertRaises(ValueError):
            fs.parse(form(CHAMPION_HUMAN_TIER_UPGRADE="1.5"))


class ApplyTests(unittest.TestCase):
    def test_apply_sets_the_config_values(self):
        with patch.multiple(cfg, GROUPING_ENABLED=False, GROUP_SPREAD=3.0):
            fs.apply({"GROUPING_ENABLED": True, "GROUP_SPREAD": 7.5})
            self.assertTrue(cfg.GROUPING_ENABLED)
            self.assertEqual(cfg.GROUP_SPREAD, 7.5)

    def test_apply_ignores_names_that_are_not_form_settings(self):
        with self.assertRaises(KeyError):
            fs.apply({"MAX_AGENTS": 1})

    def test_apply_changes_nothing_if_any_value_is_bad(self):
        before = fs.snapshot()
        with self.assertRaises(KeyError):
            fs.apply({"GROUP_SPREAD": 9.0, "NOT_A_SETTING": 1})
        self.assertEqual(fs.snapshot(), before)


class ReachesWorkersTests(unittest.TestCase):
    """Workers are spawned processes: the form's values must travel with the task."""

    def test_tasks_carry_the_current_settings_and_can_be_pickled(self):
        agents = build_agents(20, 20, random.Random(1))
        (task, *_rest) = build_sector_tasks(agents, 1, 1)
        self.assertEqual(task.settings, fs.snapshot())
        pickle.loads(pickle.dumps(task))

    def test_a_worker_applies_the_settings_the_task_carries(self):
        agents = build_agents(20, 20, random.Random(1))
        (task, *_rest) = build_sector_tasks(agents, 1, 1)
        task.settings = {**task.settings, "GROUP_SPREAD": 9.25}
        with patch.object(cfg, "GROUP_SPREAD", 3.0):
            simulate_sector_task(task)
            self.assertEqual(cfg.GROUP_SPREAD, 9.25)


if __name__ == "__main__":
    unittest.main()
