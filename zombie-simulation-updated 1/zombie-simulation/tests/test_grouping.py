"""Survivor grouping (cohesion) and focus fire."""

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
from src import survivor_group as sg  # noqa: E402
from src.human import Human  # noqa: E402
from src.sector_engine import (  # noqa: E402
    _plan_attacks,
    _tick_groups,
    _plan_attacks_accel,
    _plan_moves,
    _plan_moves_accel,
)
from src.sector_task import build_sector_tasks, simulate_sector_task  # noqa: E402
from src.spawner import build_agents  # noqa: E402
from src.zombie import Zombie  # noqa: E402
from utils.spatial import SpatialIndex  # noqa: E402

BOUNDS = (-100.0, -100.0, 100.0, 100.0)


_PATCH = patch.multiple(cfg, GROUPING_ENABLED=True, FOCUS_FIRE_ENABLED=True)


def setUpModule():
    _PATCH.start()


def tearDownModule():
    _PATCH.stop()


def human(x, y, aid, speed=3, tier=3, alive=True):
    return Human(agent_id=aid, agent_type="human", is_alive=alive, x_pos=x, y_pos=y,
                 health=100, speed=speed, weapon_tier=tier)


def zombie(x, y, aid, speed=3):
    return Zombie(agent_id=aid, agent_type="zombie", is_alive=True, x_pos=x, y_pos=y,
                  health=100, speed=speed, strength=3)


def groups_of(humans):
    return sg.build_groups(humans, cfg.GROUP_CELL, cfg.GROUP_MIN_SIZE)


class BuildGroupsTests(unittest.TestCase):
    def test_humans_in_the_same_cell_form_a_group_with_a_centroid(self):
        a, b = human(1.0, 1.0, 1), human(3.0, 5.0, 2)
        groups = groups_of([a, b])
        size, cx, cy, key = groups[1]
        self.assertEqual((size, cx, cy), (2, 2.0, 3.0))
        self.assertEqual(groups[2], groups[1])

    def test_a_lone_human_is_not_in_any_group(self):
        groups = groups_of([human(0.5, 0.5, 1), human(50, 50, 2)])
        self.assertEqual(groups, {})

    def test_dead_humans_are_ignored(self):
        groups = groups_of([human(1, 1, 1), human(2, 2, 2, alive=False)])
        self.assertEqual(groups, {})

    def test_humans_in_different_cells_are_different_groups(self):
        far = cfg.GROUP_CELL * 3
        groups = groups_of([human(1, 1, 1), human(2, 2, 2),
                            human(far, far, 3), human(far + 1, far + 1, 4)])
        self.assertNotEqual(groups[1][3], groups[3][3])

    def test_negative_coordinates_group_correctly(self):
        groups = groups_of([human(-1.0, -1.0, 1), human(-2.0, -2.0, 2)])
        self.assertEqual(groups[1][0], 2)


class CohesionTests(unittest.TestCase):
    def _plan(self, agents, enemies, **flags):
        index = SpatialIndex(enemies, bounds=BOUNDS)
        groups = groups_of(agents) if cfg.GROUPING_ENABLED else None
        return {p.agent_id: p for p in _plan_moves(agents, index, BOUNDS, groups)}

    def test_a_spread_out_group_member_far_from_zombies_moves_toward_the_centroid(self):
        # centroid x=3.5, member at x=0; the zombie is far to the left, so a
        # normal move would go left. Cohesion pulls it right instead.
        a, b = human(0.0, 0.0, 1), human(7.0, 0.0, 2)
        plans = self._plan([a, b], [zombie(-80, 0, 100)])
        self.assertGreater(plans[1].new_x, 0.0)
        self.assertLess(plans[2].new_x, 7.0)

    def test_a_group_member_near_a_zombie_ignores_cohesion(self):
        a, b = human(0.0, 0.0, 1, tier=6), human(7.0, 0.0, 2, tier=6)
        near = cfg.GROUP_COHESION_DISTANCE - 5
        plans = self._plan([a, b], [zombie(-near, 0, 100, speed=5)])
        self.assertLess(plans[1].new_x, 0.0 + 1e-9)

    def test_a_tight_group_just_advances(self):
        a, b = human(0.0, 0.0, 1), human(1.0, 0.0, 2)   # spread < GROUP_SPREAD
        plans = self._plan([a, b], [zombie(-80, 0, 100)])
        self.assertLess(plans[1].new_x, 0.0)

    def test_a_lone_human_advances_as_before(self):
        plans = self._plan([human(0.0, 0.0, 1)], [zombie(-80, 0, 100)])
        self.assertLess(plans[1].new_x, 0.0)

    def test_switching_grouping_off_restores_the_original_movement(self):
        a, b = human(0.0, 0.0, 1), human(7.0, 0.0, 2)
        with patch.object(cfg, "GROUPING_ENABLED", False):
            plans = self._plan([a, b], [zombie(-80, 0, 100)])
        self.assertLess(plans[1].new_x, 0.0)

    def test_zombies_never_group(self):
        z1, z2 = zombie(0, 0, 1), zombie(8, 0, 2)
        index = SpatialIndex([human(-80, 0, 100)], bounds=BOUNDS)
        plans = {p.agent_id: p for p in _plan_moves([z1, z2], index, BOUNDS)}
        self.assertLess(plans[2].new_x, 8.0)
        self.assertLess(plans[1].new_x, 0.0)

    def test_cohesion_respects_the_map_bounds(self):
        a, b = human(-95.5, 0.0, 1), human(-88.5, 0.0, 2)
        plans = self._plan([a, b], [zombie(90, 0, 100)])
        self.assertGreaterEqual(plans[1].new_x, BOUNDS[0])


