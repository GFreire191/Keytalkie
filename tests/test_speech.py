"""The speech helper, talking to a stand-in process over real pipes."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

import source  # noqa: F401  (finds the app's code)
from speech import LOADING, SpeechHelper, writing_limit

SOUND = np.zeros(32000, np.float32)


def wait(check, seconds=5):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


class Speech(unittest.TestCase):
    def make(self, *plan, idle_minutes=5, loading=10, writing=10):
        self.starts = Path(tempfile.mkdtemp())
        self.slow = []
        helper = SpeechHelper(idle_minutes, lambda: self.slow.append(1),
                              [sys.executable, str(Path(__file__).with_name("fake_worker.py")), str(self.starts), *plan],
                              loading, lambda seconds, graphics_card: writing)
        self.addCleanup(helper.close)
        return helper

    def started(self):
        return len(list(self.starts.iterdir()))

    def write_in_background(self, helper):
        result = []

        def work():
            try:
                result.append(helper.transcribe(SOUND, ["en"]))
            except Exception as exc:
                result.append(exc)
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        self.assertTrue(wait(lambda: self.started() and helper._writing))
        return thread, result

    def test_writes_and_stays_loaded(self):
        helper = self.make()
        self.assertEqual(helper.transcribe(SOUND, ["pt", "en"]), [["2s", "pt"]])
        helper.transcribe(SOUND, ["en"])
        self.assertEqual(self.started(), 1)
        self.assertEqual(self.slow, [])

    def test_getting_ready_never_waits_for_writing(self):
        helper = self.make("slow")
        thread, result = self.write_in_background(helper)
        began = time.monotonic()
        helper.prepare()
        helper.rest()
        self.assertLess(time.monotonic() - began, 0.3)
        self.assertTrue(thread.is_alive())
        thread.join(10)
        self.assertEqual(result, [[["2s", "en"]]])

    def test_a_crash_gets_one_more_try(self):
        for problem in ("crash", "error", "no-model", "crash-load"):
            helper = self.make(problem)
            self.assertEqual(helper.transcribe(SOUND, ["en"]), [["2s", "en"]], problem)
            self.assertEqual(self.started(), 2)

    def test_a_hang_is_given_up_and_tried_again(self):
        for problem, limits in (("hang", {"writing": 0.5}), ("hang-load", {"loading": 1})):
            helper = self.make(problem, **limits)
            began = time.monotonic()
            self.assertEqual(helper.transcribe(SOUND, ["en"]), [["2s", "en"]], problem)
            self.assertLess(time.monotonic() - began, 5)
            self.assertEqual(self.started(), 2)

    def test_two_hangs_are_reported(self):
        helper = self.make("hang", "hang", writing=0.3)
        with self.assertRaisesRegex(RuntimeError, "still writing after 1 s"):  # the second gets twice as long
            helper.transcribe(SOUND, ["en"])
        self.assertFalse(helper.running)

    def test_says_why_only_from_before_there_was_sound(self):
        with self.assertRaisesRegex(RuntimeError, r"closed while loading \(exit code 0x1\), saying: out of memory"):
            self.make("crash-load", "crash-load").transcribe(SOUND, ["en"])
        with self.assertRaises(RuntimeError) as failed:
            self.make("crash", "crash").transcribe(SOUND, ["en"])
        self.assertEqual(str(failed.exception), "the speech helper closed while writing (exit code 0x1)")

    def test_the_real_limits_are_generous(self):
        self.assertGreaterEqual(LOADING, 45)
        self.assertGreater(writing_limit(600, graphics_card=True), 600)
        self.assertGreater(writing_limit(10, graphics_card=False), 200)  # the processor is slow, not stuck

    def test_two_crashes_are_reported(self):
        helper = self.make("crash", "crash")
        with self.assertRaises(RuntimeError):
            helper.transcribe(SOUND, ["en"])
        self.assertEqual(self.started(), 2)
        self.assertEqual(helper.transcribe(SOUND, ["en"]), [["2s", "en"]])  # and the next one works

    def test_says_when_there_is_no_graphics_card(self):
        self.make("no-card").transcribe(SOUND, ["en"])
        self.assertEqual(self.slow, [1])

    def test_unloads_when_idle_and_loads_again(self):
        helper = self.make(idle_minutes=0.005)
        helper.transcribe(SOUND, ["en"])
        self.assertTrue(helper.running)
        self.assertTrue(wait(lambda: not helper.running))
        self.assertEqual(helper.transcribe(SOUND, ["en"]), [["2s", "en"]])

    def test_never_unloads_while_writing(self):
        helper = self.make("slow", idle_minutes=0.005)
        thread, result = self.write_in_background(helper)
        helper.rest()
        thread.join(10)
        self.assertEqual((result, self.started()), ([[["2s", "en"]]], 1))

    def test_speaking_stops_the_countdown(self):
        helper = self.make(idle_minutes=0.005)
        helper.rest()
        helper.prepare()
        time.sleep(0.6)
        self.assertTrue(helper.running)

    def test_quitting_does_not_wait_or_start_again(self):
        helper = self.make("slow")
        thread, result = self.write_in_background(helper)
        began = time.monotonic()
        helper.close()
        thread.join(5)
        self.assertLess(time.monotonic() - began, 1)
        self.assertIsInstance(result[0], Exception)
        self.assertEqual(self.started(), 1)
        self.assertFalse(helper.running)


if __name__ == "__main__":
    unittest.main()
