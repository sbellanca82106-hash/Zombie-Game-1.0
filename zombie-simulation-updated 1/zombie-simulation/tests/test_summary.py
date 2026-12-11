"""Summary layout, saving it to a text file, and always having a seed."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main  # noqa: E402
from src.sector_engine import SectorReport  # noqa: E402
from src.simulation import SimulationReport  # noqa: E402


def sector(round_index, index, h0, h1, z0, z1, ticks=10, attacks=5):
    return SectorReport(
        round_index=round_index, index=index, bounds=(-200, -200, 200, 200),
        humans_start=h0, humans_end=h1, zombies_start=z0, zombies_end=z1,
        iterations=ticks, attacks=attacks, stop_reason="one side eliminated",
    )


def make_report(h1=11, z1=0, seed=5):
    return SimulationReport(
        sectors=[sector(1, 1, 60, 30, 60, 30), sector(2, 1, 30, h1, 30, z1)],
        duration=0.05, rounds=2, stop_reason="one side eliminated", workers=1,
        backend="serial", cpu_count=2, sector_count=1, seed=seed,
        humans_start=60, zombies_start=60, humans_end=h1, zombies_end=z1,
    )


class SummaryLayoutTests(unittest.TestCase):
    def test_headline_names_the_winner(self):
        self.assertIn("Humans win", make_report(11, 0).render())
        self.assertIn("Zombies win", make_report(0, 9).render())
        self.assertIn("No winner", make_report(5, 5).render())
        self.assertIn("wiped out", make_report(0, 0).render())

    def test_seed_is_near_the_top(self):
        lines = make_report(seed=1234).render().splitlines()
        top = "\n".join(lines[:8])
        self.assertIn("Seed", top)
        self.assertIn("1234", top)

    def test_missing_seed_is_stated_not_hidden(self):
        self.assertIn("not recorded", make_report(seed=None).render())

    def test_population_table_has_start_end_and_lost(self):
        text = make_report(11, 0).render()
        for word in ("Start", "End", "Lost"):
            self.assertIn(word, text)
        humans = next(l for l in text.splitlines() if l.strip().startswith("Humans") and "60" in l)
        self.assertEqual(humans.split()[1:], ["60", "11", "49"])

    def test_round_rows_share_column_positions(self):
        text = make_report().render().splitlines()
        header = next(l for l in text if l.strip().startswith("Round") and "Attacks" in l)
        rows = [l for l in text if l.strip()[:2] in ("1 ", "2 ")]
        self.assertEqual(len(rows), 2)
        col = header.index("Attacks")
        for row in rows:
            self.assertEqual(row[col - 1], " ")      # aligned, not ragged
        self.assertEqual(len({len(r) for r in rows}), 1)

    def test_old_one_line_format_is_gone(self):
        self.assertNotIn("Humans : ", make_report().render())


class SaveSummaryTests(unittest.TestCase):
    def test_save_writes_the_summary_with_the_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = make_report(seed=77).save(Path(tmp) / "out.txt")
            text = path.read_text(encoding="utf-8")
        self.assertIn("Seed", text)
        self.assertIn("77", text)
        self.assertIn("Humans win", text)

    def test_save_creates_missing_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = make_report().save(Path(tmp) / "a" / "b" / "out.txt")
            self.assertTrue(path.exists())

    def test_default_name_contains_the_seed(self):
        name = make_report(seed=77).default_filename()
        self.assertTrue(name.startswith("summary-seed-77-"))
        self.assertTrue(name.endswith(".txt"))

    def test_default_name_without_seed_still_works(self):
        self.assertTrue(make_report(seed=None).default_filename().endswith(".txt"))


class SeedChoiceTests(unittest.TestCase):
    def test_blank_seed_becomes_a_recorded_number(self):
        seed = main.resolve_seed(None)
        self.assertIsInstance(seed, int)
        self.assertGreaterEqual(seed, 0)

    def test_given_seed_is_kept(self):
        self.assertEqual(main.resolve_seed(42), 42)
        self.assertEqual(main.resolve_seed(0), 0)

    def test_save_summary_flag_parses(self):
        args = main.build_arg_parser().parse_args(["--run", "--save-summary"])
        self.assertEqual(args.save_summary, "")           # auto-named
        args = main.build_arg_parser().parse_args(["--run", "--save-summary", "x.txt"])
        self.assertEqual(args.save_summary, "x.txt")
        self.assertIsNone(main.build_arg_parser().parse_args(["--run"]).save_summary)


if __name__ == "__main__":
    unittest.main()
