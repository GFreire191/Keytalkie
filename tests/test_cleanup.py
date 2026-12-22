import unittest

import source  # noqa: F401  (finds the app's code)
from cleanup import apply_corrections, clean


class Cleanup(unittest.TestCase):
    def check(self, a, b, lang="en"): self.assertEqual(clean(a, lang), b)
    def test_english(self):
        self.check("Open the page, and um, add a button.", "Open the page, and add a button.")
        self.check("Um, I, I think the the test, uh, failed.", "I think the test failed.")
        self.check("The umbrella is in the summer house.", "The umbrella is in the summer house.")
    def test_portuguese_um_kept(self):
        self.check("Adiciona um botão para mudar o atalho.", "Adiciona um botão para mudar o atalho.", "pt")
        self.check("Quero um um teste.", "Quero um teste.", "pt")
        self.check("Uh, isto não está bem.", "Isto não está bem.", "pt")
    def test_other_languages_left_alone(self):
        self.check("Er geht um die Ecke.", "Er geht um die Ecke.", "de"); self.check("Nous nous levons.", "Nous nous levons.", "fr")
        self.check("Er is iemand.", "Er is iemand.", "nl"); self.check("今日はいい天気です。", "今日はいい天気です。", "ja")
    def test_corrections(self):
        self.assertEqual(apply_corrections("Ask cloud code about clouds.", {"cloud code": "Claude Code"}), "Ask Claude Code about clouds.")
        self.assertEqual(apply_corrections("use a path", {"a path": r"C:\1"}), r"use C:\1")
    def test_only_filler(self): self.check("Um.", "")


if __name__ == "__main__":
    unittest.main()
