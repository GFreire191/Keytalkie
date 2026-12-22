"""Settings, through real files in a temporary folder."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import source  # noqa: F401  (finds the app's code)
import apps
from destinations import CURSOR, Destination
from settings import Settings

CHAT = Destination("chat", "codex", "Fix the router", url="codex://threads/1")
OURS = [{"id": "a", "keys": [6], "kind": "session", "url": "u", "title": "T"},
        {"id": "b", "keys": [5], "app": "codex", "kind": "new", "where": "project", "project": "Lab", "title": "New"}]


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.path = self.folder / "settings.json"

    def write(self, data):
        self.path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def saved(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def kept(self):
        return [p.read_text(encoding="utf-8") for p in self.folder.glob("settings-old-*.json")]

    def test_first_run(self):
        s = Settings(self.path)
        self.assertTrue(s.is_new)
        self.assertIsNone(s.problem)
        self.assertIn("en", s.languages)
        self.assertEqual((s.mode, s.shortcut("dictate").keys), ("hold", (0xA2, 0x5B)))
        self.assertEqual([x.id for x in s.shortcuts], ["dictate", *apps.APPS])  # every app has a key to set
        self.assertFalse(Settings(self.path).is_new)

    def test_options_are_saved_and_reported(self):
        told = []
        s = Settings(self.path, lambda: told.append(s.mode))
        s.change(mode="both", mic="Desk")
        self.assertEqual(told, ["both"])
        self.assertEqual((Settings(self.path).mode, Settings(self.path).mic), ("both", "Desk"))
        with self.assertRaises(ValueError):
            s.change(dictate=[5])

    def test_reads_every_kind_of_shortcut(self):
        self.write({"claude": [163], "targets": OURS})
        s = Settings(self.path)
        self.assertEqual(s.shortcut("dictate").destination, CURSOR)
        self.assertEqual((s.shortcut("claude").keys, s.shortcut("claude").destination), ((163,), Destination("showing", "claude")))
        self.assertEqual(s.shortcut("a").destination, Destination("chat", "claude", "T", url="u"))  # no app means Claude
        self.assertEqual(s.shortcut("b").destination, Destination("new", "codex", "New", where="project", project="Lab"))

    def test_your_own_shortcuts(self):
        s = Settings(self.path)
        new = s.add(CHAT, [5])
        s.give_keys(new.id, [6])
        s.give_keys("cursor", [7])
        s.rename({CHAT.url: "Router, fixed"})
        again = Settings(self.path)
        found = again.going_to(CHAT)  # the same chat, though its title changed
        self.assertEqual((found.id, found.keys, found.destination.title), (new.id, (6,), "Router, fixed"))
        self.assertEqual(again.shortcut("cursor").keys, (7,))
        again.remove(new.id)
        self.assertIsNone(Settings(self.path).going_to(CHAT))

    def test_the_file_keeps_its_layout(self):
        self.write({"mode": "both", "targets": OURS, "from the future": 1})
        s = Settings(self.path)
        s.add(CHAT, [8])
        s.add(Destination("new", "claude", "New chat", where="chat"), [9])
        saved = self.saved()
        self.assertEqual((saved["mode"], saved["from the future"], saved["targets"][:2]), ("both", 1, OURS))
        for t in saved["targets"]:
            t.pop("id")
        self.assertEqual(saved["targets"][2:], [
            {"keys": [8], "app": "codex", "title": "Fix the router", "kind": "session", "url": CHAT.url},
            {"keys": [9], "app": "claude", "title": "New chat", "kind": "new", "where": "chat"}])

    def test_old_languages(self):
        for old, new in (("??", ["en", "pt"]), ("pt", ["pt"]), ("en", ["en"])):
            self.write({"language": old})
            self.assertEqual(Settings(self.path).languages, new)

    def test_the_one_chosen_session_of_old(self):
        self.write({"dictate": [5], "chosen": [6], "chosen_session": {"url": "u", "title": "T"}})
        for _ in range(2):
            own = Settings(self.path).shortcuts[1 + len(apps.APPS):]
            self.assertEqual([(s.keys, s.destination) for s in own], [((6,), Destination("chat", "claude", "T", url="u"))])
        self.assertNotIn("chosen", self.saved())

    def test_a_damaged_file_is_kept(self):
        for bad in ('{"mode": "both",', "[1]", '{"targets": [{"id": "a"}]}', '{"targets": 5}', '{"mode": 5}', '{"claude": 5}'):
            self.setUp()
            self.write(bad)
            s = Settings(self.path)
            self.assertEqual((s.mode, self.kept()), ("hold", [bad]), bad)
            self.assertIn("settings-old-", s.problem)
            s.change(mode="toggle")
            self.assertEqual(self.kept(), [bad])
            again = Settings(self.path)
            self.assertEqual((again.mode, again.problem), ("toggle", None))

    def test_a_file_that_cannot_be_opened_is_left_until_a_change(self):
        self.write({"mode": "both"})
        with mock.patch.object(Path, "read_text", side_effect=PermissionError):
            s = Settings(self.path)
        self.assertTrue(s.problem)
        self.assertEqual((self.saved(), self.kept()), ({"mode": "both"}, []))
        s.change(mode="toggle")
        self.assertEqual((self.saved()["mode"], self.kept()), ("toggle", ['{"mode": "both"}']))


if __name__ == "__main__":
    unittest.main()
