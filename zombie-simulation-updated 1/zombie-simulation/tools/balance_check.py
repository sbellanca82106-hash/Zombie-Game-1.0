"""Who wins at the default settings? Runs many seeded headless games.

    python tools/balance_check.py                 # 200 seeds, 40 v 40
    python tools/balance_check.py --runs 1000 --start 1001
    python tools/balance_check.py --humans 60 --zombies 40 HUMAN_RETREAT_DISTANCE=3

Trailing NAME=VALUE arguments override simulation_config values for the check
(JSON values, e.g. GROUPING_ENABLED=false). It uses its own database,
``<dbname>_balance``, so it never touches your real agents or champions.
With a fair default, the human win rate sits near 50%; with N runs the
uncertainty is about 50% / sqrt(N) * 1 (e.g. +-3.5 points at 200 runs).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import simulation_config as cfg  # noqa: E402
from config.db_config import load_db_config  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--runs", type=int, default=200)
    parser.add_argument("--start", type=int, default=1, help="first seed")
    parser.add_argument("--humans", type=int, default=40)
    parser.add_argument("--zombies", type=int, default=40)
    parser.add_argument("overrides", nargs="*", help="NAME=VALUE config overrides")
    args = parser.parse_args()

    for item in args.overrides:
        name, _, raw = item.partition("=")
        if not hasattr(cfg, name):
            parser.error(f"unknown config value: {name}")
        value = json.loads(raw)
        setattr(cfg, name, tuple(value) if isinstance(value, list) else value)

    import main as game

    config = load_db_config()
    config = {**config, "dbname": f"{config['dbname']}_balance"}
    humans_won = zombies_won = neither = 0
    survivors_h = survivors_z = 0
    for seed in range(args.start, args.start + args.runs):
        run = argparse.Namespace(
            run=True, humans=args.humans, zombies=args.zombies, seed=seed,
            mode="headless", headless=True, carry_champions=False, workers=None,
            backend="serial", sectors=None, event_shards=None, accel=None,
        )
        box = {}
        with contextlib.redirect_stdout(io.StringIO()):
            game.handle_simulation(
                config, run, report_cb=lambda r: box.setdefault("r", r)
            )
        report = box["r"]
        survivors_h += report.humans_end
        survivors_z += report.zombies_end
        if report.zombies_end == 0 and report.humans_end > 0:
            humans_won += 1
        elif report.humans_end == 0 and report.zombies_end > 0:
            zombies_won += 1
        else:
            neither += 1

    n = args.runs
    rate = humans_won / n
    error = math.sqrt(rate * (1 - rate) / n)
    print(f"{n} runs, {args.humans} humans v {args.zombies} zombies, seeds "
          f"{args.start}..{args.start + n - 1}")
    print(f"humans won   {humans_won:5d}  ({100 * rate:.1f}% +- {100 * error:.1f})")
    print(f"zombies won  {zombies_won:5d}  ({100 * zombies_won / n:.1f}%)")
    print(f"no winner    {neither:5d}")
    print(f"average survivors: {survivors_h / n:.1f} humans, {survivors_z / n:.1f} zombies")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
