"""The real Settings window, kept hidden, with a pretend app around it."""
import tempfile
import time
import tkinter as tk
import types
import unittest
from pathlib import Path
from unittest import mock

import source  # noqa: F401  (finds the app's code)
import apps
import settings_window
from destinations import Destination
from settings import Settings

F8, D = 0x77, 0x44
CHATS = [{"url": f"https://claude.ai/epitaxy/local_{n:08d}", "title": f"Chat {n}", "folder": r"C:\Lab", "used": 1e12 - n,
          "app": "claude"} for n in range(30)]


class Window(unittest.TestCase):
    def setUp(self):
        for target, name, value in ((tk.Toplevel, "focus_force", lambda w: None), (tk.Toplevel, "lift", lambda w: None),
                                    (apps, "all_sessions", lambda: CHATS), (apps.Claude, "projects", lambda a: []),
                                    (settings_window.audio, "microphones", lambda: [])):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.errors, self.todo, self.listening = [], [], []
        self.root.report_callback_exception = lambda *error: self.errors.append(error)
        self.settings = Settings(Path(tempfile.mkdtemp()) / "settings.json")
        app = types.SimpleNamespace(root=self.root, settings=self.settings, listen_for_keys=self.listening.append,
                                    on_ui=lambda fn, *args: self.todo.append((fn, args)))
        self.w = settings_window.SettingsWindow(app)
        self.w.window.withdraw()
        self.front = True
        self.w._in_front = lambda: self.front
        self.run_ui(lambda: self.w.loaded)

    def run_ui(self, until):
        end = time.monotonic() + 5
        while not until() and time.monotonic() < end:
            while self.todo:
                fn, args = self.todo.pop(0)
                fn(*args)
            self.root.update()
            time.sleep(0.005)
        self.assertTrue(until())
        self.assertEqual(self.errors, [])

    def label(self, name):
        return self.w.key_labels[name]["text"]

    def test_the_chat_showing_when_find_hides_it(self):
        chat = CHATS[25]  # far down, behind "Show more" too
        self.w.query.set("nothing like it")
        with mock.patch.object(apps, "showing_now", lambda: (apps.APPS["claude"], chat)):
            self.w.add_showing()
            self.run_ui(lambda: self.w.chooser.choosing)
        self.assertEqual((self.w.query.get(), self.label("new")), ("", "Press the keys you want…"))
        self.assertEqual(self.settings.shortcuts, Settings(self.settings.path).shortcuts)
        self.assertIsNone(self.settings.going_to(Destination("chat", "claude", url=chat["url"])))
        self.w.captured({F8})
        made = self.settings.going_to(Destination("chat", "claude", url=chat["url"]))
        self.assertEqual((made.keys, self.label(made.id)), ((F8,), "F8"))

    def test_refused_keys_then_good_ones(self):
        self.w.capture("dictate")
        self.w.captured({D})
        self.assertIn("needed for typing", self.w.message["text"])
        self.assertEqual((self.label("dictate"), self.w.buttons["dictate"]["text"]), ("Press the keys you want…", "Cancel"))
        self.w.captured({F8})
        self.assertEqual((self.w.message["text"], self.label("dictate"), self.w.buttons["dictate"]["text"]), ("", "F8", "Change"))
        self.assertEqual(self.listening, [True, False])

    def test_going_to_another_app_cancels(self):
        self.w.capture("claude")
        self.front = False
        self.w._left()
        self.run_ui(lambda: self.w.chooser.choosing is None)
        self.assertEqual((self.label("claude"), self.listening), ("Left Alt + Left Win", [True, False]))

    def test_choosing_survives_the_list_being_rebuilt(self):
        self.w.capture("claude")
        self.w.show_targets()
        self.assertEqual(self.label("claude"), "Press the keys you want…")
        self.w.buttons["claude"].invoke()  # now says Cancel
        self.assertEqual(self.label("claude"), "Left Alt + Left Win")
        self.assertIsNone(self.w.chooser.choosing)


if __name__ == "__main__":
    unittest.main()
