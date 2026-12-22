import unittest

import source  # noqa: F401  (finds the app's code)


class ShortcutList(unittest.TestCase):
    def setUp(self):
        import apps, settings; self.apps, self.s = apps, settings
        self.codex = apps.Codex(); self.codex._roots = lambda: {"Home Lab": r"C:\\Lab"}
        u = lambda n: f"codex://threads/{n:036d}"
        self.chats = [{"url": u(1), "title": "Fix the router", "folder": r"C:\\Lab\\net", "used": 3e12, "app": "codex"},
                      {"url": u(2), "title": "Buy a mouse", "folder": r"C:\\Other", "used": 2e12, "app": "codex"},
                      {"url": u(3), "title": "Old router notes", "folder": r"C:\\Lab", "used": 1e12, "app": "codex"}]
        self.targets = [{"id": "a", "app": "codex", "kind": "session", "url": u(3), "title": "Old router notes", "keys": [0x70]},
                        {"id": "b", "app": "codex", "kind": "session", "url": u(9), "title": "Gone chat", "keys": [0x71]},
                        {"id": "c", "kind": "session", "url": "https://claude.ai/epitaxy/x", "title": "Claude's", "keys": [0x72]}]
    def rows(self, groups): return {g["name"]: [r["title"] for r in g["rows"]] for g in groups}
    def test_grouped_by_project_new_first_then_keyed(self):
        got = self.s.organise(self.codex, self.targets, self.chats, ["Home Lab"])
        self.assertEqual(self.rows(got), {"Home Lab": ["New Codex chat in Home Lab", "Old router notes", "Fix the router"],
                                          "No project": ["New Codex chat", "Buy a mouse"], "Archived or deleted": ["Gone chat"]})
        self.assertEqual([g["name"] for g in got], ["Home Lab", "No project", "Archived or deleted"])
        made = got[0]["rows"][0]["make"]; self.assertEqual((made["kind"], made["app"], made["project"]), ("new", "codex", "Home Lab"))
    def test_other_apps_shortcuts_stay_out(self):
        got = self.s.organise(self.codex, self.targets, self.chats, [])
        self.assertNotIn("Claude's", str(self.rows(got)))
    def test_search(self):
        got = self.s.organise(self.codex, self.targets, self.chats, ["Home Lab"], "router")
        self.assertEqual(self.rows(got), {"Home Lab": ["Old router notes", "Fix the router"]})
        self.assertEqual(self.rows(self.s.organise(self.codex, [], self.chats, ["Home Lab"], "home")),
                         {"Home Lab": ["New Codex chat in Home Lab", "Fix the router", "Old router notes"]})
    def test_claude_remote_projects_share_a_group(self):
        c = self.apps.APPS["claude"]; got = self.s.organise(c, [], [], ["HomeLAB \u00b7 C:\\Docs", "HomeLAB \u00b7 server"])
        self.assertEqual(len(got[0]["rows"]), 2); self.assertEqual(got[0]["name"], "HomeLAB")
    def test_fold_keeps_new_and_keyed(self):
        rows = [{"new": True, "target": None}] + [{"new": False, "target": None}] * 7 + [{"new": False, "target": {"keys": [1]}}]
        shown, hidden = self.s.fold(rows, 5); self.assertEqual((len(shown), hidden), (7, 2))
        self.assertEqual(self.s.fold(rows, None), (rows, 0))
    def test_when(self):
        now = 1e9; day = 86400e3
        self.assertEqual([self.s.when(now * 1000 - d * day, now) for d in (0, 1, 3, 20, 100)], ["today", "yesterday", "3 days ago", "2 weeks ago", "3 months ago"])


if __name__ == "__main__":
    unittest.main()
