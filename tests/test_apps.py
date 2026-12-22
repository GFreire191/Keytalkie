import unittest
from pathlib import Path

import source  # noqa: F401  (finds the app's code)
import apps
from destinations import Destination
from fakes import Desktop, Window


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
        w = Window("chatgpt.exe", "app://-/index.html"); self.codex.desktop = Desktop(w)
        for w.name, url in (("Assess homelab", "codex://threads/" + self.ID), ("ChatGPT", "codex://threads/new"), ("Library", "codex:Library")):
            self.assertEqual(self.codex.session_in(w)["url"], url, w.name)
        self.assertTrue(self.codex.can_reopen({"url": "codex://threads/" + self.ID}))
        self.assertFalse(any(self.codex.can_reopen({"url": u}) for u in ("codex://threads/new", "codex:Library")))
    def test_codex_new_chat_links(self):
        w = Window("chatgpt.exe", "app://-/index.html", "Assess homelab"); d = self.codex.desktop = Desktop(w)
        project = "codex://threads/new?path=C%3A%5CLab%20Folder"
        d.links = {k: lambda: d.show(w, w.url, "ChatGPT") for k in ("codex://threads/new", project)}
        self.assertEqual(self.codex.projects(), ["Home Lab"])
        for to, _ in reversed(self.codex.new_choices(["Home Lab"])):
            d.show(w, w.url, "Assess homelab"); self.assertIsNone(self.codex.open_new(to)); self.assertIs(d.focused, w)
        self.assertEqual(d.opened, ["codex://threads/new", project])
        self.assertTrue(self.codex.open_new(Destination("new", "codex", where="project", project="Gone")))
    def test_claude_reopens_only_saved_sessions(self):
        c = self.apps.APPS["claude"]
        self.assertTrue(c.can_reopen({"url": "https://claude.ai/epitaxy/local_1234abcd"}))
        self.assertFalse(c.can_reopen({"url": "https://claude.ai/epitaxy"}))


ROUTER, SITE = "https://claude.ai/epitaxy/local_router1", "https://claude.ai/epitaxy/local_website"
NEW = "https://claude.ai/epitaxy"


class Focus(unittest.TestCase):
    """Which chat ends up with the cursor. Claude stands for every app that tells what it shows."""

    def setUp(self):
        self.one = Window("claude.exe", ROUTER, "Router - Claude")
        self.two = Window("claude.exe", SITE, "Website - Claude")
        self.desktop = Desktop(self.two, self.one)
        self.claude = apps.Claude(self.desktop)

    def test_the_window_showing_the_chat(self):
        self.assertEqual(self.claude.current_session(), {"url": SITE, "title": "Website"})
        self.assertIsNone(self.claude.focus({"url": ROUTER, "title": "Router"}))
        self.assertIs(self.desktop.focused, self.one)

    def test_a_chat_that_is_not_showing_is_opened(self):
        self.desktop.windows.remove(self.one)
        self.desktop.links["claude://claude.ai/epitaxy/local_router1"] = lambda: self.desktop.show(self.two, ROUTER)
        self.assertIsNone(self.claude.focus({"url": ROUTER, "title": "Router"}))
        self.assertEqual(self.desktop.focused.url, ROUTER)

    def test_never_settles_for_another_chat(self):
        self.desktop.windows.remove(self.one)
        self.assertEqual(self.claude.focus({"url": ROUTER, "title": "Router"}), "Couldn't open that session.")
        self.assertEqual(self.claude.focus({"url": NEW, "title": ""}), "Claude is showing something else now.")
        self.assertIsNone(self.desktop.focused)

    def test_a_switch_at_the_last_moment_is_noticed(self):
        focus = self.desktop.focus_message_box
        self.desktop.focus_message_box = lambda w: (focus(w), self.desktop.show(w, SITE))[0]
        self.assertEqual(self.claude.focus({"url": ROUTER, "title": "Router"}), "Claude switched to another session.")

    def test_not_knowing_the_chat_is_refused(self):
        self.assertEqual(self.claude.focus(None), "Couldn't tell which session you meant.")
        self.assertIsNone(self.desktop.focused)
        self.desktop.windows.clear()
        self.assertEqual(self.claude.focus(None), "The Claude app isn't open.")

    def test_no_message_box_or_no_way_to_the_front(self):
        self.one.box = False
        self.assertEqual(self.claude.focus({"url": ROUTER, "title": ""}), "Couldn't click into Claude's message box.")
        self.desktop.stuck = True
        self.assertEqual(self.claude.focus({"url": ROUTER, "title": ""}), "Windows wouldn't switch to Claude.")

    def test_a_new_session_in_a_project(self):
        self.one.buttons = {"New session in Lab": lambda: self.desktop.show(self.one, NEW), "Send": None}
        self.assertEqual(self.claude.projects(), ["Lab"])
        to = Destination("new", "claude", where="project", project="Lab")
        self.assertIsNone(self.claude.open_new(to))
        self.assertEqual((self.desktop.focused.url, self.desktop.focused), (NEW, self.one))
        gone = Destination("new", "claude", where="project", project="Gone")
        self.assertEqual(self.claude.open_new(gone), "That project isn't in Claude's sidebar.")


class PretendDesktop(unittest.TestCase):
    def test_matches_the_real_one(self):
        import win
        extra = {"show"}
        for name in (n for n in vars(Desktop) if not n.startswith("_") and n not in extra):
            self.assertTrue(callable(getattr(win, name, None)), name)


class CursorFocus(unittest.TestCase):
    """Cursor never tells which chat is showing, so its key goes to the window you used last."""

    def setUp(self):
        self.editor = Window("cursor.exe", box=False, title="code.py")
        self.agents = Window("cursor.exe", title="Cursor Agents")
        self.desktop = Desktop(self.editor, self.agents)
        self.cursor = apps.Cursor(self.desktop)

    def test_the_window_with_a_message_box(self):
        self.assertIsNone(self.cursor.current_session())
        self.assertIsNone(self.cursor.focus(None))
        self.assertIs(self.desktop.focused, self.agents)

    def test_new_chat_opens_the_agents_window_first(self):
        self.desktop.windows.remove(self.agents)
        self.desktop.links[(0x11, 0x12, 0x4E)] = lambda: self.desktop.windows.append(self.agents)
        self.assertIsNone(self.cursor.open_new(Destination("new", "cursor", where="chat")))
        self.assertEqual(self.desktop.opened, [(0x11, 0x12, 0x4E), (0x11, 0x4E)])
        self.assertIs(self.desktop.focused, self.agents)


if __name__ == "__main__":
    unittest.main()
