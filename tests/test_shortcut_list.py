import unittest

import source  # noqa: F401  (finds the app's code)
from destinations import Destination
from settings import Shortcut


class ShortcutList(unittest.TestCase):
    def setUp(self):
        import apps, settings_window; self.apps, self.s = apps, settings_window
        self.codex = apps.Codex(); self.codex._roots = lambda: {"Home Lab": r"C:\\Lab"}
        u = lambda n: f"codex://threads/{n:036d}"
        self.chats = [{"url": u(1), "title": "Fix the router", "folder": r"C:\\Lab\\net", "used": 3e12, "app": "codex"},
                      {"url": u(2), "title": "Buy a mouse", "folder": r"C:\\Other", "used": 2e12, "app": "codex"},
                      {"url": u(3), "title": "Old router notes", "folder": r"C:\\Lab", "used": 1e12, "app": "codex"}]
        self.shortcuts = [Shortcut("a", (0x70,), Destination("chat", "codex", "Old router notes", url=u(3))),
                          Shortcut("b", (0x71,), Destination("chat", "codex", "Gone chat", url=u(9))),
                          Shortcut("c", (0x72,), Destination("chat", "claude", "Claude's", url="https://claude.ai/epitaxy/x"))]
    def rows(self, groups): return {g["name"]: [r["title"] for r in g["rows"]] for g in groups}
    def test_grouped_by_project_new_first_then_keyed(self):
        got = self.s.organise(self.codex, self.shortcuts, self.chats, ["Home Lab"])
        self.assertEqual(self.rows(got), {"Home Lab": ["New Codex chat in Home Lab", "Old router notes", "Fix the router"],
                                          "No project": ["New Codex chat", "Buy a mouse"], "Archived or deleted": ["Gone chat"]})
        self.assertEqual([g["name"] for g in got], ["Home Lab", "No project", "Archived or deleted"])
        made = got[0]["rows"][0]["make"]; self.assertEqual((made.kind, made.app, made.project), ("new", "codex", "Home Lab"))
    def test_other_apps_shortcuts_stay_out(self):
        got = self.s.organise(self.codex, self.shortcuts, self.chats, [])
        self.assertNotIn("Claude's", str(self.rows(got)))
    def test_search(self):
        got = self.s.organise(self.codex, self.shortcuts, self.chats, ["Home Lab"], "router")
        self.assertEqual(self.rows(got), {"Home Lab": ["Old router notes", "Fix the router"]})
        self.assertEqual(self.rows(self.s.organise(self.codex, [], self.chats, ["Home Lab"], "home")),
                         {"Home Lab": ["New Codex chat in Home Lab", "Fix the router", "Old router notes"]})
    def test_claude_remote_projects_share_a_group(self):
        c = self.apps.APPS["claude"]; got = self.s.organise(c, [], [], ["HomeLAB \u00b7 C:\\Docs", "HomeLAB \u00b7 server"])
        self.assertEqual(len(got[0]["rows"]), 2); self.assertEqual(got[0]["name"], "HomeLAB")
    def test_fold_keeps_new_and_keyed(self):
        rows = [{"new": True, "shortcut": None}] + [{"new": False, "shortcut": None}] * 7 + [{"new": False, "shortcut": Shortcut("a", (1,), None)}]
        shown, hidden = self.s.fold(rows, 5); self.assertEqual((len(shown), hidden), (7, 2))
        self.assertEqual(self.s.fold(rows, None), (rows, 0))
    def test_when(self):
        now = 1e9; day = 86400e3
        self.assertEqual([self.s.when(now * 1000 - d * day, now) for d in (0, 1, 3, 20, 100)], ["today", "yesterday", "3 days ago", "2 weeks ago", "3 months ago"])


if __name__ == "__main__":
    unittest.main()
