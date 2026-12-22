import unittest
from pathlib import Path

import source  # noqa: F401  (finds the app's code)
from destinations import Destination


class ChatApps(unittest.TestCase):
    ID = "01a169f6-bb4a-7af0-8a14-eec1e03278ab"
    def setUp(self):
        import apps, sqlite3, tempfile; self.apps = apps; self.codex = apps.Codex(); self.codex.HOME = Path(tempfile.mkdtemp())
        db = sqlite3.connect(self.codex.HOME / "state_5.sqlite")
        db.executescript("""create table threads (id, name, title, cwd, updated_at_ms, archived, thread_source);
            create table projects (id, name, position); create table project_roots (project_id, position, path);""")
        db.executemany("insert into threads values (?,?,?,?,?,?,?)", [
            (self.ID, "Assess homelab", "first message", r"\\?\C:\Lab", 30, 0, "user"),
            ("01a169f8-67ba-74c0-b6a6-07cbab2623e8", "Guardian review", "", "", 40, 0, "guardian_review"),
            ("01a1308e-9158-7a92-a976-ace3638c2e53", None, "Untitled  chat", "", 10, 0, "user"),
            ("01a1326a-e297-7491-886b-a507665c7e67", "Old one", "", "", 50, 1, "user")])
        db.executemany("insert into projects values (?,?,?)", [("p1", "Home Lab", 0)])
        db.executemany("insert into project_roots values (?,?,?)", [("p1", 0, r"C:\Lab Folder")]); db.commit(); db.close()
    def test_old_shortcuts_are_claude(self):
        self.assertIs(self.apps.get(None), self.apps.APPS["claude"]); self.assertIs(self.apps.get("codex"), self.apps.APPS["codex"])
    def test_codex_chats(self):
        got = self.codex.sessions()
        self.assertEqual([(x["title"], x["folder"]) for x in got], [("Assess homelab", r"C:\Lab"), ("Untitled chat", "")])
        self.assertEqual(got[0]["url"], "codex://threads/" + self.ID)
    def test_no_codex_is_fine(self):
        self.codex.HOME = Path("nowhere"); self.assertEqual((self.codex.sessions(), self.codex.projects()), ([], []))
    def test_codex_chat_showing(self):
        import win; was = win.documents
        try:
            for name, url in (("Assess homelab", "codex://threads/" + self.ID), ("ChatGPT", "codex://threads/new"), ("Library", "codex:Library")):
                win.documents = lambda h, n=name: [{"url": "app://-/index.html", "name": n}]
                self.assertEqual(self.codex.session_in(1)["url"], url, name)
            self.assertTrue(self.codex.can_reopen({"url": "codex://threads/" + self.ID}))
            self.assertFalse(any(self.codex.can_reopen({"url": u}) for u in ("codex://threads/new", "codex:Library")))
        finally: win.documents = was
    def test_codex_new_chat_links(self):
        import os, win; opened = []; was = os.startfile, win.press, self.codex.focus
        os.startfile, win.press = opened.append, lambda vk: True; self.codex._wait_for_page = lambda url: 1; self.codex.focus = lambda s=None: None
        try:
            self.assertEqual(self.codex.projects(), ["Home Lab"])
            for to, _ in reversed(self.codex.new_choices(["Home Lab"])): self.codex.open_new(to)
            self.assertEqual(opened, ["codex://threads/new", "codex://threads/new?path=C%3A%5CLab%20Folder"])
            self.assertTrue(self.codex.open_new(Destination("new", "codex", where="project", project="Gone")))
        finally: os.startfile, win.press, _ = was
    def test_claude_reopens_only_saved_sessions(self):
        c = self.apps.APPS["claude"]
        self.assertTrue(c.can_reopen({"url": "https://claude.ai/epitaxy/local_1234abcd"}))
        self.assertFalse(c.can_reopen({"url": "https://claude.ai/epitaxy"}))


if __name__ == "__main__":
    unittest.main()
