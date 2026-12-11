"""Zombie mutations: spawn-time stat modifiers and debuffs."""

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
from src import mutation  # noqa: E402
from src.human import Human  # noqa: E402
from src.spawner import build_agents, generate_spawns, promote_champions  # noqa: E402
from src.zombie import Zombie  # noqa: E402

BOUNDS = (-10.0, -10.0, 10.0, 10.0)


def zombie(health=100, speed=3, strength=3):
    return SimpleNamespace(health=health, speed=speed, strength=strength, mutation=None)


class RollTests(unittest.TestCase):
    def test_rate_matches_the_configured_chance(self):
        rng = random.Random(1)
        rolls = [mutation.roll_mutation(rng) for _ in range(20000)]
        rate = 1 - rolls.count(None) / len(rolls)
        self.assertAlmostEqual(rate, cfg.ZOMBIE_MUTATION_CHANCE, delta=0.02)

    def test_only_known_names_are_returned(self):
        rng = random.Random(2)
        names = {mutation.roll_mutation(rng) for _ in range(5000)} - {None}
        self.assertEqual(names, set(cfg.ZOMBIE_MUTATIONS))

    def test_a_roll_always_consumes_the_same_number_of_draws(self):
        # Seeded runs stay aligned whether or not a zombie mutates.
        for chance_a, chance_b in ((0.0, 1.0), (1.0, 0.0)):
            a, b = random.Random(5), random.Random(5)
            with patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", chance_a):
                mutation.roll_mutation(a)
            with patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", chance_b):
                mutation.roll_mutation(b)
            self.assertEqual(a.random(), b.random())


class ApplyTests(unittest.TestCase):
    def test_each_mutation_applies_its_deltas(self):
        for name, (d_health, d_speed, d_strength) in cfg.ZOMBIE_MUTATIONS.items():
            z = zombie()
            mutation.apply_mutation(z, name)
            self.assertEqual(
                (z.health, z.speed, z.strength),
                (100 + d_health, 3 + d_speed, 3 + d_strength),
                name,
            )
            self.assertEqual(z.mutation, name)

    def test_stats_never_drop_below_the_minimum(self):
        z = zombie(health=5, speed=1, strength=1)
        for name in cfg.ZOMBIE_MUTATIONS:
            mutation.apply_mutation(z, name)
        self.assertGreaterEqual(z.health, cfg.MUTATION_MIN_STAT)
        self.assertGreaterEqual(z.speed, cfg.MUTATION_MIN_STAT)
        self.assertGreaterEqual(z.strength, cfg.MUTATION_MIN_STAT)

    def test_none_leaves_the_zombie_unchanged(self):
        z = zombie()
        mutation.apply_mutation(z, None)
        self.assertEqual((z.health, z.speed, z.strength, z.mutation), (100, 3, 3, None))

    def test_an_unknown_name_is_rejected(self):
        with self.assertRaises(ValueError):
            mutation.apply_mutation(zombie(), "Ghost")


class ZombieTests(unittest.TestCase):
    def test_default_is_no_mutation(self):
        z = Zombie(agent_id=1, agent_type="zombie", is_alive=True,
                   x_pos=0, y_pos=0, health=50, speed=2)
        self.assertIsNone(z.mutation)

    def test_a_turned_human_has_no_mutation(self):
        human = Human(agent_id=2, agent_type="human", is_alive=True,
                      x_pos=1, y_pos=1, health=10, speed=3, weapon_tier=2)
        self.assertIsNone(Zombie.from_human(human).mutation)


class SpawnTests(unittest.TestCase):
    def test_forced_mutation_changes_the_zombie_stats_and_records_the_name(self):
        with patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", 1.0), \
             patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            specs = generate_spawns(0, 30, random.Random(7), map_bounds=BOUNDS)
        names = {s["mutation"] for s in specs}
        self.assertEqual(names, set(cfg.ZOMBIE_MUTATIONS))
        for s in specs:
            self.assertGreaterEqual(s["speed"], cfg.MUTATION_MIN_STAT)
            self.assertGreaterEqual(s["strength"], cfg.MUTATION_MIN_STAT)

    def test_humans_never_carry_a_mutation_key(self):
        with patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", 1.0):
            specs = generate_spawns(5, 5, random.Random(7), map_bounds=BOUNDS)
        self.assertTrue(all("mutation" not in s for s in specs if s["agent_type"] == "human"))

    def test_super_zombies_are_not_mutated(self):
        with patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", 1.0), \
             patch.object(cfg, "SUPER_AGENT_CHANCE", 1.0):
            specs = generate_spawns(0, 10, random.Random(7), map_bounds=BOUNDS)
        self.assertTrue(all(s["mutation"] is None for s in specs))
        self.assertTrue(all(s["speed"] == cfg.SUPER_SPEED for s in specs))

    def test_switched_off_reproduces_the_original_seeded_run(self):
        # Golden values taken from the snapshot before mutations existed.
        with patch.object(cfg, "MUTATIONS_ENABLED", False), \
             patch.object(cfg, "SURVIVOR_GEAR_ENABLED", False):
            specs = generate_spawns(3, 3, random.Random(7), map_bounds=BOUNDS)
        zombies = [s for s in specs if s["agent_type"] == "zombie"]
        self.assertEqual(
            (zombies[0]["x_pos"], zombies[0]["y_pos"], zombies[0]["health"],
             zombies[0]["speed"], zombies[0]["strength"]),
            (-8, 7, 158, 2, 2),
        )
        self.assertEqual(
            (zombies[2]["x_pos"], zombies[2]["y_pos"], zombies[2]["health"],
             zombies[2]["speed"], zombies[2]["strength"]),
            (-3, -9, 192, 3, 4),
        )
        self.assertTrue(all("mutation" not in s for s in zombies))


class BuildAgentsTests(unittest.TestCase):
    def test_in_memory_zombies_carry_the_mutation_name(self):
        with patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", 1.0), \
             patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            agents = build_agents(0, 20, random.Random(7))
        self.assertTrue(all(a.mutation in cfg.ZOMBIE_MUTATIONS for a in agents))


class ChampionTests(unittest.TestCase):
    def test_a_promoted_zombie_champion_keeps_its_mutation_name(self):
        row = {"agent_id": 9, "agent_type": "zombie", "health": 10, "speed": 3,
               "is_super": False, "weapon_tier": None, "strength": 3,
               "mutation": "Brute"}
        with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            promoted = promote_champions([row], random.Random(3), BOUNDS)
        self.assertEqual(promoted[0]["mutation"], "Brute")

    def test_promotion_does_not_apply_the_mutation_stats_twice(self):
        base = {"agent_id": 9, "agent_type": "zombie", "health": 10, "speed": 3,
                "is_super": False, "weapon_tier": None, "strength": 3}
        with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            plain = promote_champions([dict(base)], random.Random(3), BOUNDS)
            marked = promote_champions([dict(base, mutation="Brute")], random.Random(3), BOUNDS)
        self.assertEqual(plain[0]["speed"], marked[0]["speed"])
        self.assertEqual(plain[0]["strength"], marked[0]["strength"])


if __name__ == "__main__":
    unittest.main()
