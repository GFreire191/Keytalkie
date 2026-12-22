import unittest

import numpy as np

import source  # noqa: F401  (finds the app's code)
import worker


class Split(unittest.TestCase):
    def test_nothing_lost(self):
        a = np.random.rand(16000 * 130).astype(np.float32); p = worker.split_audio(a)
        self.assertEqual(sum(map(len, p)), len(a)); self.assertLessEqual(max(map(len, p)), worker.MAX_CHUNK_S * 16000); np.testing.assert_array_equal(np.concatenate(p), a)
class Invented(unittest.TestCase):
    def test_noise_words_dropped(self):
        for t, c in (("you", -1.0), ("Thank you.", -.64), (".", -.1), ("*throwing*", -.2), ("so", -1.54)): self.assertTrue(worker.invented(t, c), t)
    def test_real_words_kept(self):
        for t, c in (("Thank you.", -.1), ("Hold on.", -.71), ("about the", -.95), ("Obrigado.", -.2), ("Sim.", -.3)): self.assertFalse(worker.invented(t, c), t)


class Runaway(unittest.TestCase):
    def test_stuck(self):
        self.assertEqual(worker.runaway([1, 2] + [7]*8), 7); self.assertEqual(worker.runaway([1] + [3, 4, 5]*5), 12)
    def test_speech(self):
        for t in ([], [1, 2, 3], [5]*7, [1, 2]*4, list(range(50))): self.assertEqual(worker.runaway(t), 0)


class Language(unittest.TestCase):
    def test_choice(self):
        w = worker.Whisper.__new__(worker.Whisper); w.language_ids = {"en": 0, "pt": 1, "fr": 2}; w.last_language = None; two = ["en", "pt"]
        self.assertEqual(w.choose_language([1, 5, 99], 4, two), "pt")      # a language you don't speak never wins
        self.assertEqual(w.choose_language([3, 1, 0], .8, two), "pt")      # close call on a short clip
        self.assertEqual(w.choose_language([9, 1, 0], .8, two), "en"); self.assertEqual(w.choose_language([1, 2, 9], 3, ["en", "pt", "fr"]), "fr")
        self.assertEqual(w.choose_language([1, 2, 1], .8, two), "pt")      # the last one used is no longer spoken


if __name__ == "__main__":
    unittest.main()
