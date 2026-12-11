"""World view in the HTML player: all sectors of a round drawn together."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.human import Human  # noqa: E402
from src.zombie import Zombie  # noqa: E402
from vis.html_vis import HtmlVisualizer  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

TOP = [-100.0, 0.0, 100.0, 100.0]
BOTTOM = [-100.0, -100.0, 100.0, 0.0]


def human(aid, x, y):
    return Human(agent_id=aid, agent_type="human", is_alive=True, x_pos=x, y_pos=y,
                 health=90, speed=4, weapon_tier=3)


def zombie(aid, x, y):
    return Zombie(agent_id=aid, agent_type="zombie", is_alive=True, x_pos=x, y_pos=y,
                  health=100, speed=2, strength=5)


def meta(sector, iteration, humans, zombies, rnd=1, sectors=2, events=()):
    return {"sector": sector, "sectors": sectors, "round": rnd, "iteration": iteration,
            "humans_alive": humans, "zombies_alive": zombies, "combat": bool(events),
            "ended": False, "note": "", "events": list(events),
            "bounds": TOP if sector == 1 else BOTTOM}


def build_two_sector_page(path):
    """Round 1, two sectors, two ticks each; ids 1-2 in sector 1, 11-12 in sector 2."""
    viz = HtmlVisualizer(path=path)
    viz.start(2, 6)
    s1 = [human(1, -50, 50), zombie(2, 50, 50)]
    s2 = [human(11, -50, -50), zombie(12, 50, -50), zombie(13, 0, -80)]
    for it in (1, 2):
        viz.frame([a.snapshot() for a in s1], meta(1, it, 1, 1))
    for it in (1, 2):
        viz.frame([a.snapshot() for a in s2], meta(2, it, 1, 2,
                  events=["H11 hit Z12 for 5 (tier 3, 1.0u)"] if it == 2 else ()))
    viz.finish()


class WorldViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls._tmp.name) / "world.html"
        build_two_sector_page(cls.path)
        cls.html = cls.path.read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_page_offers_a_view_toggle(self):
        self.assertIn('id="view-toggle"', self.html)
        self.assertIn("World view", self.html)

    @unittest.skipIf(sync_playwright is None, "Playwright is not installed")
    def test_browser_behaviour(self):
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:
                self.skipTest(f"Chromium unavailable: {exc}")
            page = browser.new_page(viewport={"width": 1200, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"file://{self.path}")
            page.wait_for_timeout(400)
            page.evaluate("() => setPlaying(false)")

            # Multi-sector runs open in the world view: one step per tick,
            # carrying every sector's agents and the summed counts.
            first = page.evaluate("""() => ({steps: frames.length, raw: FRAMES.length,
                agents: frames[0].agents.length, h: frames[0].meta.humans_alive,
                z: frames[0].meta.zombies_alive,
                score: document.getElementById('sc-h').textContent + '/' +
                       document.getElementById('sc-z').textContent,
                label: document.querySelector('#scoreboard small').textContent,
                trend: getComputedStyle(document.getElementById('trend-card')).display})""")
            self.assertEqual(first["raw"], 4)
            self.assertEqual(first["steps"], 2)
            self.assertEqual(first["agents"], 5)
            self.assertEqual((first["h"], first["z"]), (2, 3))
            self.assertEqual(first["score"], "2/3")
            self.assertNotIn("this sector", first["label"])
            self.assertNotEqual(first["trend"], "none")

            # Events from every sector show up on the tick they happened.
            page.evaluate("() => setFrame(1)")
            events = page.inner_text("#events")
            self.assertIn("H11 hit Z12", events)

            # Hovering an agent from the second sector works in the world view.
            spot = page.evaluate("""() => { const r = canvas.getBoundingClientRect();
                return [r.left + sx(-50) * r.width / canvas.width,
                        r.top + sy(-50) * r.height / canvas.height]; }""")
            page.mouse.move(*spot)
            page.wait_for_timeout(150)
            self.assertIn("#11", page.inner_text("#tip"))

            # Switching to the sector view keeps the tick and restores one
            # sector at a time with per-sector counts.
            page.evaluate("() => document.getElementById('view-toggle').click()")
            sector = page.evaluate("""() => ({steps: frames.length, tick: frames[index].meta.iteration,
                label: document.querySelector('#scoreboard small').textContent,
                trend: getComputedStyle(document.getElementById('trend-card')).display})""")
            self.assertEqual(sector["steps"], 4)
            self.assertEqual(sector["tick"], 2)
            self.assertIn("this sector", sector["label"])
            self.assertEqual(sector["trend"], "none")

            page.evaluate("() => document.getElementById('view-toggle').click()")
            back = page.evaluate("() => ({steps: frames.length, tick: frames[index].meta.iteration})")
            self.assertEqual(back, {"steps": 2, "tick": 2})
            browser.close()
        self.assertEqual(errors, [])


class SingleSectorTests(unittest.TestCase):
    @unittest.skipIf(sync_playwright is None, "Playwright is not installed")
    def test_a_single_sector_run_has_no_toggle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "one.html"
            viz = HtmlVisualizer(path=path)
            viz.start(1, 2)
            for it in (1, 2):
                viz.frame([human(1, 0, 0).snapshot(), zombie(2, 10, 10).snapshot()],
                          meta(1, it, 1, 1, sectors=1))
            viz.finish()
            with sync_playwright() as p:
                try:
                    browser = p.chromium.launch()
                except Exception as exc:
                    self.skipTest(f"Chromium unavailable: {exc}")
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"file://{path}")
                page.wait_for_timeout(300)
                shown = page.evaluate(
                    "() => getComputedStyle(document.getElementById('view-toggle')).display")
                same = page.evaluate("() => frames === FRAMES")
                browser.close()
        self.assertEqual(errors, [])
        self.assertEqual(shown, "none")
        self.assertTrue(same)


if __name__ == "__main__":
    unittest.main()
