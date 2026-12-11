"""Per-tick cost of the optional features against the shared per-tick budget (now 12%).

Builds the same seeded 600-agent sector for each configuration, times one tick
(movement + combat) many times and keeps the fastest run of each, interleaving
the configurations so slow patches of the machine hit all of them equally.

    python tools/bench_budget.py
    python tools/bench_budget.py --rounds 20 --reps 150

Read the result with care:

* "all features off" runs exactly the same work as the original code, so its
  difference to "baseline" is the cost of the new plumbing alone.
* A feature that is switched on also changes the agents (different stats and
  ranges), so the tick does somewhat different work. Mutations add no per-tick
  code at all, so any difference shown for them is the size of that effect plus
  measurement noise. Differences smaller than a few percent are not meaningful
  on a busy or small machine; use a quiet machine and more rounds.
"""

from __future__ import annotations

import argparse
import copy
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import simulation_config as cfg  # noqa: E402
from runtime import accelerator as accel_mod  # noqa: E402
from src.sector_engine import (  # noqa: E402
    SectorEngine,
    _tick_groups,
)
from src.spawner import build_agents  # noqa: E402

FLAGS = (
    "MUTATIONS_ENABLED",
    "SURVIVOR_GEAR_ENABLED",
    "HUMAN_RETREAT_ENABLED",
    "GROUPING_ENABLED",
    "FOCUS_FIRE_ENABLED",
)
CONFIGS = {
    "all features off (= original)": (),
    "mutations only": ("MUTATIONS_ENABLED",),
    "survivor gear only": ("SURVIVOR_GEAR_ENABLED",),
    "retreat only": ("HUMAN_RETREAT_ENABLED",),
    "grouping only": ("GROUPING_ENABLED",),
    "focus fire only": ("FOCUS_FIRE_ENABLED",),
    "grouping + focus fire": ("GROUPING_ENABLED", "FOCUS_FIRE_ENABLED"),
    "all features on": FLAGS,
}


def _agents(enabled):
    for flag in FLAGS:
        setattr(cfg, flag, flag in enabled)
    agents = build_agents(300, 300, random.Random(99))
    for agent in agents:  # pack them into one 60x60 patch so most have a target
        agent.x_pos = (agent.agent_id * 37) % 60 - 30.0
        agent.y_pos = (agent.agent_id * 91) % 60 - 30.0
    return agents


def _tick(agents, sector, accel, iteration=1, state=None) -> float:
    pool = copy.deepcopy(agents)
    humans = {a.agent_id: a for a in pool if a.agent_type == "human"}
    zombies = {a.agent_id: a for a in pool if a.agent_type == "zombie"}
    started = time.perf_counter()
    # Same shape as SectorEngine.run: group on the refresh schedule, share it.
    state[0] = groups = _tick_groups(humans, iteration, state[0])
    SectorEngine._movement_phase(sector, humans, zombies, accel=accel, groups=groups)
    SectorEngine._combat_phase(
        sector,
        humans,
        zombies,
        random.Random(1),
        collect_events=False,
        accel=accel,
        groups=groups,
    )
    return time.perf_counter() - started


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--reps", type=int, default=100)
    args = parser.parse_args()

    accel_mod.configure("numpy")
    accel = accel_mod.get()
    sector = SimpleNamespace(bounds=(-100.0, -100.0, 100.0, 100.0))
    saved = {flag: getattr(cfg, flag) for flag in FLAGS}
    best = {name: float("inf") for name in CONFIGS}
    try:
        built = {name: _agents(enabled) for name, enabled in CONFIGS.items()}
        for _ in range(max(1, args.rounds)):
            for name in CONFIGS:
                for flag in FLAGS:
                    setattr(cfg, flag, flag in CONFIGS[name])
                state = [None]
                for rep in range(max(1, args.reps)):
                    best[name] = min(
                        best[name],
                        _tick(built[name], sector, accel, rep + 1, state),
                    )
    finally:
        for flag, value in saved.items():
            setattr(cfg, flag, value)

    base = best["all features off (= original)"]
    print(f"one tick, 600 agents, fastest of {args.rounds} x {args.reps} runs")
    print(f"{'configuration':<32}{'ms/tick':>9}{'vs all off':>12}")
    for name, value in best.items():
        print(f"{name:<32}{value * 1000:9.3f}{100 * (value / base - 1):+11.1f}%")
    print("Budget: all new features combined may add at most 12% per tick")
    print("(raised from 2% when grouping and focus fire were added).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
