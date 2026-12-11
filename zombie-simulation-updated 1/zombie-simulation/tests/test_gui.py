"""Headless tests for the GUI form -> Namespace conversion (no window)."""

from __future__ import annotations

import sys
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

import psycopg

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gui  # noqa: E402


def values(**overrides) -> dict:
    base = {
        "humans": "40",
        "zombies": "40",
        "seed": "",
        "mode": "html",
        "carry": False,
        "workers": "",
        "backend": "",
        "sectors": "",
        "event_shards": "",
        "accel": "",
    }
    base.update(overrides)
    return base


class BuildRunArgsTests(unittest.TestCase):
    def test_defaults_match_the_terminal(self):
        args = gui.build_run_args(values())
        self.assertTrue(args.run)
        self.assertEqual((args.humans, args.zombies), (40, 40))
        self.assertEqual(args.mode, "html")
        self.assertFalse(args.headless)
        self.assertIsNone(args.seed)
        self.assertIsNone(args.workers)
        self.assertIsNone(args.backend)
        self.assertIsNone(args.sectors)
        self.assertIsNone(args.event_shards)
        self.assertIsNone(args.accel)
        self.assertFalse(args.carry_champions)

    def test_headless_sets_both_mode_fields(self):
        args = gui.build_run_args(values(mode="headless"))
        self.assertEqual(args.mode, "headless")
        self.assertTrue(args.headless)

    def test_advanced_values_are_parsed(self):
        args = gui.build_run_args(
            values(
                seed="-7",
                carry=True,
                workers="4",
                backend="thread",
                sectors="2",
                event_shards="3",
                accel="numpy",
            )
        )
        self.assertEqual(args.seed, -7)
        self.assertTrue(args.carry_champions)
        self.assertEqual(args.workers, 4)
        self.assertEqual(args.backend, "thread")
        self.assertEqual(args.sectors, 2)
        self.assertEqual(args.event_shards, 3)
        self.assertEqual(args.accel, "numpy")

    def test_blank_humans_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Humans is required"):
            gui.build_run_args(values(humans=" "))

    def test_non_integer_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "whole number"):
            gui.build_run_args(values(zombies="many"))

    def test_negative_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least 0"):
            gui.build_run_args(values(humans="-1"))

    def test_per_side_limit_is_enforced(self):
        with self.assertRaisesRegex(ValueError, "at most"):
            gui.build_run_args(values(humans=str(gui.cfg.MAX_AGENTS + 1)))

    def test_combined_limit_is_enforced(self):
        half = gui.cfg.MAX_AGENTS // 2 + 1
        with self.assertRaisesRegex(ValueError, "Too many agents"):
            gui.build_run_args(values(humans=str(half), zombies=str(half)))

    def test_zero_agents_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "At least one agent"):
            gui.build_run_args(values(humans="0", zombies="0"))

    def test_unknown_backend_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Backend must be one of"):
            gui.build_run_args(values(backend="gpu"))

    def test_unknown_accel_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Accel must be one of"):
            gui.build_run_args(values(accel="cuda"))

    def test_negative_workers_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Workers must be at least 0"):
            gui.build_run_args(values(workers="-2"))


class BuildDbSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.current = {
            "host": "localhost",
            "port": 5432,
            "dbname": "zombie_sim",
            "user": "postgres",
            "password": "secret",
        }

    def test_blank_fields_keep_the_current_values(self):
        updated = gui.build_db_settings(
            {"host": "", "port": " ", "dbname": "", "user": "", "password": ""},
            self.current,
        )
        self.assertEqual(updated, self.current)
        self.assertIsNot(updated, self.current)

    def test_values_are_replaced(self):
        updated = gui.build_db_settings(
            {
                "host": "db.example",
                "port": "6543",
                "dbname": "sim2",
                "user": "alice",
                "password": "new",
            },
            self.current,
        )
        self.assertEqual(updated["host"], "db.example")
        self.assertEqual(updated["port"], 6543)
        self.assertEqual(updated["dbname"], "sim2")
        self.assertEqual(updated["user"], "alice")
        self.assertEqual(updated["password"], "new")
        self.assertEqual(self.current["host"], "localhost")

    def test_dash_clears_the_password(self):
        updated = gui.build_db_settings({"password": "-"}, self.current)
        self.assertEqual(updated["password"], "")

    def test_non_integer_port_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "whole number"):
            gui.build_db_settings({"port": "abc"}, self.current)

    def test_out_of_range_port_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "between 1 and 65535"):
            gui.build_db_settings({"port": "70000"}, self.current)


