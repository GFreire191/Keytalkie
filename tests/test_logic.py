import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from cleanup import apply_corrections, clean
from keys import Matcher, describe, problem_with
import time, logging
import numpy as np, worker, audio, early
logging.disable(logging.CRITICAL)
CTRL, WIN, ALT, F8, D, ESC = 0xA2, 0x5B, 0xA4, 0x77, 0x44, 0x1B

class Keys(unittest.TestCase):
    def make(self, mode="hold", **b):
        self.ev = []
        m = Matcher(lambda k, v: self.ev.append((k, v)))
        m.configure(b or {"dictate": [CTRL, WIN], "claude": [ALT, WIN]}, mode); return m
    def test_hold_either_order(self):
        for a, b in ((CTRL, WIN), (WIN, CTRL)):
            m = self.make(); m.handle(a, 1); m.handle(b, 1); m.handle(b, 1); m.handle(a, 0); m.handle(b, 0)
            self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
    def test_other_shortcut_cancels(self):
        m = self.make(); m.handle(CTRL, 1); m.handle(WIN, 1)
        self.assertFalse(m.handle(D, 1)); self.assertEqual(self.ev[-1], ("cancel", None))
        m.handle(CTRL, 0); self.assertEqual(len(self.ev), 2)
    def test_single_key_is_hidden(self):
        m = self.make(dictate=[F8]); self.assertTrue(m.handle(F8, 1)); self.assertTrue(m.handle(F8, 1)); self.assertTrue(m.handle(F8, 0))
        self.assertFalse(m.handle(D, 1))
    def test_toggle(self):
        m = self.make("toggle", dictate=[F8])
        for _ in range(2): m.handle(F8, 1); m.handle(F8, 0); m.handle(D, 1); m.handle(D, 0)
        self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
    def test_both_long_press_stops_on_release(self):
        for combo in ([F8], [CTRL, WIN]):
            m = self.make("both", dictate=combo); [m.handle(k, 1) for k in combo]; m.began -= 1; [m.handle(k, 0) for k in combo]
            self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
    def test_both_click_keeps_listening(self):
        for combo in ([F8], [CTRL, WIN]):
            m = self.make("both", dictate=combo); [m.handle(k, d) for d in (1, 0) for k in combo]
            m.handle(D, 1); m.handle(D, 0); self.assertEqual(self.ev, [("start", "dictate")])
            [m.handle(k, d) for d in (1, 0) for k in combo]; self.assertEqual(self.ev, [("start", "dictate"), ("stop", None)])
            [m.handle(k, 1) for k in combo]; m.began -= 1; [m.handle(k, 0) for k in combo]
            self.assertEqual(self.ev[2:], [("start", "dictate"), ("stop", None)])
    def test_both_cancels(self):
        m = self.make("both"); m.handle(CTRL, 1); m.handle(WIN, 1); m.handle(D, 1); self.assertEqual(self.ev[-1], ("cancel", None))
        m = self.make("both", dictate=[F8]); m.handle(F8, 1); m.handle(F8, 0); self.assertTrue(m.handle(ESC, 1)); self.assertEqual(self.ev[-1], ("cancel", None))
    def test_escape(self):
        m = self.make("toggle", dictate=[F8]); m.handle(F8, 1); m.handle(F8, 0)
        self.assertTrue(m.handle(ESC, 1)); self.assertTrue(m.handle(ESC, 0)); self.assertEqual(self.ev[-1], ("cancel", None))
        self.assertFalse(m.handle(ESC, 1))
    def test_stale_key_dropped(self):
        m = self.make(); m.handle(D, 1); m.pressed[D] -= 1; m.is_down = lambda k: k != D
        m.handle(CTRL, 1); m.handle(WIN, 1); self.assertEqual(self.ev, [("start", "dictate")])
    def test_fast_press_kept(self):
        m = self.make(); m.is_down = lambda k: False
        m.handle(CTRL, 1); m.handle(WIN, 1); self.assertEqual(self.ev, [("start", "dictate")])
    def test_extend_to_other_binding(self):
        m = self.make(dictate=[CTRL, WIN], claude=[CTRL, WIN, ALT]); [m.handle(k, 1) for k in (CTRL, WIN, ALT)]
        self.assertEqual(self.ev, [("start", "dictate"), ("retarget", "claude")])
    def test_capture(self):
        m = self.make(); m.begin_capture(); self.assertTrue(m.handle(CTRL, 1)); m.handle(F8, 1); m.handle(CTRL, 0); m.handle(F8, 0)
        self.assertEqual(self.ev, [("captured", frozenset({CTRL, F8}))]); self.assertEqual(describe({CTRL, F8}), "Left Ctrl + F8")
    def test_bad_choices(self):
        self.assertTrue(problem_with({D})); self.assertTrue(problem_with({0xA0, D})); self.assertTrue(problem_with({ESC}))
        self.assertIsNone(problem_with({F8})); self.assertIsNone(problem_with({CTRL, D})); self.assertIsNone(problem_with({0xA3})); self.assertIsNone(problem_with({5}))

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

