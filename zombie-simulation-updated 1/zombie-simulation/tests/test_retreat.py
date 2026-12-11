"""Survivor retreat: a faster human backs away from a zombie that gets too close."""

from __future__ import annotations

import math
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import simulation_config as cfg  # noqa: E402
from runtime import accelerator as accel_mod  # noqa: E402
from src.human import Human  # noqa: E402
from src.sector_engine import _plan_moves, _plan_moves_accel  # noqa: E402
from src.sector_task import build_sector_tasks, simulate_sector_task  # noqa: E402
from src.spawner import build_agents  # noqa: E402
from src.zombie import Zombie  # noqa: E402
from utils.spatial import SpatialIndex  # noqa: E402

BOUNDS = (-100.0, -100.0, 100.0, 100.0)


# These tests are about the mechanism, not the shipped default, so they fix the
# distance their zombie positions are written for.
_PATCH = patch.object(cfg, "HUMAN_RETREAT_DISTANCE", 5.0)


def setUpModule():
    _PATCH.start()


def tearDownModule():
    _PATCH.stop()


def human(x, y, speed=5, tier=2, aid=1):
    return Human(agent_id=aid, agent_type="human", is_alive=True, x_pos=x, y_pos=y,
                 health=100, speed=speed, weapon_tier=tier)


def zombie(x, y, speed=3, aid=100):
    return Zombie(agent_id=aid, agent_type="zombie", is_alive=True, x_pos=x, y_pos=y,
                  health=100, speed=speed, strength=3)


def plan_one(agent, others):
    index = SpatialIndex(others, bounds=BOUNDS)
    (plan,) = _plan_moves([agent], index, BOUNDS)
    return plan


class RetreatTests(unittest.TestCase):
    def test_a_faster_human_backs_away_from_a_close_zombie(self):
        h, z = human(0, 0, speed=5), zombie(3, 0, speed=3)
        plan = plan_one(h, [z])
        self.assertLess(plan.new_x, h.x_pos)               # moved away along x
        self.assertGreater(abs(plan.new_x - z.x_pos), 3)   # gap grew

    def test_retreat_moves_at_most_the_humans_speed(self):
        plan = plan_one(human(0, 0, speed=5), [zombie(3, 0, speed=3)])
        self.assertAlmostEqual(plan.moved, 5.0)

    def test_a_human_that_is_not_faster_does_not_retreat(self):
        for speed in (3, 2):
            h, z = human(0, 0, speed=speed), zombie(3, 0, speed=3)
            plan = plan_one(h, [z])
            self.assertGreaterEqual(plan.new_x, h.x_pos, speed)

    def test_a_zombie_further_than_the_retreat_distance_is_approached_as_before(self):
        far = cfg.HUMAN_RETREAT_DISTANCE + 4.0
        h, z = human(0, 0, speed=5, tier=6), zombie(far, 0, speed=3)  # range 15 > far
        plan = plan_one(h, [z])
        self.assertGreaterEqual(plan.new_x, h.x_pos)

    def test_zombies_never_retreat(self):
        z, h = zombie(0, 0, speed=5), human(3, 0, speed=1)
        index = SpatialIndex([h], bounds=BOUNDS)
        (plan,) = _plan_moves([z], index, BOUNDS)
        self.assertGreater(plan.new_x, z.x_pos)

    def test_switching_it_off_restores_the_original_movement(self):
        h, z = human(0, 0, speed=5), zombie(3, 0, speed=3)
        with patch.object(cfg, "HUMAN_RETREAT_ENABLED", False):
            plan = plan_one(h, [z])
        self.assertGreaterEqual(plan.new_x, h.x_pos)

    def test_retreat_respects_the_map_bounds(self):
        h, z = human(-99, 0, speed=5), zombie(-96, 0, speed=3)
        plan = plan_one(h, [z])
        self.assertGreaterEqual(plan.new_x, BOUNDS[0])


class BackendParityTests(unittest.TestCase):
    def _compare(self, accel):
        rng = random.Random(21)
        agents = build_agents(60, 60, rng)
        humans = [a for a in agents if a.agent_type == "human"]
        zombies = [a for a in agents if a.agent_type == "zombie"]
        index = SpatialIndex(zombies, bounds=BOUNDS)
        scalar = _plan_moves(humans, index, BOUNDS)
        batched = _plan_moves_accel(humans, zombies, BOUNDS, accel)
        self.assertEqual(len(scalar), len(batched))
        for a, b in zip(scalar, batched):
            self.assertEqual(a.agent_id, b.agent_id)
            self.assertAlmostEqual(a.new_x, b.new_x, places=9)
            self.assertAlmostEqual(a.new_y, b.new_y, places=9)

    def test_python_accelerator_matches_the_scalar_planner(self):
        self._compare(accel_mod.PythonAccelerator())

    def test_numpy_accelerator_matches_the_scalar_planner(self):
        self._compare(accel_mod.NumpyAccelerator())


class WholeRunTests(unittest.TestCase):
    def test_a_sector_visit_still_terminates_and_both_backends_agree(self):
        results = []
        for mode in ("python", "numpy"):
            agents = build_agents(150, 150, random.Random(5))
            tasks = build_sector_tasks(agents, 5, 1, accel=mode)
            outcomes = [simulate_sector_task(t) for t in tasks]
            results.append(sum(o.report.iterations for o in outcomes))
        self.assertLessEqual(results[0], cfg.MAX_TOTAL_TICKS)
        self.assertEqual(results[0], results[1])


if __name__ == "__main__":
    unittest.main()
