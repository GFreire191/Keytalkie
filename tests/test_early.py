import time
import unittest

import numpy as np

import source  # noqa: F401  (finds the app's code)
import audio
import early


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


if __name__ == "__main__":
    unittest.main()