class Split(unittest.TestCase):
    def test_nothing_lost(self):
        a = np.random.rand(16000 * 130).astype(np.float32); p = worker.split_audio(a)
        self.assertEqual(sum(map(len, p)), len(a)); self.assertLessEqual(max(map(len, p)), worker.MAX_CHUNK_S * 16000); np.testing.assert_array_equal(np.concatenate(p), a)
class Invented(unittest.TestCase):
    def test_noise_words_dropped(self):
        for t, c in (("you", -1.0), ("Thank you.", -.64), (".", -.1), ("*throwing*", -.2), ("so", -1.54)): self.assertTrue(worker.invented(t, c), t)
    def test_real_words_kept(self):
        for t, c in (("Thank you.", -.1), ("Hold on.", -.71), ("about the", -.95), ("Obrigado.", -.2), ("Sim.", -.3)): self.assertFalse(worker.invented(t, c), t)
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
    def test_old_setting(self):
        import app, tempfile, json; app.SETTINGS = Path(tempfile.mkdtemp())/"s.json"
        for old, new in (("??", ["en", "pt"]), ("pt", ["pt"]), ("en", ["en"])):
            app.SETTINGS.write_text(json.dumps({"language": old})); self.assertEqual(app.load_settings()["languages"], new)
        app.SETTINGS.unlink(); self.assertIn("en", app.load_settings()["languages"])
class Download(unittest.TestCase):
    """Against a small local server, with interruptions and damage."""
    def setUp(self):
        import hashlib, http.server, model, tempfile, threading
        self.m = model; data = self.data = bytes(range(256)) * 20000; self.asked = asked = []; self.cut = [0]; cut = self.cut; self.bad = [False]; bad = self.bad
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(s):
                at = int((s.headers.get("Range") or "bytes=0-")[6:-1]); asked.append(at); body = data[at:]
                if bad[0]: body = b"x" * len(body)
                s.send_response(206 if at else 200); s.send_header("Content-Length", str(len(body))); s.end_headers(); s.wfile.write(body[:cut[0] or None])
            def log_message(s, *a): pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.old = (model.FOLDER, model.SOURCE, model.FILES, model.TOTAL)
        model.FOLDER = Path(tempfile.mkdtemp()); model.SOURCE = f"http://127.0.0.1:{self.srv.server_port}/"; model.FILES = {"onnx/a": (len(data), hashlib.sha256(data).hexdigest())}; model.TOTAL = len(data)
    def tearDown(self): self.srv.shutdown(); self.srv.server_close(); self.m.FOLDER, self.m.SOURCE, self.m.FILES, self.m.TOTAL = self.old
    def test_whole(self):
        seen = []; self.assertFalse(self.m.ready()); self.m.download(lambda d, t: seen.append(d)); self.assertTrue(self.m.ready()); self.assertEqual(seen[-1], len(self.data)); self.assertEqual((self.m.FOLDER/"onnx/a").read_bytes(), self.data)
    def test_cut_then_continued(self):
        self.cut[0] = 2_000_000
        with self.assertRaises(Exception): self.m.download()
        self.assertFalse(self.m.ready()); self.cut[0] = 0; self.m.download(); self.assertTrue(self.m.ready()); self.assertGreater(self.asked[-1], 0); self.assertEqual((self.m.FOLDER/"onnx/a").read_bytes(), self.data)
    def test_damage_is_refused(self):
        self.bad[0] = True
        with self.assertRaises(OSError): self.m.download()
        self.assertFalse(self.m.ready()); self.bad[0] = False; self.m.download(); self.assertTrue(self.m.ready())
    def test_stop(self):
        import threading; e = threading.Event(); e.set()
        with self.assertRaises(self.m.Stopped): self.m.download(stop=e)