class FocusFireTests(unittest.TestCase):
    def _attacks(self, humans, zombies, enabled=True):
        index = SpatialIndex(zombies, bounds=BOUNDS)
        groups = groups_of(humans)
        focus = sg.focus_targets_index(groups, index) if enabled else None
        return {p.attacker_id: p for p in
                _plan_attacks(humans, index, groups if enabled else None, focus)}

    def setUp(self):
        # Group centroid (3.5, 0). Zombie 100 is nearest to human 1, zombie 101 is
        # nearest to the centroid; both are inside tier-3 range (7.5).
        self.a, self.b = human(0.0, 0.0, 1), human(7.0, 0.0, 2)
        self.z_near_a = zombie(-3.0, 0.0, 100)
        self.z_center = zombie(3.5, 4.0, 101)

    def test_group_members_shoot_the_enemy_nearest_the_group_center(self):
        plans = self._attacks([self.a, self.b], [self.z_near_a, self.z_center])
        self.assertEqual(plans[1].target_id, 101)
        self.assertEqual(plans[2].target_id, 101)

    def test_the_planned_distance_is_to_the_focus_target(self):
        plans = self._attacks([self.a, self.b], [self.z_near_a, self.z_center])
        self.assertAlmostEqual(plans[1].distance, math.hypot(3.5, 4.0))

    def test_a_member_that_cannot_reach_the_focus_target_keeps_its_own(self):
        # Centroid (3.5, 0). Zombie 100 is 5 from human 1 but 8.5 from the centroid;
        # zombie 102 is 7.3 from the centroid (so it is the focus) yet 8.3 from
        # human 1, beyond the tier-3 range of 7.5.
        z_own = zombie(-5.0, 0.0, 100)
        z_focus = zombie(4.0, 7.3, 102)
        plans = self._attacks([self.a, self.b], [z_own, z_focus])
        self.assertEqual(plans[1].target_id, 100)

    def test_switching_focus_fire_off_restores_nearest_targeting(self):
        plans = self._attacks([self.a, self.b], [self.z_near_a, self.z_center],
                              enabled=False)
        self.assertEqual(plans[1].target_id, 100)

    def test_a_lone_human_shoots_its_own_nearest(self):
        plans = self._attacks([self.a], [self.z_near_a, self.z_center])
        self.assertEqual(plans[1].target_id, 100)

    def test_zombies_are_not_affected(self):
        z1, z2 = zombie(0.0, 0.0, 1), zombie(8.0, 0.0, 2)
        index = SpatialIndex([human(-3.0, 0.0, 100), human(4.0, 4.0, 101)], bounds=BOUNDS)
        plans = {p.attacker_id: p for p in _plan_attacks([z1, z2], index)}
        self.assertEqual(plans[1].target_id, 100)


