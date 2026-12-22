import unittest
from pathlib import Path

import source  # noqa: F401  (finds the app's code)


class Home(unittest.TestCase):
    def test_folder_from_first_version(self):
        import home, tempfile; was = home.NEW, home.OLD; t = Path(tempfile.mkdtemp()); home.NEW, home.OLD = t/"new", t/"old"
        try:
            self.assertEqual(home.folder(), home.NEW); home.adopt(); self.assertFalse(home.NEW.exists())
            home.OLD.mkdir(); (home.OLD/"settings.json").write_text("mine"); f = (home.OLD/"log.txt").open("w")
            home.adopt(); self.assertEqual(home.folder(), home.OLD)      # in use: keep going with the old one
            f.close(); home.adopt(); self.assertEqual(home.folder(), home.NEW); self.assertEqual((home.NEW/"settings.json").read_text(), "mine"); self.assertFalse(home.OLD.exists())
            home.OLD.mkdir(); home.adopt(); self.assertEqual((home.NEW/"settings.json").read_text(), "mine")   # never overwrites
        finally: home.NEW, home.OLD = was


if __name__ == "__main__":
    unittest.main()