class HeadStartTest(unittest.TestCase):
    class Rec:
        def __init__(self): self.blocks = []; self.last_loud_frame = 0; self.t = 0
        def say(self, seconds): self.blocks.append(np.full((int(seconds*48000), 1), .1, np.float32)); self.last_loud_frame = sum(map(len, self.blocks)); self.t = time.monotonic()
        def hush(self, seconds): self.blocks.append(np.zeros((int(seconds*48000), 1), np.float32))
        def quiet_for(self): return time.monotonic() - self.t
        def snapshot(self, f=0): return sum(map(len, self.blocks)), audio.cut(list(self.blocks), f)
    def run_it(self, steps, fail=False):
        r = self.Rec(); self.calls = []
        def write(x):
            if fail and not self.calls: self.calls.append(0); raise RuntimeError("busy")
            self.calls.append(len(x)/16000); return f"[{len(x)/16000:.0f}s]"
        r.say(1); h = early.HeadStart(r, write)
        for s in steps: s(r)
        return h.finish(r.last_loud_frame, r.blocks), h
    def test_ready_when_nothing_follows(self):
        t, h = self.run_it([lambda r: r.hush(.3), lambda r: time.sleep(.4)]); self.assertTrue(h.reused); self.assertEqual(t, "[1s]"); self.assertEqual(len(self.calls), 1)
    def test_later_words_are_not_lost(self):
        t, h = self.run_it([lambda r: r.hush(.3), lambda r: time.sleep(.4), lambda r: r.say(2)]); self.assertFalse(h.reused); self.assertEqual(t, "[3s]")
    def test_long_speech_is_settled_once(self):
        t, h = self.run_it([lambda r: r.say(13), lambda r: r.hush(.5), lambda r: time.sleep(.9), lambda r: r.say(4)]); self.assertEqual(t, "[14s] [4s]")
    def test_failure_falls_back(self):
        t, h = self.run_it([lambda r: r.hush(.3), lambda r: time.sleep(.4)], fail=True); self.assertEqual(t, "[1s]")
    def test_cut_is_exact(self):
        b = [np.random.rand(480, 1).astype(np.float32) for _ in range(100)]; np.testing.assert_array_equal(audio.cut(b, 1000), audio.to_16k(np.concatenate(b)[1000:]))
class Shortcuts(unittest.TestCase):
    def matcher(self, mode, **b):
        self.ev = []; m = Matcher(lambda k, v: self.ev.append((k, v))); m.configure(b, mode); return m
    def test_fifty_shortcuts(self):
        combos = {f"s{i}": [CTRL, 0x70 + i] for i in range(24)} | {f"a{i}": [ALT, CTRL, 0x41 + i] for i in range(26)}
        m = self.matcher("hold", **combos)
        for n, c in combos.items():
            self.ev.clear(); [m.handle(k, 1) for k in c]; [m.handle(k, 0) for k in c]
            self.assertEqual(self.ev, [("start", n), ("stop", None)], n)
    def test_key_and_bigger_combo_in_every_mode(self):
        for mode in ("hold", "toggle", "both"):
            m = self.matcher(mode, one=[F8], two=[F8, D]); m.handle(F8, 1); m.handle(D, 1)
            self.assertEqual(self.ev, [("start", "one"), ("retarget", "two")], mode)
    def test_unset_never_fires(self):
        m = self.matcher("hold", a=[], b=[F8]); m.handle(D, 1); m.handle(D, 0); self.assertEqual(self.ev, [])
    def test_old_settings_are_kept(self):
        import app, tempfile, json; app.SETTINGS = Path(tempfile.mkdtemp())/"s.json"
        app.SETTINGS.write_text(json.dumps({"dictate": [5], "claude": [163], "chosen": [6], "chosen_session": {"url": "u", "title": "T"}, "mode": "both"}))
        for _ in range(2):
            s = app.load_settings(); t = s["targets"]; self.assertEqual((s["dictate"], s["claude"], len(t), t[0]["kind"], t[0]["keys"], t[0]["title"], t[0]["url"]), ([5], [163], 1, "session", [6], "T", "u")); self.assertNotIn("chosen", s)
        self.assertEqual(app.DEFAULTS["targets"], [])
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
            self.codex.open_new({"where": "chat"}); self.codex.open_new({"where": "project", "project": "Home Lab"})
            self.assertEqual(opened, ["codex://threads/new", "codex://threads/new?path=C%3A%5CLab%20Folder"])
            self.assertTrue(self.codex.open_new({"where": "project", "project": "Gone"}))
        finally: os.startfile, win.press, _ = was
    def test_claude_reopens_only_saved_sessions(self):
        c = self.apps.APPS["claude"]
        self.assertTrue(c.can_reopen({"url": "https://claude.ai/epitaxy/local_1234abcd"}))
        self.assertFalse(c.can_reopen({"url": "https://claude.ai/epitaxy"}))
    def test_every_app_has_a_key_setting(self):
        import app, tempfile, json; app.SETTINGS = Path(tempfile.mkdtemp())/"s.json"; app.SETTINGS.write_text(json.dumps({"claude": [163]}))
        s = app.load_settings(); self.assertEqual((s["claude"], s["codex"], s["cursor"]), ([163], [], []))
        self.assertTrue(all(k in app.DEFAULTS for k in self.apps.APPS))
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
unittest.main()
