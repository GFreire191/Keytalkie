import unittest

import source  # noqa: F401  (finds the app's code)
from keys import Matcher, describe, problem_with

CTRL, WIN, ALT, F8, D, ESC = 0xA2, 0x5B, 0xA4, 0x77, 0x44, 0x1B


class Keys(unittest.TestCase):
    def make(self, mode="hold", **b):
        self.ev = []
        m = Matcher(lambda k, v: self.ev.append((k, v)))
        m.configure(b or {"dictate": [CTRL, WIN], "claude": [ALT, WIN]}, mode); return m
    def test_hold_either_order(self):
        for a, b in ((CTRL, WIN), (WIN, CTRL)):
            m = self.make(); m.handle(a, 1); m.handle(b, 1); m.handle(b, 1); m.handle(a, 0); m.handle(b, 0)
            self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
    def test_other_shortcut_cancels(self):
        m = self.make(); m.handle(CTRL, 1); m.handle(WIN, 1)
        self.assertFalse(m.handle(D, 1)); self.assertEqual(self.ev[-1], ("cancel", None))
        m.handle(CTRL, 0); self.assertEqual(len(self.ev), 2)
    def test_single_key_is_hidden(self):
        m = self.make(dictate=[F8]); self.assertTrue(m.handle(F8, 1)); self.assertTrue(m.handle(F8, 1)); self.assertTrue(m.handle(F8, 0))
        self.assertFalse(m.handle(D, 1))
    def test_toggle(self):
        m = self.make("toggle", dictate=[F8])
        for _ in range(2): m.handle(F8, 1); m.handle(F8, 0); m.handle(D, 1); m.handle(D, 0)
        self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
    def test_both_long_press_stops_on_release(self):
        for combo in ([F8], [CTRL, WIN]):
            m = self.make("both", dictate=combo); [m.handle(k, 1) for k in combo]; m.began -= 1; [m.handle(k, 0) for k in combo]
            self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
    def test_both_click_keeps_listening(self):
        for combo in ([F8], [CTRL, WIN]):
            m = self.make("both", dictate=combo); [m.handle(k, d) for d in (1, 0) for k in combo]
            m.handle(D, 1); m.handle(D, 0); self.assertEqual(self.ev, [("start", "dictate")])
            [m.handle(k, d) for d in (1, 0) for k in combo]; self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
            [m.handle(k, 1) for k in combo]; m.began -= 1; [m.handle(k, 0) for k in combo]
            self.assertEqual(self.ev[2:], [("start", "dictate"), ("stop", None)])
    def test_both_cancels(self):
        m = self.make("both"); m.handle(CTRL, 1); m.handle(WIN, 1); m.handle(D, 1); self.assertEqual(self.ev[-1], ("cancel", None))
        m = self.make("both", dictate=[F8]); m.handle(F8, 1); m.handle(F8, 0); self.assertTrue(m.handle(ESC, 1)); self.assertEqual(self.ev[-1], ("cancel", None))
    def test_escape(self):
        m = self.make("toggle", dictate=[F8]); m.handle(F8, 1); m.handle(F8, 0)
        self.assertTrue(m.handle(ESC, 1)); self.assertTrue(m.handle(ESC, 0)); self.assertEqual(self.ev[-1], ("cancel", None))
        self.assertFalse(m.handle(ESC, 1))
    def test_stale_key_dropped(self):
        m = self.make(); m.handle(D, 1); m.pressed[D] -= 1; m.is_down = lambda k: k != D
        m.handle(CTRL, 1); m.handle(WIN, 1); self.assertEqual(self.ev, [("start", "dictate")])
    def test_fast_press_kept(self):
        m = self.make(); m.is_down = lambda k: False
        m.handle(CTRL, 1); m.handle(WIN, 1); self.assertEqual(self.ev, [("start", "dictate")])
    def test_extend_to_other_binding(self):
        m = self.make(dictate=[CTRL, WIN], claude=[CTRL, WIN, ALT]); [m.handle(k, 1) for k in (CTRL, WIN, ALT)]
        self.assertEqual(self.ev, [("start", "dictate"), ("retarget", "claude")])
    def test_capture(self):
        m = self.make(); m.begin_capture(); self.assertTrue(m.handle(CTRL, 1)); m.handle(F8, 1); m.handle(CTRL, 0); m.handle(F8, 0)
        self.assertEqual(self.ev, [("captured", frozenset({CTRL, F8}))]); self.assertEqual(describe({CTRL, F8}), "Left Ctrl + F8")
    def test_bad_choices(self):
        self.assertTrue(problem_with({D})); self.assertTrue(problem_with({0xA0, D})); self.assertTrue(problem_with({ESC}))
        self.assertIsNone(problem_with({F8})); self.assertIsNone(problem_with({CTRL, D})); self.assertIsNone(problem_with({0xA3})); self.assertIsNone(problem_with({5}))


class Shortcuts(unittest.TestCase):
    def matcher(self, mode, **b):
        self.ev = []; m = Matcher(lambda k, v: self.ev.append((k, v))); m.configure(b, mode); return m
    def test_fifty_shortcuts(self):
        combos = {f"s{i}": [CTRL, 0x70 + i] for i in range(24)} | {f"a{i}": [ALT, CTRL, 0x41 + i] for i in range(26)}
        m = self.matcher("hold", **combos)
        for n, c in combos.items():
            self.ev.clear(); [m.handle(k, 1) for k in c]; [m.handle(k, 0) for k in c]
            self.assertEqual(self.ev, [("start", n), ("stop", None)], n)
    def test_key_and_bigger_combo_in_every_mode(self):
        for mode in ("hold", "toggle", "both"):
            m = self.matcher(mode, one=[F8], two=[F8, D]); m.handle(F8, 1); m.handle(D, 1)
            self.assertEqual(self.ev, [("start", "one"), ("retarget", "two")], mode)
    def test_unset_never_fires(self):
        m = self.matcher("hold", a=[], b=[F8]); m.handle(D, 1); m.handle(D, 0); self.assertEqual(self.ev, [])


if __name__ == "__main__":
    unittest.main()