class ChampionMessageTests(unittest.TestCase):
    def test_singular_counts(self):
        self.assertEqual(
            gui.champion_message(1, 1),
            "Previous run: 1 human, 1 zombie survived.",
        )

    def test_plural_with_zero(self):
        self.assertEqual(
            gui.champion_message(16, 0),
            "Previous run: 16 humans, 0 zombies survived.",
        )

    def test_no_champions(self):
        self.assertEqual(
            gui.champion_message(0, 0), "No champions from the previous run."
        )


# One Tk root serves every window test. Creating a second root in the same
# process stalls inside ``update()`` with the Tk that ships with macOS Python,
# so each test gets a clean slate on the shared root instead of a new one.
_SHARED_ROOT: tk.Tk | None = None


def _shared_root() -> tk.Tk:
    """The module's root, created on first use (raises TclError with no display)."""
    global _SHARED_ROOT
    if _SHARED_ROOT is not None:
        try:
            _SHARED_ROOT.winfo_exists()
        except tk.TclError:
            _SHARED_ROOT = None
    if _SHARED_ROOT is None:
        root = tk.Tk()
        root.withdraw()
        _SHARED_ROOT = root
    return _SHARED_ROOT


def _reset_root(root: tk.Tk) -> None:
    """Undo what a test's window did to the shared root."""
    root.__dict__.pop("destroy", None)         # a test may have replaced it
    for timer in root.tk.splitlist(root.tk.call("after", "info")):
        root.tk.call("after", "cancel", timer)
    for child in list(root.winfo_children()):
        child.destroy()
    root.protocol("WM_DELETE_WINDOW", "")
    root.unbind("<Return>")
    root.unbind_all("<MouseWheel>")
    root.title("tk")
    root.configure(cursor="")
    root.minsize(1, 1)
    root.geometry("")
    root.update_idletasks()


def tearDownModule() -> None:
    global _SHARED_ROOT
    if _SHARED_ROOT is not None:
        try:
            _SHARED_ROOT.destroy()
        except tk.TclError:
            pass
        _SHARED_ROOT = None


class ThemeTests(unittest.TestCase):
    def setUp(self) -> None:
        if gui.TKinterModernThemes is None:
            self.skipTest("TKinterModernThemes not installed")
        try:
            self.root = _shared_root()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")

    def tearDown(self) -> None:
        _reset_root(self.root)

    def test_park_dark_theme_applies(self):
        self.assertTrue(gui.apply_theme(self.root))
        self.assertEqual(self.root.tk.eval("ttk::style theme use"), "park-dark")
        self.assertEqual(
            str(ttk.Style(self.root).lookup(".", "background")), "#313131"
        )


class FakeReport:
    saved_to = None

    def render(self) -> str:
        return "summary"

    def default_filename(self) -> str:
        return "summary-seed-1-test.txt"

    def save(self, path):
        FakeReport.saved_to = path
        return Path(path)

