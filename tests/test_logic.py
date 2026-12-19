import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from cleanup import clean
from keys import Matcher, describe, problem_with
import time, logging
import numpy as np, worker, audio, early
logging.disable(logging.CRITICAL)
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

class Cleanup(unittest.TestCase):
    def check(self, a, b, **k): self.assertEqual(clean(a, **k), b)
    def test_english(self):
        self.check("Open the page, and um, add a button.", "Open the page, and add a button.")
        self.check("Um, I, I think the the test, uh, failed.", "I think the test failed.")
        self.check("The umbrella is in the summer house.", "The umbrella is in the summer house.")
    def test_portuguese_um_kept(self):
        self.check("Adiciona um botÃ£o para mudar o atalho.", "Adiciona um botÃ£o para mudar o atalho.")
        self.check("Quero um teste.", "Quero um teste.")
        self.check("Uh, isto nÃ£o estÃ¡ bem.", "Isto nÃ£o estÃ¡ bem.")
    def test_corrections(self):
        self.check("Ask cloud code about clouds.", "Ask Claude Code about clouds.", corrections={"cloud code": "Claude Code"})
        self.check("use a path", r"use C:\1", corrections={"a path": r"C:\1"})
    def test_only_filler(self): self.check("Um.", "")

class Split(unittest.TestCase):
    def test_nothing_lost(self):
        a = np.random.rand(16000 * 130).astype(np.float32); p = worker.split_audio(a)
        self.assertEqual(sum(map(len, p)), len(a)); self.assertLessEqual(max(map(len, p)), worker.MAX_CHUNK_S * 16000); np.testing.assert_array_equal(np.concatenate(p), a)
class Invented(unittest.TestCase):
    def test_noise_words_dropped(self):
        for t, c in (("you", -1.0), ("Thank you.", -.64), (".", -.1), ("*throwing*", -.2), ("so", -1.54)): self.assertTrue(worker.invented(t, c), t)
    def test_real_words_kept(self):
        for t, c in (("Thank you.", -.1), ("Hold on.", -.71), ("about the", -.95), ("Obrigado.", -.2), ("Sim.", -.3)): self.assertFalse(worker.invented(t, c), t)
class Language(unittest.TestCase):
    def test_choice(self):
        w = worker.Whisper.__new__(worker.Whisper); w.language_ids = {"en": 0, "pt": 1}; w.last_language = None
        self.assertEqual(w.choose_language([1, 5, 99], 4), "pt")      # a third language never wins
        self.assertEqual(w.choose_language([3, 1, 0], .8), "pt")      # close call on a short clip
        self.assertEqual(w.choose_language([9, 1, 0], .8), "en"); self.assertEqual(w.choose_language([1, 2, 0], 3), "pt")
class HeadStartTest(unittest.TestCase):
    class Rec:
        def __init__(self): self.blocks = []; self.last_loud_frame = 0; self.t = 0
        def say(self, seconds): self.blocks.append(np.full((int(seconds*48000), 1), .1, np.float32)); self.last_loud_frame = sum(map(len, self.blocks)); self.t = time.monotonic()
        def hush(self, seconds): self.blocks.append(np.zeros((int(seconds*48000), 1), np.float32))
        def quiet_for(self): return time.monotonic() - self.t
        def snapshot(self, f=0): return sum(map(len, self.blocks)), audio.cut(list(self.blocks), f)
    def run_it(self, steps, fail=False):
        r = self.Rec(); self.calls = []
        def write(x):
            if fail and not self.calls: self.calls.append(0); raise RuntimeError("busy")
            self.calls.append(len(x)/16000); return f"[{len(x)/16000:.0f}s]"
        r.say(1); h = early.HeadStart(r, write)
        for s in steps: s(r)
        return h.finish(r.last_loud_frame, r.blocks), h
    def test_ready_when_nothing_follows(self):
        t, h = self.run_it([lambda r: r.hush(.3), lambda r: time.sleep(.4)]); self.assertTrue(h.reused); self.assertEqual(t, "[1s]"); self.assertEqual(len(self.calls), 1)
    def test_later_words_are_not_lost(self):
        t, h = self.run_it([lambda r: r.hush(.3), lambda r: time.sleep(.4), lambda r: r.say(2)]); self.assertFalse(h.reused); self.assertEqual(t, "[3s]")
    def test_long_speech_is_settled_once(self):
        t, h = self.run_it([lambda r: r.say(13), lambda r: r.hush(.5), lambda r: time.sleep(.9), lambda r: r.say(4)]); self.assertEqual(t, "[14s] [4s]")
    def test_failure_falls_back(self):
        t, h = self.run_it([lambda r: r.hush(.3), lambda r: time.sleep(.4)], fail=True); self.assertEqual(t, "[1s]")
    def test_cut_is_exact(self):
        b = [np.random.rand(480, 1).astype(np.float32) for _ in range(100)]; np.testing.assert_array_equal(audio.cut(b, 1000), audio.to_16k(np.concatenate(b)[1000:]))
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
    def test_old_settings_are_kept(self):
        import app, tempfile, json; app.SETTINGS = Path(tempfile.mkdtemp())/"s.json"
        app.SETTINGS.write_text(json.dumps({"dictate": [5], "claude": [163], "chosen": [6], "chosen_session": {"url": "u", "title": "T"}, "mode": "both"}))
        for _ in range(2):
            s = app.load_settings(); t = s["targets"]; self.assertEqual((s["dictate"], s["claude"], len(t), t[0]["kind"], t[0]["keys"], t[0]["title"], t[0]["url"]), ([5], [163], 1, "session", [6], "T", "u")); self.assertNotIn("chosen", s)
        self.assertEqual(app.DEFAULTS["targets"], [])
unittest.main()
