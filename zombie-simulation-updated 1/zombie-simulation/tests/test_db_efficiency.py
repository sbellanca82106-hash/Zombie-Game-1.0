"""Efficiency of the simulation -> database path (results must stay identical)."""

from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from config.db_config import connect_params, load_db_config  # noqa: E402
from db import schema  # noqa: E402
from db.db_manager import DBManager  # noqa: E402
from src.spawner import generate_spawns  # noqa: E402

TEST_CONFIG = {**load_db_config(), "dbname": "zombie_sim_test"}
BOUNDS = (-500.0, -500.0, 500.0, 500.0)


class CountingCursor:
    """Counts the statements and COPYs a block sends to the server."""

    def __init__(self, cursor, counter):
        self._cursor, self._counter = cursor, counter

    def __enter__(self):
        self._cursor.__enter__()
        return self

    def __exit__(self, *exc):
        return self._cursor.__exit__(*exc)

    def execute(self, *args, **kwargs):
        self._counter["statements"] += 1
        return self._cursor.execute(*args, **kwargs)

    def copy(self, *args, **kwargs):
        self._counter["statements"] += 1
        return self._cursor.copy(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._cursor, name)


def count_statements(db):
    counter = {"statements": 0}
    real_cursor = db.conn.cursor
    db.conn.cursor = lambda *a, **k: CountingCursor(real_cursor(*a, **k), counter)
    return counter


def row_versions(ids):
    """xmin changes whenever a row is rewritten, so it counts real writes."""
    with psycopg.connect(**connect_params(TEST_CONFIG)) as conn:
        rows = conn.execute(
            "SELECT agent_id, xmin::text FROM agents WHERE agent_id = ANY(%s)", (ids,)
        ).fetchall()
    return dict(rows)


@unittest.skipUnless(
    os.environ.get("DB_TEST") == "1",
    "set DB_TEST=1 with a running PostgreSQL server to run this test",
)
class EfficiencyTests(unittest.TestCase):
    def setUp(self):
        schema.reset_database(TEST_CONFIG)

    def _load_all(self, db):
        ids = [row[0] for row in db.fetch_alive_agents()]
        humans, zombies = db.load_agents(ids)
        return ids, humans + zombies

    def test_saving_an_unchanged_state_rewrites_no_rows(self):
        with DBManager(TEST_CONFIG, BOUNDS) as db:
            db.insert_agents(generate_spawns(30, 30, random.Random(1), map_bounds=BOUNDS))
            ids, agents = self._load_all(db)
            before = row_versions(ids)
            db.save_agents(agents)
        self.assertEqual(row_versions(ids), before)

    def test_only_the_changed_agents_are_rewritten(self):
        with DBManager(TEST_CONFIG, BOUNDS) as db:
            db.insert_agents(generate_spawns(30, 30, random.Random(1), map_bounds=BOUNDS))
            ids, agents = self._load_all(db)
            before = row_versions(ids)
            changed = {agents[0].agent_id, agents[7].agent_id}
            for agent in agents:
                if agent.agent_id in changed:
                    agent.health = max(0, agent.health - 5)
            db.save_agents(agents)
        after = row_versions(ids)
        rewritten = {i for i in ids if after[i] != before[i]}
        self.assertEqual(rewritten, changed)

    def test_a_save_of_any_size_is_one_statement(self):
        with DBManager(TEST_CONFIG, BOUNDS) as db:
            db.insert_agents(generate_spawns(2500, 2500, random.Random(2), map_bounds=BOUNDS))
            _ids, agents = self._load_all(db)
            for agent in agents:
                agent.x_pos += 1
            counter = count_statements(db)
            written = db.save_agents(agents)
        self.assertEqual(written, 5000)
        self.assertEqual(counter["statements"], 1)

    def test_a_large_save_stores_every_value(self):
        with DBManager(TEST_CONFIG, BOUNDS) as db:
            db.insert_agents(generate_spawns(2000, 2000, random.Random(3), map_bounds=BOUNDS))
            ids, agents = self._load_all(db)
            for agent in agents:
                agent.x_pos += 2
                agent.y_pos -= 3
                agent.health = max(0, agent.health - 11)
                agent.is_alive = agent.agent_id % 5 != 0
            db.save_agents(agents)
            expected = {a.agent_id: (a.is_alive, round(a.x_pos), round(a.y_pos), a.health)
                        for a in agents}
            rows = db.conn.execute(
                "SELECT agent_id, is_alive, x_pos, y_pos, health FROM agents"
            ).fetchall()
        self.assertEqual(len(rows), 4000)
        for agent_id, alive, x, y, health in rows:
            want = expected[agent_id]
            self.assertEqual((alive, x, y, health),
                             (want[0], max(-500, min(500, want[1])),
                              max(-500, min(500, want[2])), want[3]))

    def test_a_spawn_insert_is_a_fixed_small_number_of_statements(self):
        specs = generate_spawns(3000, 3000, random.Random(4), map_bounds=BOUNDS)
        with DBManager(TEST_CONFIG, BOUNDS) as db:
            counter = count_statements(db)
            db.insert_agents(specs)
        # id allocation + agents + humans + zombies (+ the sequence lookup)
        self.assertLessEqual(counter["statements"], 5)

    def test_a_failed_spawn_insert_leaves_nothing_behind(self):
        specs = generate_spawns(20, 20, random.Random(5), map_bounds=BOUNDS)
        specs[-1]["weapon_tier"] = 0          # violates the humans CHECK
        specs[-1]["agent_type"] = "human"
        with DBManager(TEST_CONFIG, BOUNDS) as db:
            with self.assertRaises(psycopg.Error):
                db.insert_agents(specs)
            count = db.conn.execute("SELECT count(*) FROM agents").fetchone()[0]
        self.assertEqual(count, 0)

    def test_spawn_ids_are_unique_and_every_subtable_row_has_its_agent(self):
        specs = generate_spawns(1500, 1500, random.Random(6), map_bounds=BOUNDS)
        with DBManager(TEST_CONFIG, BOUNDS) as db:
            db.insert_agents(specs)
            agents = db.conn.execute("SELECT count(DISTINCT agent_id) FROM agents").fetchone()[0]
            humans = db.conn.execute("SELECT count(*) FROM humans").fetchone()[0]
            zombies = db.conn.execute("SELECT count(*) FROM zombies").fetchone()[0]
        self.assertEqual((agents, humans, zombies), (3000, 1500, 1500))

    def test_the_agents_table_leaves_room_for_in_place_updates(self):
        with psycopg.connect(**connect_params(TEST_CONFIG)) as conn:
            options = conn.execute(
                "SELECT reloptions FROM pg_class WHERE relname = 'agents'"
            ).fetchone()[0]
        self.assertTrue(any(o.startswith("fillfactor=") for o in (options or [])), options)

    def test_an_existing_table_gets_the_setting_on_bootstrap(self):
        with psycopg.connect(**connect_params(TEST_CONFIG)) as conn:
            conn.execute("ALTER TABLE agents RESET (fillfactor)")
            conn.commit()
        schema.create_tables(TEST_CONFIG)
        with psycopg.connect(**connect_params(TEST_CONFIG)) as conn:
            options = conn.execute(
                "SELECT reloptions FROM pg_class WHERE relname = 'agents'"
            ).fetchone()[0]
        self.assertTrue(any(o.startswith("fillfactor=") for o in (options or [])), options)


if __name__ == "__main__":
    unittest.main()
