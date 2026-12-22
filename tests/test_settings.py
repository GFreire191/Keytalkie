import unittest
from pathlib import Path

import source  # noqa: F401  (finds the app's code)


class Settings(unittest.TestCase):
    def setUp(self):
        import apps; self.apps = apps
    def test_old_setting(self):
        import app, tempfile, json; app.SETTINGS = Path(tempfile.mkdtemp())/"s.json"
        for old, new in (("??", ["en", "pt"]), ("pt", ["pt"]), ("en", ["en"])):
            app.SETTINGS.write_text(json.dumps({"language": old})); self.assertEqual(app.load_settings()["languages"], new)
        app.SETTINGS.unlink(); self.assertIn("en", app.load_settings()["languages"])
    def test_old_settings_are_kept(self):
        import app, tempfile, json; app.SETTINGS = Path(tempfile.mkdtemp())/"s.json"
        app.SETTINGS.write_text(json.dumps({"dictate": [5], "claude": [163], "chosen": [6], "chosen_session": {"url": "u", "title": "T"}, "mode": "both"}))
        for _ in range(2):
            s = app.load_settings(); t = s["targets"]; self.assertEqual((s["dictate"], s["claude"], len(t), t[0]["kind"], t[0]["keys"], t[0]["title"], t[0]["url"]), ([5], [163], 1, "session", [6], "T", "u")); self.assertNotIn("chosen", s)
        self.assertEqual(app.DEFAULTS["targets"], [])
    def test_every_app_has_a_key_setting(self):
        import app, tempfile, json; app.SETTINGS = Path(tempfile.mkdtemp())/"s.json"; app.SETTINGS.write_text(json.dumps({"claude": [163]}))
        s = app.load_settings(); self.assertEqual((s["claude"], s["codex"], s["cursor"]), ([163], [], []))
        self.assertTrue(all(k in app.DEFAULTS for k in self.apps.APPS))


if __name__ == "__main__":
    unittest.main()