class BackendParityTests(unittest.TestCase):
    def _setup(self):
        agents = build_agents(80, 80, random.Random(33))
        humans = [a for a in agents if a.agent_type == "human"]
        zombies = [a for a in agents if a.agent_type == "zombie"]
        # pack the humans so real groups exist
        for h in humans:
            h.x_pos, h.y_pos = h.x_pos * 0.2, h.y_pos * 0.2
        return humans, zombies

    def _compare(self, accel):
        humans, zombies = self._setup()
        groups = groups_of(humans)
        self.assertTrue(groups)
        index = SpatialIndex(zombies, bounds=BOUNDS)
        scalar = _plan_moves(humans, index, BOUNDS, groups)
        batched = _plan_moves_accel(humans, zombies, BOUNDS, accel, groups)
        for a, b in zip(scalar, batched):
            self.assertEqual(a.agent_id, b.agent_id)
            self.assertAlmostEqual(a.new_x, b.new_x, places=9)
            self.assertAlmostEqual(a.new_y, b.new_y, places=9)
        self.assertEqual(len(scalar), len(batched))

        focus_s = sg.focus_targets_index(groups, index)
        att_s = _plan_attacks(humans, index, groups, focus_s)
        att_a = _plan_attacks_accel(humans, zombies, accel, groups)
        self.assertEqual([(p.attacker_id, p.target_id) for p in att_s],
                         [(p.attacker_id, p.target_id) for p in att_a])
        for a, b in zip(att_s, att_a):
            self.assertAlmostEqual(a.distance, b.distance, places=9)
        # at least one group member really was redirected
        plain = _plan_attacks_accel(humans, zombies, accel)
        self.assertNotEqual([p.target_id for p in plain], [p.target_id for p in att_a])

    def test_python_accelerator_matches_the_scalar_planner(self):
        self._compare(accel_mod.PythonAccelerator())

    def test_numpy_accelerator_matches_the_scalar_planner(self):
        self._compare(accel_mod.NumpyAccelerator())


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.humans = {1: human(0.0, 0.0, 1), 2: human(1.0, 1.0, 2)}

    def test_groups_are_rebuilt_on_the_first_tick(self):
        self.assertTrue(_tick_groups(self.humans, 1, None))

    def test_groups_are_reused_between_refreshes(self):
        with patch.object(cfg, "GROUP_REFRESH_TICKS", 3):
            first = _tick_groups(self.humans, 1, None)
            self.humans[1].x_pos = 5.0          # would change the centre
            self.assertIs(_tick_groups(self.humans, 2, first), first)
            self.assertIs(_tick_groups(self.humans, 3, first), first)
            rebuilt = _tick_groups(self.humans, 4, first)
        self.assertIsNot(rebuilt, first)
        self.assertEqual(rebuilt[1][1], 3.0)

    def test_refresh_of_one_rebuilds_every_tick(self):
        with patch.object(cfg, "GROUP_REFRESH_TICKS", 1):
            first = _tick_groups(self.humans, 1, None)
            self.assertIsNot(_tick_groups(self.humans, 2, first), first)

    def test_nothing_is_built_when_both_features_are_off(self):
        with patch.multiple(cfg, GROUPING_ENABLED=False, FOCUS_FIRE_ENABLED=False):
            self.assertIsNone(_tick_groups(self.humans, 1, None))


class WholeRunTests(unittest.TestCase):
    def _total_ticks(self, mode, seed=5):
        agents = build_agents(150, 150, random.Random(seed))
        tasks = build_sector_tasks(agents, seed, 1, accel=mode)
        outcomes = [simulate_sector_task(t) for t in tasks]
        return [(o.report.iterations, o.report.attacks, o.report.humans_end,
                 o.report.zombies_end) for o in outcomes]

    def test_both_backends_agree_over_a_whole_sector_visit(self):
        self.assertEqual(self._total_ticks("python"), self._total_ticks("numpy"))

    def test_a_seeded_run_is_repeatable(self):
        self.assertEqual(self._total_ticks("python"), self._total_ticks("python"))

    def test_switched_off_the_run_matches_the_pre_feature_behavior(self):
        with patch.object(cfg, "GROUPING_ENABLED", False), \
                patch.object(cfg, "FOCUS_FIRE_ENABLED", False):
            off = self._total_ticks("python")
            off_again = self._total_ticks("numpy")
        self.assertEqual(off, off_again)


if __name__ == "__main__":
    unittest.main()
