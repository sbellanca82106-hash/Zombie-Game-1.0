"""Turned humans lose their weapon and modifier and get a zombie mutation;
champion humans keep their weapon kind and gain exactly one tier."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import simulation_config as cfg  # noqa: E402
from src.human import Human  # noqa: E402
from src.sector_engine import SectorEngine  # noqa: E402
from src.spawner import promote_champions  # noqa: E402
from src.zombie import Zombie  # noqa: E402

BOUNDS = (-100.0, -100.0, 100.0, 100.0)


def sector():
    return SimpleNamespace(bounds=BOUNDS)


def gear_human(speed=4, modifier=None, kind="Rifle", is_super=False):
    return Human(agent_id=1, agent_type="human", is_alive=True, x_pos=0.0, y_pos=0.0,
                 health=5, speed=speed, weapon_tier=2, weapon_kind=kind,
                 modifier=modifier, is_super=is_super)


def biter():
    return Zombie(agent_id=2, agent_type="zombie", is_alive=True, x_pos=1.0, y_pos=0.0,
                  health=1000, speed=3, strength=1)


def bite(human, *, mutation_chance, seed=0):
    humans, zombies = {human.agent_id: human}, {2: biter()}
    with patch.object(cfg, "HUMAN_TURN_CHANCE", 1.0), \
         patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", mutation_chance):
        _events, _attacks, turned = SectorEngine._combat_phase(
            sector(), humans, zombies, random.Random(seed))
    return turned


class FromHumanTests(unittest.TestCase):
    def test_the_modifier_speed_bonus_is_lost_when_turning(self):
        zombie = Zombie.from_human(gear_human(speed=4, modifier="Swift"))
        self.assertEqual(zombie.speed, 4 - cfg.HUMAN_MODIFIERS["Swift"][1])

    def test_a_modifier_without_a_speed_bonus_changes_nothing(self):
        zombie = Zombie.from_human(gear_human(speed=4, modifier="Tough"))
        self.assertEqual(zombie.speed, 4)

    def test_no_modifier_keeps_the_speed(self):
        self.assertEqual(Zombie.from_human(gear_human(speed=4)).speed, 4)

    def test_speed_never_drops_below_one(self):
        self.assertEqual(Zombie.from_human(gear_human(speed=1, modifier="Swift")).speed, 1)

    def test_the_turned_zombie_has_no_human_gear(self):
        zombie = Zombie.from_human(gear_human(modifier="Swift"))
        self.assertFalse(hasattr(zombie, "weapon_kind"))
        self.assertFalse(hasattr(zombie, "modifier"))


class EngineTurnTests(unittest.TestCase):
    def test_a_turned_human_rolls_a_zombie_mutation(self):
        (zombie,) = bite(gear_human(), mutation_chance=1.0)
        self.assertIn(zombie.mutation, cfg.ZOMBIE_MUTATIONS)

    def test_the_mutation_changes_the_turned_zombies_stats(self):
        human = gear_human(speed=4)
        (zombie,) = bite(human, mutation_chance=1.0)
        d_health, d_speed, d_strength = cfg.ZOMBIE_MUTATIONS[zombie.mutation]
        self.assertEqual(zombie.health, max(1, cfg.ZOMBIE_HEALTH_RANGE[0] + d_health))
        self.assertEqual(zombie.speed, max(1, human.speed + d_speed))
        self.assertEqual(zombie.strength, max(1, human.weapon_tier + d_strength))

    def test_a_failed_mutation_roll_leaves_it_unmutated(self):
        (zombie,) = bite(gear_human(), mutation_chance=0.0)
        self.assertIsNone(zombie.mutation)

    def test_a_turned_super_human_is_not_mutated(self):
        (zombie,) = bite(gear_human(is_super=True), mutation_chance=1.0)
        self.assertIsNone(zombie.mutation)

    def test_switched_off_a_turned_human_has_no_mutation(self):
        with patch.object(cfg, "MUTATIONS_ENABLED", False):
            (zombie,) = bite(gear_human(), mutation_chance=1.0)
        self.assertIsNone(zombie.mutation)

    def test_the_result_is_reproducible_for_a_seed(self):
        a = bite(gear_human(), mutation_chance=0.5, seed=11)[0].mutation
        b = bite(gear_human(), mutation_chance=0.5, seed=11)[0].mutation
        self.assertEqual(a, b)


class ChampionHumanTests(unittest.TestCase):
    ROW = {"agent_id": 4, "agent_type": "human", "health": 10, "speed": 3,
           "is_super": False, "weapon_tier": 3, "strength": None,
           "weapon_kind": "Shotgun", "modifier": "Tough"}

    def _promote(self, seed):
        with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            return promote_champions([dict(self.ROW)], random.Random(seed), BOUNDS)[0]

    def test_the_weapon_gains_exactly_one_tier_for_every_seed(self):
        for seed in range(30):
            self.assertEqual(self._promote(seed)["weapon_tier"], 4, seed)

    def test_the_weapon_kind_is_kept(self):
        self.assertEqual(self._promote(1)["weapon_kind"], "Shotgun")

    def test_speed_still_gets_the_random_upgrade(self):
        speeds = {self._promote(s)["speed"] for s in range(60)}
        low, high = cfg.CHAMPION_STAT_UPGRADE_RANGE
        self.assertEqual(speeds, {3 + n for n in range(low, high + 1)})

    def test_zombie_champions_keep_the_random_strength_upgrade(self):
        row = {"agent_id": 9, "agent_type": "zombie", "health": 10, "speed": 3,
               "is_super": False, "weapon_tier": None, "strength": 3}
        with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            gains = {promote_champions([dict(row)], random.Random(s), BOUNDS)[0]["strength"] - 3
                     for s in range(60)}
        low, high = cfg.CHAMPION_STAT_UPGRADE_RANGE
        self.assertEqual(gains, set(range(low, high + 1)))

    def test_the_random_stream_is_not_shifted(self):
        a, b = random.Random(8), random.Random(8)
        with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            promote_champions([dict(self.ROW)], a, BOUNDS)
            row2 = dict(self.ROW, weapon_tier=3)
            promote_champions([row2], b, BOUNDS)
        self.assertEqual(a.random(), b.random())


if __name__ == "__main__":
    unittest.main()
