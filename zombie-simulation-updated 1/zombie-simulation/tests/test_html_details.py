"""Agent details in the HTML player: snapshots, interning, tooltip and markers."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent import Agent  # noqa: E402
from src.human import Human  # noqa: E402
from src.zombie import Zombie  # noqa: E402
from vis.html_vis import HtmlVisualizer  # noqa: E402

try:  # the browser test needs Playwright and a Chromium build
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def human(aid, x=0.0, y=0.0, **kw):
    kw.setdefault("weapon_tier", 4)
    return Human(agent_id=aid, agent_type="human", is_alive=True, x_pos=x, y_pos=y,
                 health=90, speed=4, **kw)


def zombie(aid, x=0.0, y=0.0, **kw):
    return Zombie(agent_id=aid, agent_type="zombie", is_alive=True, x_pos=x, y_pos=y,
                  health=120, speed=2, strength=6, **kw)


class SnapshotTests(unittest.TestCase):
    def test_the_base_snapshot_is_unchanged(self):
        base = Agent(agent_id=1, agent_type="human", is_alive=True, x_pos=1.0,
                     y_pos=2.0, health=10, speed=3)
        self.assertEqual(len(base.snapshot()), 8)

    def test_a_human_snapshot_ends_with_its_gear(self):
        snap = human(7, weapon_kind="Rifle", modifier="Tough").snapshot()
        self.assertEqual(snap[:8], human(7).snapshot()[:8])
        self.assertEqual(snap[8], ("h", 4, 4, "Rifle", "Tough"))

    def test_a_human_without_gear_has_empty_labels(self):
        self.assertEqual(human(7).snapshot()[8], ("h", 4, 4, "", ""))

    def test_a_zombie_snapshot_ends_with_its_mutation(self):
        snap = zombie(8, mutation="Brute").snapshot()
        self.assertEqual(snap[8], ("z", 2, 6, "Brute"))
        self.assertEqual(zombie(8).snapshot()[8], ("z", 2, 6, ""))

    def test_a_detail_is_hashable(self):
        hash(human(1, weapon_kind="Pistol").snapshot()[8])
        hash(zombie(1).snapshot()[8])


class InterningTests(unittest.TestCase):
    def _viz(self, agents):
        viz = HtmlVisualizer(path="unused.html")
        viz.frame([a.snapshot() for a in agents], {"iteration": 1})
        return viz

    def test_identical_details_share_one_table_entry(self):
        viz = self._viz([human(1, weapon_kind="Rifle"), human(2, weapon_kind="Rifle"),
                         zombie(3, mutation="Tank")])
        rows = viz.frames[0]["agents"]
        self.assertEqual(rows[0][8], rows[1][8])
        self.assertNotEqual(rows[0][8], rows[2][8])
        self.assertEqual(len(viz.details), 2)

    def test_the_index_points_at_the_detail(self):
        viz = self._viz([zombie(3, mutation="Tank")])
        self.assertEqual(viz.details[viz.frames[0]["agents"][0][8]], ["z", 2, 6, "Tank"])

    def test_the_original_snapshot_is_not_modified(self):
        snaps = [human(1, weapon_kind="Rifle").snapshot()]
        HtmlVisualizer(path="unused.html").frame(snaps, {"iteration": 1})
        self.assertIsInstance(snaps[0][8], tuple)

    def test_snapshots_without_details_pass_through(self):
        viz = HtmlVisualizer(path="unused.html")
        viz.frame([(1, "human", 0.0, 0.0, 100, True)], {"iteration": 1})
        self.assertEqual(viz.frames[0]["agents"], [(1, "human", 0.0, 0.0, 100, True)])
        self.assertEqual(viz.details, [])


class PageTests(unittest.TestCase):
    def _page(self, agents):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.html"
            viz = HtmlVisualizer(path=path)
            viz.start(len(agents), 1)
            viz.frame([a.snapshot() for a in agents],
                      {"iteration": 1, "round": 1, "bounds": [-50.0, -50.0, 50.0, 50.0],
                       "humans_alive": 1, "zombies_alive": 1})
            viz.finish()
            return path.read_text(encoding="utf-8")

    def test_the_page_carries_the_detail_table_and_a_tooltip(self):
        html = self._page([human(1, weapon_kind="Rifle", modifier="Tough"),
                           zombie(2, mutation="Brute")])
        self.assertIn("const DETAILS = ", html)
        self.assertIn('"Rifle"', html)
        self.assertIn('id="tip"', html)
        self.assertNotIn("__DETAILS__", html)

    @unittest.skipIf(sync_playwright is None, "Playwright is not installed")
    def test_hovering_an_agent_shows_its_gear_and_mutation(self):
        agents = [human(1, -20.0, 0.0, weapon_kind="Shotgun", modifier="Swift"),
                  zombie(2, 20.0, 0.0, mutation="Brute")]
        html = self._page(agents)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.html"
            path.write_text(html, encoding="utf-8")
            with sync_playwright() as p:
                try:
                    browser = p.chromium.launch()
                except Exception as exc:  # no browser build available here
                    self.skipTest(f"Chromium unavailable: {exc}")
                page = browser.new_page(viewport={"width": 1200, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"file://{path}")
                page.wait_for_timeout(500)
                spots = page.evaluate(
                    """() => { const r = canvas.getBoundingClientRect();
                      const at = (x, y) => [r.left + sx(x) * r.width / canvas.width,
                                            r.top + sy(y) * r.height / canvas.height];
                      return {human: at(-20, 0), zombie: at(20, 0), empty: at(0, 40)}; }"""
                )
                page.mouse.move(*spots["human"])
                page.wait_for_timeout(150)
                human_tip = page.inner_text("#tip")
                page.mouse.move(*spots["zombie"])
                page.wait_for_timeout(150)
                zombie_tip = page.inner_text("#tip")
                page.mouse.move(*spots["empty"])
                page.wait_for_timeout(150)
                hidden = page.evaluate(
                    "() => getComputedStyle(document.getElementById('tip')).display"
                )
                browser.close()
        self.assertEqual(errors, [])
        for text in ("Human", "#1", "Shotgun", "Swift", "tier 4"):
            self.assertIn(text, human_tip)
        for text in ("Zombie", "#2", "Brute", "Strength 6"):
            self.assertIn(text, zombie_tip)
        self.assertEqual(hidden, "none")


if __name__ == "__main__":
    unittest.main()
