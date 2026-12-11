"""Survivor weapon kinds (alongside the tier) and survivor modifiers."""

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
from src import survivor_gear  # noqa: E402
from src.human import Human  # noqa: E402
from src.spawner import build_agents, generate_spawns, promote_champions  # noqa: E402
from utils import combat  # noqa: E402

BOUNDS = (-10.0, -10.0, 10.0, 10.0)


def human(tier=3, kind=None, modifier=None, health=100, speed=3):
    return Human(agent_id=1, agent_type="human", is_alive=True, x_pos=0, y_pos=0,
                 health=health, speed=speed, weapon_tier=tier,
                 weapon_kind=kind, modifier=modifier)


class CombatKindTests(unittest.TestCase):
    def test_no_kind_leaves_the_original_formulas_unchanged(self):
        self.assertEqual(combat.human_max_range(4), 4 * cfg.HUMAN_RANGE_PER_TIER)
        self.assertEqual(
            combat.human_hit_chance(4, 5.0),
            max(cfg.HUMAN_HIT_FLOOR,
                min(cfg.HUMAN_HIT_BASE, cfg.HUMAN_HIT_BASE - cfg.HUMAN_HIT_FALLOFF * 5.0 / 4)),
        )
        low, high = cfg.HUMAN_DAMAGE_PER_TIER
        rng = random.Random(3)
        expected = random.Random(3).randint(4 * low, 4 * high)
        self.assertEqual(combat.human_damage(4, rng), expected)

    def test_each_kind_scales_range_accuracy_and_damage(self):
        for kind, (range_mult, accuracy, damage_mult) in cfg.HUMAN_WEAPON_KINDS.items():
            self.assertAlmostEqual(
                combat.human_max_range(4, kind),
                4 * cfg.HUMAN_RANGE_PER_TIER * range_mult, msg=kind)
            plain = combat.human_hit_chance(4, 2.0)
            with_kind = combat.human_hit_chance(4, 2.0, kind)
            self.assertAlmostEqual(
                with_kind,
                max(cfg.HUMAN_HIT_FLOOR,
                    min(cfg.HUMAN_HIT_BASE + max(0.0, accuracy),
                        cfg.HUMAN_HIT_BASE + accuracy - cfg.HUMAN_HIT_FALLOFF * 2.0 / 4)),
                msg=kind)
            low, high = cfg.HUMAN_DAMAGE_PER_TIER
            raw = random.Random(9).randint(4 * low, 4 * high)
            self.assertEqual(combat.human_damage(4, random.Random(9), kind),
                             round(raw * damage_mult), kind)

    def test_out_of_range_never_hits(self):
        kind = "Shotgun"
        too_far = combat.human_max_range(2, kind) + 0.1
        self.assertEqual(combat.human_hit_chance(2, too_far, kind), 0.0)

    def test_damage_uses_one_draw_whatever_the_kind(self):
        a, b = random.Random(4), random.Random(4)
        combat.human_damage(3, a)
        combat.human_damage(3, b, "Shotgun")
        self.assertEqual(a.random(), b.random())

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            combat.human_max_range(2, "Bazooka")


class HumanTests(unittest.TestCase):
    def test_defaults_are_no_kind_and_no_modifier(self):
        h = Human(agent_id=1, agent_type="human", is_alive=True,
                  x_pos=0, y_pos=0, health=10, speed=2)
        self.assertIsNone(h.weapon_kind)
        self.assertIsNone(h.modifier)

    def test_the_kind_drives_range_hold_distance_and_reach(self):
        h = human(tier=4, kind="Rifle")
        expected = 4 * cfg.HUMAN_RANGE_PER_TIER * cfg.HUMAN_WEAPON_KINDS["Rifle"][0]
        self.assertAlmostEqual(h.max_range, expected)
        self.assertLess(h.hold_distance, h.max_range)
        self.assertTrue(h.can_reach(expected))
        self.assertFalse(h.can_reach(expected + 0.01))

    def test_every_kind_still_out_ranges_a_zombie_at_tier_one(self):
        for kind in cfg.HUMAN_WEAPON_KINDS:
            self.assertGreater(human(tier=1, kind=kind).max_range, cfg.ZOMBIE_STOP_DISTANCE, kind)


class HumanMatchesCombatFormulasTests(unittest.TestCase):
    """The human caches its kind multipliers; results must equal the formulas."""

    def test_range_hit_chance_and_damage_match_the_combat_helpers(self):
        for kind in (None, *cfg.HUMAN_WEAPON_KINDS):
            for tier in (1, 3, 6):
                h = human(tier=tier, kind=kind)
                self.assertEqual(h.max_range, combat.human_max_range(tier, kind))
                for distance in (0.0, 1.0, 4.0, 9.0, 40.0):
                    self.assertEqual(h.hit_chance(distance),
                                     combat.human_hit_chance(tier, distance, kind))
                a, b = random.Random(6), random.Random(6)
                self.assertEqual(h.roll_damage(a), combat.human_damage(tier, b, kind))

    def test_an_unknown_kind_is_rejected_when_the_human_is_created(self):
        with self.assertRaises(ValueError):
            human(kind="Bazooka")