class WindowFlowTests(unittest.TestCase):
    """Start -> worker -> summary, then the summary buttons, on a real root."""

    def setUp(self) -> None:
        try:
            self.root = _shared_root()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        self.config = {
            "host": "localhost",
            "port": 5432,
            "dbname": "zombie_sim",
            "user": "postgres",
            "password": "",
        }
        self.seen: dict = {}
        self.exits: list[dict] = []

    def tearDown(self) -> None:
        _reset_root(self.root)

    def _fake_run(
        self,
        config,
        args,
        progress_cb=None,
        report_cb=None,
        champion_counts=None,
    ):
        self.seen["args"] = args
        self.seen["count"] = self.seen.get("count", 0) + 1
        self.seen["counts"] = champion_counts
        if progress_cb:
            progress_cb("round 1")
        if report_cb:
            report_cb(FakeReport())
        return True

    def _fake_exit(self, config):
        self.exits.append(config)

    def _app(
        self,
        check_database=None,
        champions=None,
        load_champions=None,
        reset_database=None,
    ) -> gui._App:
        counts = {"human": 2, "zombie": 1} if champions is None else champions
        loader = load_champions or (lambda _config: counts)
        return gui._App(
            self.root,
            self.config,
            self._fake_run,
            self._fake_exit,
            loader,
            check_database or (lambda _config: (True, None)),
            reset_database or (lambda _config: None),
        )

    def _pump(self, predicate, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while not predicate() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertTrue(predicate(), "window did not reach the expected state")

    def _button(self, text: str) -> ttk.Button:
        stack = [self.root]
        while stack:
            widget = stack.pop()
            if isinstance(widget, ttk.Button) and widget.cget("text") == text:
                return widget
            stack.extend(widget.winfo_children())
        self.fail(f"no {text!r} button")

    def test_opening_every_section_keeps_the_window_on_screen(self):
        app = self._app()
        self._pump(lambda: app.champion_counts is not None)

        app.features_open.set(True)
        app._toggle_features()
        app.advanced.set(True)
        app._toggle_advanced()
        self.root.update()

        # The options scroll instead of growing the window past the screen,
        # and the Start row stays inside the window.
        self.assertLessEqual(self.root.winfo_reqheight(), self.root.winfo_screenheight())
        footer_bottom = app.form_footer.winfo_y() + app.form_footer.winfo_height()
        self.assertLessEqual(footer_bottom, app.start.winfo_height())
        # (The test window is hidden, so "viewable" is always false; being a
        # child of the pinned footer is what keeps Start on screen.)
        self.assertTrue(str(self._button("Start")).startswith(str(app.form_footer)))

        app.features_open.set(False)
        app._toggle_features()
        app.advanced.set(False)
        app._toggle_advanced()
        self.root.update()
        self.assertFalse(app._form_scrolls)

    def test_save_summary_button_saves_where_the_user_chose(self):
        from unittest.mock import patch

        app = self._app()
        self._pump(lambda: app.champion_counts is not None)
        self._button("Start").invoke()
        self._pump(lambda: not app.running)

        FakeReport.saved_to = None
        with patch.object(gui.filedialog, "asksaveasfilename", return_value="/tmp/x.txt"):
            self._button("Save summary...").invoke()
        self.assertEqual(str(FakeReport.saved_to), "/tmp/x.txt")
        self.assertIn("x.txt", app.save_note.get())

        FakeReport.saved_to = None
        with patch.object(gui.filedialog, "asksaveasfilename", return_value=""):
            self._button("Save summary...").invoke()
        self.assertIsNone(FakeReport.saved_to)           # cancelled: nothing written

    def test_start_worker_summary_and_both_summary_buttons(self):
        app = self._app()
        self._pump(lambda: app.champion_counts is not None)

        self._button("Start").invoke()
        self._pump(lambda: not app.running)
        self.assertIsNotNone(app.report)
        self.assertEqual(app.summary.winfo_manager(), "pack")
        self.assertEqual(self.root.minsize(), (480, 320))
        self.assertEqual(self.seen["counts"], {"human": 2, "zombie": 1})
        self.assertEqual(
            (self.seen["args"].humans, self.seen["args"].zombies), (40, 40)
        )
        self.assertFalse(self.seen["args"].carry_champions)

        self._button("New simulation").invoke()
        self.root.update()
        self.assertEqual(app.start.winfo_manager(), "pack")
        self.assertEqual(app.summary.winfo_manager(), "")

        self._pump(lambda: app.champion_counts is not None)
        self._button("Start").invoke()
        self._pump(lambda: not app.running)
        self._button("Close program").invoke()
        self._pump(lambda: self.exits == [self.config])

    def test_close_returns_before_the_clear_finishes(self):
        app = self._app()
        self._pump(lambda: app.champion_counts is not None)

        started = threading.Event()
        release = threading.Event()

        def blocking_exit(_config):
            started.set()
            release.wait(5)

        app.handle_exit = blocking_exit
        destroyed: list[bool] = []
        self.root.destroy = lambda: destroyed.append(True)   # keep the shared root
        began = time.monotonic()
        app._close()
        self.assertLess(time.monotonic() - began, 1.0)
        self.assertTrue(started.wait(5))
        release.set()
        self._pump(lambda: app._exit_done)
        # Once the clear is done the window closes.
        self._pump(lambda: destroyed)

    def test_return_starts_a_run_on_the_form_only(self):
        app = self._app()
        self._pump(lambda: app.champion_counts is not None)

        app._on_return(None)
        self._pump(lambda: not app.running)
        self.assertEqual(self.seen["count"], 1)
        self.assertIsNotNone(app.report)

        app._on_return(None)
        self.root.update()
        self.assertEqual(self.seen["count"], 1)
        self.assertEqual(app.summary.winfo_manager(), "pack")

    def test_champion_read_failure_shows_not_connected(self):
        def fail(_config):
            raise psycopg.OperationalError("connection refused")

        app = self._app(load_champions=fail)
        self._pump(lambda: app.champion_error is not None)
        self.assertEqual(app.db_status.get(), "Not connected")
        self.assertIn("disabled", app.carry_box.state())
        self.assertFalse(app.carry.get())
        self.assertIn("could not be read", app.champion_text.get())

    def test_carry_is_enabled_when_champions_exist(self):
        app = self._app()
        self._pump(lambda: app.champion_counts is not None)
        self.assertNotIn("disabled", app.carry_box.state())
        self.assertEqual(
            app.champion_text.get(), "Previous run: 2 humans, 1 zombie survived."
        )
        self.assertEqual(app.db_status.get(), "Connected")

    def test_carry_is_disabled_when_there_are_no_champions(self):
        app = self._app(champions={"human": 0, "zombie": 0})
        self._pump(lambda: app.champion_counts is not None)
        self.assertIn("disabled", app.carry_box.state())
        self.assertFalse(app.carry.get())
        self.assertEqual(
            app.champion_text.get(), "No champions from the previous run."
        )

    def test_database_settings_are_saved_in_place(self):
        app = self._app()
        self._pump(lambda: app.champion_counts is not None)

        self._button("Database settings...").invoke()
        self.root.update()
        app.settings_values["host"].set("newhost")
        app.settings_values["password"].set("-")

        with patch.object(gui, "save_db_config", return_value=Path("x.ini")) as save:
            self._button("Save and test").invoke()
            self._pump(lambda: self.config["host"] == "newhost")

        saved = save.call_args.args[0]
        self.assertEqual(saved["host"], "newhost")
        self.assertEqual(saved["password"], "")
        self.assertEqual(self.config["password"], "")
        self.assertEqual(app.db_text.get(), "postgres@newhost:5432/zombie_sim")
        self.assertFalse(app.settings_window.winfo_exists())

    def test_failed_database_test_keeps_the_settings(self):
        app = self._app(check_database=lambda _config: (False, None))
        self._pump(lambda: app.champion_counts is not None)
        before = dict(self.config)

        self._button("Database settings...").invoke()
        self.root.update()
        app.settings_values["host"].set("badhost")

        with patch.object(gui, "save_db_config") as save:
            self._button("Save and test").invoke()
            self._pump(
                lambda: app.settings_status.get().startswith("Not saved")
            )

        save.assert_not_called()
        self.assertEqual(self.config, before)
        self.assertTrue(app.settings_window.winfo_exists())

    def test_reset_rebuilds_and_refreshes_the_form(self):
        calls = {"load": 0, "reset": []}

        def loader(_config):
            calls["load"] += 1
            if calls["load"] == 1:
                return {"human": 2, "zombie": 1}
            return {"human": 0, "zombie": 0}

        def reset(config):
            calls["reset"].append(config)
            return None

        app = self._app(load_champions=loader, reset_database=reset)
        self._pump(lambda: app.champion_counts is not None)
        self._button("Database settings...").invoke()
        self.root.update()

        with patch.object(
            gui.messagebox, "askyesno", return_value=True
        ), patch.object(gui.messagebox, "showinfo") as info:
            self._button("Reset & rebuild database").invoke()
            self._pump(
                lambda: calls["load"] >= 2
                and app.champion_counts == {"human": 0, "zombie": 0}
            )
            self.assertTrue(info.called)

        self.assertEqual(calls["reset"], [self.config])
        self.assertEqual(app.champion_counts, {"human": 0, "zombie": 0})

    def test_failed_reset_keeps_the_dialog_open(self):
        seen = []

        def reset(config):
            seen.append(config)
            return "Reset failed: boom"

        app = self._app(reset_database=reset)
        self._pump(lambda: app.champion_counts is not None)
        self._button("Database settings...").invoke()
        self.root.update()

        with patch.object(gui.messagebox, "askyesno", return_value=True):
            self._button("Reset & rebuild database").invoke()
            self._pump(
                lambda: app.settings_status.get() == "Reset failed: boom"
            )

        self.assertEqual(seen, [self.config])
        self.assertTrue(app.settings_window.winfo_exists())
        self.assertNotIn("disabled", app.settings_reset.state())


if __name__ == "__main__":
    unittest.main()
