"""Choosing keys, from real key events to what is saved."""
import tempfile
import unittest
from pathlib import Path

import source  # noqa: F401  (finds the app's code)
from choosing import KeyChooser
from destinations import Destination
from keys import Matcher
from settings import Settings

CTRL, F8, F9, D, ESC, MOUSE_BACK = 0xA2, 0x77, 0x78, 0x44, 0x1B, 0x05
CHAT = Destination("chat", "claude", "Router", url="u1")


class Choosing(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(Path(tempfile.mkdtemp()) / "settings.json")
        self.said, self.other = [], []
        self.matcher = Matcher(self.emit)
        self.chooser = KeyChooser(self.settings, lambda on: self.matcher.begin_capture() if on else self.matcher.end_capture())

    def emit(self, kind, value):
        self.said.append(self.chooser.captured(value)) if kind == "captured" else self.other.append(kind)

    def press(self, *combo):
        """Returns whether the keys were hidden from other apps."""
        hidden = [self.matcher.handle(k, 1) for k in combo]
        for k in combo:
            self.matcher.handle(k, 0)
        return all(hidden)

    def test_changing_a_shortcut(self):
        self.chooser.begin("claude")
        self.assertTrue(self.press(F8, CTRL))
        self.assertEqual((self.said, self.settings.shortcut("claude").keys), ([None], (F8, CTRL)))
        self.assertIsNone(self.chooser.choosing)
        self.assertFalse(self.press(D))  # the keyboard is yours again

    def test_keeps_waiting_after_refused_keys(self):
        self.settings.give_keys("codex", [F9])
        self.chooser.begin("claude")
        for combo in ([D], [ESC], [F9]):
            self.press(*combo)
            self.assertEqual(self.chooser.choosing, "claude")
        self.assertIn("needed for typing", self.said[0])
        self.assertIn("Esc", self.said[1])
        self.assertEqual(self.said[2], "“Type into the Codex chat showing” already uses F9.")
        self.press(MOUSE_BACK)
        self.assertEqual(self.settings.shortcut("claude").keys, (MOUSE_BACK,))

    def test_its_own_keys_are_not_taken(self):
        self.settings.give_keys("claude", [F8])
        self.chooser.begin("claude")
        self.press(F8)
        self.assertEqual(self.said, [None])

    def test_a_new_shortcut_is_saved_only_with_keys(self):
        before = self.settings.shortcuts
        self.chooser.begin(CHAT)
        self.press(D)
        self.assertEqual(self.settings.shortcuts, before)
        self.chooser.cancel()
        self.assertEqual(Settings(self.settings.path).shortcuts, before)
        self.assertFalse(self.press(F9))
        self.chooser.begin(CHAT)
        self.press(F9)
        self.assertEqual(Settings(self.settings.path).going_to(CHAT).keys, (F9,))

    def test_never_two_shortcuts_to_one_place(self):
        have = self.settings.add(CHAT)  # one without keys, as older versions could leave behind
        self.chooser.begin(Destination("chat", "claude", "Router, renamed", url="u1"))
        self.press(F9)
        self.assertEqual([s.id for s in self.settings.shortcuts if s.keys == (F9,)], [have.id])

    def test_keys_that_arrive_after_cancelling(self):
        self.chooser.begin("claude")
        self.chooser.cancel()
        self.assertIsNone(self.chooser.captured({F8}))
        self.assertNotEqual(self.settings.shortcut("claude").keys, (F8,))


if __name__ == "__main__":
    unittest.main()
