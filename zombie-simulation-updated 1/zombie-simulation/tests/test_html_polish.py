"""Visual polish in the HTML player: per-view key, gear key wrapping, tips, narrow layout."""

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


def _meta(sector, tick, sectors):
    return {"sector": sector, "sectors": sectors, "round": 1, "iteration": tick,
            "humans_alive": 2, "zombies_alive": 2, "combat": False, "ended": False,
            "note": "", "events": [],
            "bounds": (TOP if sector == 1 else BOTTOM) if sectors > 1 else [-100.0, -100.0, 100.0, 100.0]}


def build(path, sectors):
    viz = HtmlVisualizer(path=path)
    viz.start(sectors, 4)
    for sector in range(1, sectors + 1):
        y = 50 if sector == 1 else -50
        agents = [
            Human(agent_id=sector * 10 + 1, agent_type="human", is_alive=True, x_pos=-40.0,
                  y_pos=float(y), health=90, speed=4, weapon_tier=3,
                  weapon_kind="Shotgun", modifier="Sluggish"),
            Zombie(agent_id=sector * 10 + 2, agent_type="zombie", is_alive=True, x_pos=40.0,
                   y_pos=float(y), health=100, speed=2, strength=5, mutation="Crippled"),
        ]
        for tick in (1, 2):
            viz.frame([a.snapshot() for a in agents], _meta(sector, tick, sectors))
    viz.finish()


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class PolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.multi = Path(cls._tmp.name) / "multi.html"
        cls.single = Path(cls._tmp.name) / "single.html"
        build(cls.multi, 2)
        build(cls.single, 1)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _page(self, p, path, width=1200, height=900):
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            self.skipTest(f"Chromium unavailable: {exc}")
        page = browser.new_page(viewport={"width": width, "height": height})
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(f"file://{path}")
        page.wait_for_timeout(300)
        page.evaluate("() => setPlaying(false)")
        return browser, page

    @staticmethod
    def _shown(page, element_id):
        return page.evaluate(
            "(id) => getComputedStyle(document.getElementById(id)).display !== 'none'",
            element_id)

    def test_sector_key_entries_only_appear_in_the_sector_view(self):
        with sync_playwright() as p:
            browser, page = self._page(p, self.multi)
            for entry in ("key-active", "key-ghost"):
                self.assertFalse(self._shown(page, entry), f"{entry} shown in world view")
            page.click("#view-toggle")
            for entry in ("key-active", "key-ghost"):
                self.assertTrue(self._shown(page, entry), f"{entry} hidden in sector view")
            page.click("#view-toggle")
            self.assertFalse(self._shown(page, "key-active"))
            browser.close()
        self.assertEqual(self.errors, [])

    def test_single_sector_runs_never_show_the_sector_key_entries(self):
        with sync_playwright() as p:
            browser, page = self._page(p, self.single)
            for entry in ("key-active", "key-ghost"):
                self.assertFalse(self._shown(page, entry))
            browser.close()
        self.assertEqual(self.errors, [])

    def test_each_gear_label_wraps_as_one_unit(self):
        with sync_playwright() as p:
            browser, page = self._page(p, self.multi, width=520)
            info = page.evaluate("""() => {
                const items = [...document.querySelectorAll('#gear-key .item')];
                return {count: items.length,
                        nowrap: items.every(i => getComputedStyle(i).whiteSpace === 'nowrap'),
                        text: items.map(i => i.textContent.trim())};
            }""")
            browser.close()
        self.assertEqual(sorted(info["text"]), ["Crippled", "Shotgun", "Sluggish"])
        self.assertTrue(info["nowrap"])

    def test_the_tips_start_collapsed(self):
        with sync_playwright() as p:
            browser, page = self._page(p, self.multi)
            state = page.evaluate("""() => {
                const d = document.getElementById('tips');
                return {tag: d.tagName, open: d.open,
                        summary: d.querySelector('summary').textContent.trim()};
            }""")
            browser.close()
        self.assertEqual(state, {"tag": "DETAILS", "open": False, "summary": "Tips"})

    def test_the_population_chart_fills_its_card(self):
        with sync_playwright() as p:
            browser, page = self._page(p, self.multi, width=1200, height=900)
            gap = page.evaluate("""() => {
                const card = document.getElementById('trend-card').getBoundingClientRect();
                const chart = document.getElementById('trend').getBoundingClientRect();
                return {gap: card.bottom - chart.bottom, height: chart.height};
            }""")
            browser.close()
        self.assertLessEqual(gap["gap"], 20)          # just the card's padding
        self.assertGreaterEqual(gap["height"], 100)
        self.assertEqual(self.errors, [])

    def test_a_narrow_window_keeps_the_round_pill_off_the_map(self):
        with sync_playwright() as p:
            browser, page = self._page(p, self.multi, width=560, height=900)
            box = page.evaluate("""() => ({
                hud: document.getElementById('hud').getBoundingClientRect().bottom,
                map: document.getElementById('map').getBoundingClientRect().top,
                overflow: document.documentElement.scrollWidth - window.innerWidth})""")
            browser.close()
        self.assertLessEqual(box["hud"], box["map"] + 1)
        self.assertLessEqual(box["overflow"], 0)
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