class RollTests(unittest.TestCase):
    def test_every_kind_can_be_rolled(self):
        rng = random.Random(1)
        names = {survivor_gear.roll_weapon_kind(rng) for _ in range(500)}
        self.assertEqual(names, set(cfg.HUMAN_WEAPON_KINDS))

    def test_modifier_rate_matches_the_configured_chance(self):
        rng = random.Random(2)
        rolls = [survivor_gear.roll_modifier(rng) for _ in range(20000)]
        rate = 1 - rolls.count(None) / len(rolls)
        self.assertAlmostEqual(rate, cfg.HUMAN_MODIFIER_CHANCE, delta=0.02)
        self.assertEqual(set(rolls) - {None}, set(cfg.HUMAN_MODIFIERS))

    def test_rolls_consume_a_fixed_number_of_draws(self):
        for chance_a, chance_b in ((0.0, 1.0), (1.0, 0.0)):
            a, b = random.Random(5), random.Random(5)
            with patch.object(cfg, "HUMAN_MODIFIER_CHANCE", chance_a):
                survivor_gear.roll_modifier(a)
            with patch.object(cfg, "HUMAN_MODIFIER_CHANCE", chance_b):
                survivor_gear.roll_modifier(b)
            self.assertEqual(a.random(), b.random())

    def test_modifier_deltas_and_floor(self):
        for name, (d_health, d_speed) in cfg.HUMAN_MODIFIERS.items():
            self.assertEqual(survivor_gear.modified_stats(100, 3, name),
                             (100 + d_health, 3 + d_speed), name)
        self.assertEqual(survivor_gear.modified_stats(1, 1, None), (1, 1))
        with self.assertRaises(ValueError):
            survivor_gear.modified_stats(10, 3, "Ghost")


class SpawnTests(unittest.TestCase):
    def test_forced_rolls_give_every_human_a_kind_and_modifier(self):
        with patch.object(cfg, "HUMAN_MODIFIER_CHANCE", 1.0), \
             patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            specs = generate_spawns(40, 0, random.Random(7), map_bounds=BOUNDS)
        self.assertEqual({s["weapon_kind"] for s in specs}, set(cfg.HUMAN_WEAPON_KINDS))
        self.assertEqual({s["modifier"] for s in specs}, set(cfg.HUMAN_MODIFIERS))

    def test_zombies_never_carry_survivor_keys(self):
        specs = generate_spawns(5, 5, random.Random(7), map_bounds=BOUNDS)
        for s in specs:
            if s["agent_type"] == "zombie":
                self.assertNotIn("weapon_kind", s)
                self.assertNotIn("modifier", s)

    def test_super_humans_get_a_kind_but_no_modifier(self):
        with patch.object(cfg, "HUMAN_MODIFIER_CHANCE", 1.0), \
             patch.object(cfg, "SUPER_AGENT_CHANCE", 1.0):
            specs = generate_spawns(10, 0, random.Random(7), map_bounds=BOUNDS)
        self.assertTrue(all(s["modifier"] is None for s in specs))
        self.assertTrue(all(s["weapon_kind"] in cfg.HUMAN_WEAPON_KINDS for s in specs))
        self.assertTrue(all(s["speed"] == cfg.SUPER_SPEED for s in specs))

    def test_switched_off_reproduces_the_original_seeded_run(self):
        with patch.object(cfg, "SURVIVOR_GEAR_ENABLED", False), \
             patch.object(cfg, "MUTATIONS_ENABLED", False):
            specs = generate_spawns(3, 3, random.Random(7), map_bounds=BOUNDS)
        first = specs[0]
        self.assertEqual(
            (first["x_pos"], first["y_pos"], first["health"], first["speed"], first["weapon_tier"]),
            (0, -6, 130, 6, 1))
        self.assertNotIn("weapon_kind", first)
        self.assertNotIn("modifier", first)

    def test_in_memory_humans_carry_their_labels(self):
        with patch.object(cfg, "HUMAN_MODIFIER_CHANCE", 1.0), \
             patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            agents = build_agents(20, 0, random.Random(7))
        self.assertTrue(all(a.weapon_kind in cfg.HUMAN_WEAPON_KINDS for a in agents))
        self.assertTrue(all(a.modifier in cfg.HUMAN_MODIFIERS for a in agents))


class ChampionTests(unittest.TestCase):
    ROW = {"agent_id": 4, "agent_type": "human", "health": 10, "speed": 3,
           "is_super": False, "weapon_tier": 3, "strength": None,
           "weapon_kind": "Shotgun", "modifier": "Tough"}

    def test_a_promoted_human_champion_keeps_kind_and_modifier(self):
        with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            promoted = promote_champions([dict(self.ROW)], random.Random(3), BOUNDS)
        self.assertEqual(promoted[0]["weapon_kind"], "Shotgun")
        self.assertEqual(promoted[0]["modifier"], "Tough")

    def test_promotion_does_not_apply_the_modifier_stats_twice(self):
        plain = {k: v for k, v in self.ROW.items() if k not in ("weapon_kind", "modifier")}
        with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            a = promote_champions([plain], random.Random(3), BOUNDS)
            b = promote_champions([dict(self.ROW)], random.Random(3), BOUNDS)
        for key in ("health", "speed", "weapon_tier"):
            self.assertEqual(a[0][key], b[0][key], key)


if __name__ == "__main__":
    unittest.main()
