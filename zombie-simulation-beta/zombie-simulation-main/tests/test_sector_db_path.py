"""The worker DB path: load -> simulate -> save, plus one reconnect.

Memory-mode tasks are covered elsewhere; this is the branch production uses
when the sector pool is active, and it needs no PostgreSQL server here.
"""

from __future__ import annotations

import copy
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import src.sector_task as sector_task  # noqa: E402
from config import simulation_config as cfg  # noqa: E402
from src.spawner import build_agents  # noqa: E402
from src.sector_task import (  # noqa: E402
    build_sector_tasks,
    close_all_connections,
    simulate_sector_task,
)


class FakeDB:
    """Stand-in for DBManager, with an optional first-load failure."""

    def __init__(self, agents, fail_load=False):
        self.agents = agents
        self.fail_load = fail_load
        self.saved = 0
        self.converted_ids: list[int] = []

    def connect(self):
        return self

    def load_agents(self, ids):
        if self.fail_load:
            self.fail_load = False
            raise sector_task.psycopg.OperationalError("server closed the connection")
        wanted = set(ids)

        def side(kind):
            return [
                a
                for a in self.agents
                if a.agent_id in wanted and a.agent_type == kind
            ]

        return side("human"), side("zombie")

    def save_agents(self, agents, converted=()) -> int:
        self.saved = len(agents)
        self.converted_ids.extend(zombie.agent_id for zombie in converted)
        return self.saved

    def close(self):
        pass


class WorkerDbPathTests(unittest.TestCase):
    def setUp(self):
        self._forget_connection()

    def tearDown(self):
        self._forget_connection()

    @staticmethod
    def _forget_connection() -> None:
        sector_task._STATE.db = None
        close_all_connections()

    def _task(self):
        agents = build_agents(12, 12, random.Random(99))
        task = copy.deepcopy(build_sector_tasks(agents, seed=5, target_k=2)[0])
        return task, [*task.humans, *task.zombies]

    @staticmethod
    def _db_mode(task) -> None:
        task.humans = None
        task.zombies = None
        task.db_config = {"host": "fake"}

    def test_worker_loads_simulates_and_saves(self):
        task, agents = self._task()
        memory = simulate_sector_task(copy.deepcopy(task))

        db = FakeDB(agents)
        self._db_mode(task)
        with patch.object(sector_task, "DBManager", lambda *a, **k: db):
            outcome = simulate_sector_task(task)

        self.assertEqual(outcome.report, memory.report)
        self.assertEqual(db.saved, len(agents))

    def test_worker_moves_turned_humans_in_the_same_save(self):
        task, agents = self._task()
        db = FakeDB(agents)
        self._db_mode(task)
        with patch.object(cfg, "HUMAN_TURN_CHANCE", 1.0), patch.object(
            sector_task, "DBManager", lambda *a, **k: db
        ):
            outcome = simulate_sector_task(task)

        self.assertTrue(outcome.converted, "the visit rolled no turns")
        self.assertEqual(
            db.converted_ids, [zombie.agent_id for zombie in outcome.converted]
        )

    def test_dead_worker_connection_is_reopened_once(self):
        task, agents = self._task()
        memory = simulate_sector_task(copy.deepcopy(task))

        created: list[FakeDB] = []

        def make_db(*_args, **_kwargs):
            fake = FakeDB(agents, fail_load=not created)
            created.append(fake)
            return fake

        self._db_mode(task)
        with patch.object(sector_task, "DBManager", make_db):
            outcome = simulate_sector_task(task)

        self.assertEqual(len(created), 2)
        self.assertEqual(outcome.report, memory.report)
        self.assertEqual(created[-1].saved, len(agents))


if __name__ == "__main__":
    unittest.main()
