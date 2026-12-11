"""Database round trip for survivor weapon kinds, modifiers and zombie mutations."""

from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from config import simulation_config as cfg  # noqa: E402
from config.db_config import connect_params, load_db_config  # noqa: E402
from db import schema  # noqa: E402
from db.db_manager import DBManager  # noqa: E402
from src.spawner import generate_spawns, promote_champions  # noqa: E402
from src.zombie import Zombie  # noqa: E402

TEST_CONFIG = {**load_db_config(), "dbname": "zombie_sim_test"}


@unittest.skipUnless(
    os.environ.get("DB_TEST") == "1",
    "set DB_TEST=1 with a running PostgreSQL server to run this test",
)
class GearPersistenceTests(unittest.TestCase):
    def setUp(self):
        schema.reset_database(TEST_CONFIG)

    def _insert_forced(self, humans=6, zombies=6):
        with patch.object(cfg, "HUMAN_MODIFIER_CHANCE", 1.0), \
             patch.object(cfg, "ZOMBIE_MUTATION_CHANCE", 1.0), \
             patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
            specs = generate_spawns(humans, zombies, random.Random(7))
        with DBManager(TEST_CONFIG) as db:
            db.insert_agents(specs)
        return specs

    def test_labels_survive_insert_and_load(self):
        specs = self._insert_forced()
        with DBManager(TEST_CONFIG) as db:
            ids = [row[0] for row in db.fetch_alive_agents()]
            humans, zombies = db.load_agents(ids)
        kinds = sorted(s["weapon_kind"] for s in specs if s["agent_type"] == "human")
        mods = sorted(s["modifier"] for s in specs if s["agent_type"] == "human")
        muts = sorted(s["mutation"] for s in specs if s["agent_type"] == "zombie")
        self.assertEqual(sorted(h.weapon_kind for h in humans), kinds)
        self.assertEqual(sorted(h.modifier for h in humans), mods)
        self.assertEqual(sorted(z.mutation for z in zombies), muts)

    def test_unlabelled_agents_load_with_none(self):
        with patch.object(cfg, "SURVIVOR_GEAR_ENABLED", False), \
             patch.object(cfg, "MUTATIONS_ENABLED", False):
            specs = generate_spawns(3, 3, random.Random(7))
        with DBManager(TEST_CONFIG) as db:
            db.insert_agents(specs)
            ids = [row[0] for row in db.fetch_alive_agents()]
            humans, zombies = db.load_agents(ids)
        self.assertTrue(all(h.weapon_kind is None and h.modifier is None for h in humans))
        self.assertTrue(all(z.mutation is None for z in zombies))

    def test_a_turned_human_is_stored_with_its_new_mutation_and_no_human_gear(self):
        self._insert_forced(humans=2, zombies=0)
        with DBManager(TEST_CONFIG) as db:
            ids = [row[0] for row in db.fetch_alive_agents()]
            humans, _ = db.load_agents(ids)
            zombie = Zombie.from_human(humans[0])
            zombie.mutation = "Tank"
            db.save_agents([zombie], [zombie])
            loaded_humans, zombies = db.load_agents([zombie.agent_id])
        self.assertEqual(loaded_humans, [])
        self.assertEqual(zombies[0].mutation, "Tank")
        with psycopg.connect(**connect_params(TEST_CONFIG)) as conn:
            count = conn.execute(
                "SELECT count(*) FROM humans WHERE agent_id = %s", (zombie.agent_id,)
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_a_turned_human_without_a_mutation_is_stored_as_none(self):
        self._insert_forced(humans=1, zombies=0)
        with DBManager(TEST_CONFIG) as db:
            humans, _ = db.load_agents([row[0] for row in db.fetch_alive_agents()])
            zombie = Zombie.from_human(humans[0])
            db.save_agents([zombie], [zombie])
            _, zombies = db.load_agents([zombie.agent_id])
        self.assertIsNone(zombies[0].mutation)

    def test_champions_carry_their_labels_through_promotion(self):
        self._insert_forced()
        with DBManager(TEST_CONFIG) as db:
            db.mark_champions()
            champions = db.load_champions()
            self.assertTrue(all(
                c["weapon_kind"] and c["modifier"] for c in champions
                if c["agent_type"] == "human"))
            self.assertTrue(all(
                c["mutation"] for c in champions if c["agent_type"] == "zombie"))
            with patch.object(cfg, "SUPER_AGENT_CHANCE", 0.0):
                promoted = promote_champions(
                    champions, random.Random(3), (-100.0, -100.0, 100.0, 100.0))
            db.save_champion_upgrades(promoted)
            again = {c["agent_id"]: c for c in db.load_champions()}
        for row in promoted:
            stored = again[row["agent_id"]]
            for key in ("weapon_kind", "modifier", "mutation"):
                self.assertEqual(stored.get(key), row.get(key), key)

    def test_an_old_database_without_the_new_columns_is_reported(self):
        with psycopg.connect(**connect_params(TEST_CONFIG)) as conn:
            conn.execute("ALTER TABLE humans DROP COLUMN weapon_kind")
            conn.execute("ALTER TABLE zombies DROP COLUMN mutation")
        message = schema.missing_columns(TEST_CONFIG)
        self.assertIsNotNone(message)
        self.assertIn("humans.weapon_kind", message)
        self.assertIn("zombies.mutation", message)


if __name__ == "__main__":
    unittest.main()
