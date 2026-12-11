"""HTML player frame capture: the cap must keep the closing frame."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import simulation_config as cfg  # noqa: E402
from vis.html_vis import HtmlVisualizer, _clear_old_runs  # noqa: E402


def snapshot(x: float) -> list[tuple]:
    return [(1, "human", x, 0.0, 100, True)]


class FrameCapTests(unittest.TestCase):
    def test_closing_frame_replaces_last_when_cap_is_reached(self):
        visualizer = HtmlVisualizer(path="unused.html")
        with patch.object(cfg, "MAX_FRAMES", 2):
            visualizer.frame(snapshot(0.0), {"iteration": 1, "ended": False})
            visualizer.frame(snapshot(1.0), {"iteration": 2, "ended": False})
            visualizer.frame(snapshot(2.0), {"iteration": 3, "ended": True})

        self.assertEqual(len(visualizer.frames), 2)
        self.assertEqual(visualizer.frames[-1]["meta"]["iteration"], 3)
        self.assertTrue(visualizer.frames[-1]["meta"]["ended"])

    def test_record_budget_keeps_a_sample_of_the_whole_run(self):
        visualizer = HtmlVisualizer(path="unused.html")
        with patch.object(cfg, "MAX_FRAME_RECORDS", 10):
            for i in range(20):
                visualizer.frame(snapshot(float(i)), {"iteration": i})

        self.assertLessEqual(visualizer._records, 10)
        self.assertGreater(len(visualizer.frames), 1)
        self.assertEqual(visualizer.frames[-1]["meta"]["iteration"], 19)


class LayoutCaptureTests(unittest.TestCase):
    def test_layouts_collect_unique_bounds_per_round(self):
        visualizer = HtmlVisualizer(path="unused.html")
        visualizer.frame(snapshot(0.0), {
            "iteration": 1, "round": 1, "bounds": [0.0, 0.0, 10.0, 10.0],
        })
        visualizer.frame(snapshot(0.0), {
            "iteration": 1, "round": 1, "bounds": [0.0, 0.0, 10.0, 10.0],
        })
        visualizer.frame(snapshot(0.0), {
            "iteration": 1, "round": 1, "bounds": [10.0, 10.0, 20.0, 20.0],
        })
        visualizer.frame(snapshot(0.0), {
            "iteration": 1, "round": 2, "bounds": [0.0, 0.0, 5.0, 5.0],
        })

        self.assertEqual(
            visualizer.layouts[1],
            [[0.0, 0.0, 10.0, 10.0], [10.0, 10.0, 20.0, 20.0]],
        )
        self.assertEqual(visualizer.layouts[2], [[0.0, 0.0, 5.0, 5.0]])

    def test_generated_player_has_controls_and_bottom_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "player.html"
            visualizer = HtmlVisualizer(path=path)
            visualizer.start(1, 1)
            visualizer.frame(snapshot(0.0), {
                "iteration": 1, "round": 1, "bounds": [0.0, 0.0, 10.0, 10.0],
            })
            visualizer.finish()

            html = path.read_text(encoding="utf-8")
            self.assertNotIn("fullscreen", html.lower())
            self.assertIn('id="panels"', html)
            self.assertIn("prefers-reduced-motion", html)
            self.assertIn("<main>", html)
            self.assertIn('class="sr-only"', html)
            self.assertIn('tag === "BUTTON"', html)
            self.assertIn('"1":[[0.0,0.0,10.0,10.0]]', html)
            self.assertNotIn("__LAYOUTS__", html)
            self.assertIn("Super (white ring)", html)
            self.assertIn("Champion (yellow ring)", html)
            self.assertIn("isChampion", html)
            self.assertIn('"#ffffff"', html)


class PruneOldRunsTests(unittest.TestCase):
    def test_keeps_new_run_and_unrelated_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            old = directory / "simulation_old.html"
            new = directory / "simulation_new.html"
            notes = directory / "notes.txt"
            for file in (old, new, notes):
                file.write_text("x", encoding="utf-8")

            _clear_old_runs(directory, keep=new, since=time.time() + 1)

            self.assertFalse(old.exists())
            self.assertTrue(new.exists())
            self.assertTrue(notes.exists())

    def test_keeps_a_player_written_by_another_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            other = directory / "simulation_other.html"
            new = directory / "simulation_new.html"
            other.write_text("other", encoding="utf-8")
            new.write_text("new", encoding="utf-8")

            # This run started before the other process wrote its player.
            _clear_old_runs(directory, keep=new, since=other.stat().st_mtime - 10)

            self.assertTrue(other.exists())
            self.assertTrue(new.exists())

    def test_finish_prunes_previous_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "simulation_old.html"
            old.write_text("old", encoding="utf-8")
            os.utime(old, (time.time() - 60, time.time() - 60))
            with patch.object(cfg, "HTML_OUTPUT_DIR", tmp):
                visualizer = HtmlVisualizer()
                visualizer.start(1, 1)
                visualizer.frame(snapshot(0.0), {"iteration": 1})
                visualizer.finish()

            self.assertFalse(old.exists())
            self.assertTrue(visualizer.path.exists())

    def test_aborted_finish_keeps_previous_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "simulation_old.html"
            old.write_text("old", encoding="utf-8")
            with patch.object(cfg, "HTML_OUTPUT_DIR", tmp):
                visualizer = HtmlVisualizer()
                visualizer.start(1, 1)
                visualizer.frame(snapshot(0.0), {"iteration": 1})
                visualizer.finish(prune=False)

            self.assertTrue(old.exists())
            self.assertTrue(visualizer.path.exists())


class EmptyRunTests(unittest.TestCase):
    def test_finish_without_frames_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(cfg, "HTML_OUTPUT_DIR", tmp):
                visualizer = HtmlVisualizer()
                visualizer.start(1, 1)
                visualizer.finish()

            self.assertFalse(visualizer.path.exists())


if __name__ == "__main__":
    unittest.main()


class PlayerReadabilityTests(unittest.TestCase):
    """The player's readability features are present in the generated page."""

    def _html(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "player.html"
            visualizer = HtmlVisualizer(path=path)
            visualizer.start(1, 1)
            visualizer.frame(snapshot(0.0), {
                "iteration": 1, "round": 1, "bounds": [0.0, 0.0, 10.0, 10.0],
            })
            visualizer.finish()
            return path.read_text(encoding="utf-8")

    def test_it_has_a_scoreboard_and_a_population_chart(self):
        html = self._html()
        self.assertIn('id="scoreboard"', html)
        self.assertIn('id="bar-h"', html)
        self.assertIn('id="trend"', html)

    def test_zombies_are_a_different_shape_not_only_a_different_colour(self):
        html = self._html()
        self.assertIn("Zombie (diamond)", html)
        self.assertIn("ctx.lineTo(px + d, py)", html)

    def test_attacks_are_drawn_from_the_event_lines(self):
        html = self._html()
        self.assertIn("ATTACK_RE", html)
        self.assertIn("drawAttacks(frame.meta, frame.agents)", html)

    def test_the_winner_is_announced_without_covering_the_map(self):
        html = self._html()
        self.assertIn('id="banner"', html)
        self.assertIn("Humans survive", html)
        self.assertNotIn("translate(-50%, -50%)", html)

    def test_a_jump_to_a_frame_draws_agents_at_full_strength(self):
        self.assertIn("instant ? 1 :", self._html())

    def test_no_template_placeholder_is_left_behind(self):
        for token in ("__FRAMES__", "__RUNINFO__", "__LAYOUTS__", "__TITLE__"):
            self.assertNotIn(token, self._html())
