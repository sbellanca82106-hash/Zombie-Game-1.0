"""Killed humans can rise as zombies with their stats carried over."""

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
from src.zombie import Zombie  # noqa: E402

BOUNDS = (-100.0, -100.0, 100.0, 100.0)


def sector() -> SimpleNamespace:
    return SimpleNamespace(bounds=BOUNDS)


def make_human(
    health: int = 5,
    tier: int = 2,
    speed: int = 4,
    is_super: bool = True,
    is_champion: bool = True,
) -> Human:
    return Human(
        agent_id=1,
        agent_type="human",
        is_alive=True,
        x_pos=0.0,
        y_pos=0.0,
        health=health,
        speed=speed,
        weapon_tier=tier,
        is_super=is_super,
        is_champion=is_champion,
    )


def make_zombie(x: float = 1.0, health: int = 1000) -> Zombie:
    return Zombie(
        agent_id=2,
        agent_type="zombie",
        is_alive=True,
        x_pos=x,
        y_pos=0.0,
        health=health,
        speed=3,
        strength=1,
    )


class FromHumanTests(unittest.TestCase):
    def test_stats_carry_and_health_is_the_range_minimum(self):
        human = make_human(tier=2, speed=4)
        zombie = Zombie.from_human(human)

        self.assertEqual(zombie.agent_id, human.agent_id)
        self.assertEqual(zombie.agent_type, "zombie")
        self.assertTrue(zombie.is_alive)
        self.assertEqual((zombie.x_pos, zombie.y_pos), (human.x_pos, human.y_pos))
        self.assertEqual(zombie.speed, human.speed)
        self.assertEqual(zombie.strength, human.weapon_tier)
        self.assertEqual(zombie.health, cfg.ZOMBIE_HEALTH_RANGE[0])
        self.assertTrue(zombie.is_super)
        self.assertTrue(zombie.is_champion)


class CombatTurnTests(unittest.TestCase):
    def _fight(self, human: Human, chance: float):
        zombie = make_zombie()
        humans = {human.agent_id: human}
        zombies = {zombie.agent_id: zombie}
        with patch.object(cfg, "HUMAN_TURN_CHANCE", chance):
            events, _attacks, turned = SectorEngine._combat_phase(
                sector(), humans, zombies, random.Random(0)
            )
        return humans, zombies, events, turned

    def test_lethal_hit_turns_the_human_in_place(self):
        human = make_human()
        humans, zombies, events, turned = self._fight(human, chance=1.0)

        self.assertNotIn(human.agent_id, humans)
        self.assertTrue(human.is_alive)  # never marked dead on the way over
        zombie = zombies[human.agent_id]
        self.assertIs(zombie, turned[0])
        self.assertIsInstance(zombie, Zombie)
        self.assertTrue(zombie.is_alive)
        self.assertEqual(zombie.health, cfg.ZOMBIE_HEALTH_RANGE[0])
        self.assertEqual(zombie.speed, human.speed)
        self.assertEqual(zombie.strength, human.weapon_tier)
        self.assertIn(
            f"H{human.agent_id} turned into Z{zombie.agent_id}", events
        )

    def test_failed_roll_kills_the_human_as_before(self):
        human = make_human()
        humans, zombies, _events, turned = self._fight(human, chance=0.0)

        self.assertEqual(turned, [])
        self.assertIn(human.agent_id, humans)
        self.assertFalse(human.is_alive)
        self.assertEqual(human.health, 0)
        self.assertNotIn(human.agent_id, zombies)

    def test_surviving_hit_does_not_roll(self):
        human = make_human(health=100)
        humans, zombies, _events, turned = self._fight(human, chance=1.0)

        self.assertEqual(turned, [])
        self.assertIn(human.agent_id, humans)
        self.assertNotIn(human.agent_id, zombies)


if __name__ == "__main__":
    unittest.main()
