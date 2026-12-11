"""Playback controls in the HTML player: fight jumps, skip-quiet, follow camera."""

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

COMBAT_TICKS = {2, 3, 5}          # six ticks: quiet, fight, fight, quiet, fight, quiet
BOUNDS = [-100.0, -100.0, 100.0, 100.0]


def human(aid, x, y):
    return Human(agent_id=aid, agent_type="human", is_alive=True, x_pos=x, y_pos=y,
                 health=90, speed=4, weapon_tier=3, weapon_kind="Rifle")


def zombie(aid, x, y):
    return Zombie(agent_id=aid, agent_type="zombie", is_alive=True, x_pos=x, y_pos=y,
                  health=100, speed=2, strength=5)


def build_page(path, follower_x=(0, 10, 20, 30, 40, 50), follower_present=6):
    viz = HtmlVisualizer(path=path)
    viz.start(1, 3)
    for tick in range(1, 7):
        agents = [zombie(2, -60, -60), zombie(3, 60, 60)]
        if tick <= follower_present:
            agents.append(human(1, follower_x[tick - 1], 0))
        events = ["H1 hit Z2 for 5 (tier 3, 1.0u)"] if tick in COMBAT_TICKS else []
        viz.frame([a.snapshot() for a in agents],
                  {"sector": 1, "sectors": 1, "round": 1, "iteration": tick,
                   "humans_alive": 1, "zombies_alive": 2, "combat": bool(events),
                   "ended": False, "note": "", "events": events, "bounds": BOUNDS})
    viz.finish()


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        if sync_playwright is None:
            self.skipTest("Playwright is not installed")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "p.html"

    def _open(self, p, **kw):
        build_page(self.path, **kw)
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            self.skipTest(f"Chromium unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1200, "height": 900})
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(f"file://{self.path}")
        page.wait_for_timeout(300)
        page.evaluate("() => { setPlaying(false); setFrame(0); }")
        return browser, page

    def _click_agent(self, page, x, y):
        spot = page.evaluate("""([x, y]) => { const r = canvas.getBoundingClientRect();
            return [r.left + sx(x) * r.width / canvas.width,
                    r.top + sy(y) * r.height / canvas.height]; }""", [x, y])
        page.mouse.click(*spot)
        page.wait_for_timeout(100)

    def test_fight_jumps_land_on_the_first_tick_of_each_fight(self):
        with sync_playwright() as p:
            browser, page = self._open(p)
            tick = "() => frames[index].meta.iteration"
            page.click("#next-fight")
            self.assertEqual(page.evaluate(tick), 2)
            page.click("#next-fight")                      # tick 3 is the same fight
            self.assertEqual(page.evaluate(tick), 5)
            self.assertTrue(page.evaluate("() => document.getElementById('next-fight').disabled"))
            page.click("#prev-fight")
            self.assertEqual(page.evaluate(tick), 2)
            self.assertTrue(page.evaluate("() => document.getElementById('prev-fight').disabled"))
            browser.close()
        self.assertEqual(self.errors, [])

    def test_skip_quiet_ticks_during_playback(self):
        with sync_playwright() as p:
            browser, page = self._open(p)
            self.assertEqual(page.evaluate("() => nextPlayIndex(0)"), 1)   # no skipping yet
            page.check("#skip-quiet")
            self.assertEqual(page.evaluate("() => nextPlayIndex(0)"), 1)   # tick 2 is a fight
            self.assertEqual(page.evaluate("() => nextPlayIndex(2)"), 4)   # tick 4 skipped
            self.assertEqual(page.evaluate("() => nextPlayIndex(4)"), 5)   # only quiet left: last frame
            browser.close()
        self.assertEqual(self.errors, [])

    def test_clicking_an_agent_follows_it_with_a_zoomed_camera(self):
        with sync_playwright() as p:
            browser, page = self._open(p)
            self.assertEqual(page.evaluate("() => followId"), None)
            self._click_agent(page, 0, 0)
            self.assertEqual(page.evaluate("() => followId"), 1)
            self.assertIn("#1", page.inner_text("#follow-info"))
            span = page.evaluate("() => view.x1 - view.x0")
            self.assertLess(span, 200)
            # The camera stays on the agent as it moves.
            page.evaluate("() => setFrame(3)")
            centre = page.evaluate("() => [sx(frames[index].agents.find(a => a[0] === 1)[2]), canvas.width / 2]")
            self.assertAlmostEqual(centre[0], centre[1], delta=2)
            # Escape and the button both stop following and restore the map.
            page.keyboard.press("Escape")
            self.assertEqual(page.evaluate("() => followId"), None)
            self.assertEqual(page.evaluate("() => view.x1 - view.x0"), 200)
            self._click_agent(page, 30, 0)
            self.assertEqual(page.evaluate("() => followId"), 1)
            page.click("#follow-stop")
            self.assertEqual(page.evaluate("() => followId"), None)
            browser.close()
        self.assertEqual(self.errors, [])

    def test_the_camera_stays_inside_the_map(self):
        with sync_playwright() as p:
            browser, page = self._open(p, follower_x=(95,) * 6)
            self._click_agent(page, 95, 0)
            bounds = page.evaluate("() => [view.x0, view.x1]")
            self.assertGreaterEqual(bounds[0], -100)
            self.assertLessEqual(bounds[1], 100)
            browser.close()
        self.assertEqual(self.errors, [])

    def test_a_followed_agent_that_leaves_the_frame_is_reported(self):
        with sync_playwright() as p:
            browser, page = self._open(p, follower_present=3)
            self._click_agent(page, 0, 0)
            page.evaluate("() => setFrame(5)")
            self.assertIn("not in this frame", page.inner_text("#follow-info"))
            self.assertEqual(page.evaluate("() => followId"), 1)
            browser.close()
        self.assertEqual(self.errors, [])

    def test_clicking_empty_space_does_not_follow(self):
        with sync_playwright() as p:
            browser, page = self._open(p)
            self._click_agent(page, -30, 70)
            self.assertEqual(page.evaluate("() => followId"), None)
            browser.close()
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
