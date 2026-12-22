"""The Settings window. Changes are saved as you make them."""
import logging
import sys
import threading
import time
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import ttk

import apps
import audio
import keys
import languages
from choosing import KeyChooser, short
from destinations import Destination
from settings import Shortcut

HERE = Path(__file__).resolve().parent
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP = "Keytalkie"
BOLD = ("Segoe UI Semibold", 9)
GREY = "#666"
log = logging.getLogger("keytalkie")


GONE = "Archived or deleted"
SAVED = "Your shortcuts"  # where saved ones wait while the chat lists load
NEW = "new"  # stands for the id of a shortcut that isn't saved until it has keys
SHOW = 5  # chats listed per project before "Show more"


def when(ms, now=None):
    """How long ago, in a few words."""
    if not ms:
        return ""
    days = int(((now or time.time()) - ms / 1000) // 86400)
    if days < 1:
        return "today"
    if days < 2:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    return f"{days // 7} weeks ago" if days < 60 else f"{days // 30} months ago"


def organise(app, shortcuts, sessions, projects, query="", gone=GONE):
    """One app's part of the Shortcuts list, grouped by project.

    Returns [{"name", "rows"}]. Each row is {"title", "note", "new", "shortcut", "make"}: the shortcut
    it has, if any, and the destination for making one. New-chat rows come first in each project, then
    the chats that have keys, then the rest, most recent first.
    """
    mine = [s for s in shortcuts if s.destination.app == app.key]
    by_url = {s.destination.url: s for s in mine if s.destination.kind == "chat"}
    by_new = {(s.destination.where, s.destination.project): s for s in mine if s.destination.kind == "new"}
    groups = {}

    def put(name, row, used=0):
        group = groups.setdefault(name, {"name": name, "rows": [], "used": 0})
        group["rows"].append(row)
        group["used"] = max(group["used"], used)

    offered = set()
    for to, note in app.new_choices(projects):
        offered.add((to.where, to.project))
        put(app.new_group(to), {"title": to.title, "note": note, "new": True,
                                "shortcut": by_new.get((to.where, to.project)), "make": to})
    for key, s in by_new.items():
        if key not in offered:
            put(app.new_group(s.destination), {"title": s.destination.title, "note": "", "new": True,
                                               "shortcut": s, "make": None})
    names = app.group_names(sessions)
    for s in sessions:
        put(names[s["url"]], {"title": s["title"], "note": when(s["used"]), "new": False,
                              "shortcut": by_url.get(s["url"]),
                              "make": Destination("chat", app.key, s["title"], url=s["url"])},
            s["used"])
    known = {s["url"] for s in sessions}
    for url, s in by_url.items():
        if url not in known:
            put(gone, {"title": s.destination.title, "note": "", "new": False, "shortcut": s, "make": None})

    words = query.lower().split()
    result = []
    for g in groups.values():
        rows = [r for r in g["rows"] if all(w in f"{g['name']} {r['title']}".lower() for w in words)]
        rows.sort(key=lambda r: (not r["new"], not (r["shortcut"] and r["shortcut"].keys)))  # stable: keeps recency
        if rows:
            result.append({**g, "rows": rows})
    result.sort(key=lambda g: (g["name"] in (GONE, SAVED), g["name"] == apps.NO_PROJECT, -g["used"], g["name"].lower()))
    return [{"name": g["name"], "rows": g["rows"]} for g in result]


def fold(rows, limit):
    """The rows to list, and how many more are hidden: new-chat rows and ones with keys always show."""
    if limit is None:
        return rows, 0
    always = [r for r in rows if r["new"] or r["shortcut"]]
    rest = [r for r in rows if not (r["new"] or r["shortcut"])]
    return always + rest[:limit], max(0, len(rest) - limit)


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            python = Path(sys.executable).with_name("pythonw.exe")
            winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, f'"{python}" "{HERE / "app.py"}" --quiet')
        else:
            try:
                winreg.DeleteValue(k, APP)
            except FileNotFoundError:
                pass


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, APP)[0])
    except OSError:
        return False


class SettingsWindow:
    def __init__(self, app):
        self.app = app
        self.settings = app.settings
        self.chooser = KeyChooser(app.settings, app.listen_for_keys)
        self.sessions, self.projects, self.loaded = [], {}, False
        self.open, self.more = {"claude"}, set()  # apps unfolded, and projects showing all their chats
        self.key_labels, self.buttons = {}, {}
        w = self.window = tk.Toplevel(app.root)
        w.title(APP)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<FocusOut>", self._left)
        self.tabs = ttk.Notebook(w, padding=8)
        self.tabs.grid()
        self._shortcuts(self._tab("Shortcuts"))
        self._speech(self._tab("Speech"))
        self._general(self._tab("General"))
        w.update_idletasks()
        w.geometry(f"+{(w.winfo_screenwidth() - w.winfo_width()) // 2}"
                   f"+{max(0, (w.winfo_screenheight() - w.winfo_height()) // 3)}")
        w.lift()
        w.focus_force()
        threading.Thread(target=self._load_sessions, daemon=True).start()

    def _tab(self, name):
        frame = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(frame, text=f"  {name}  ")
        return frame

    @staticmethod
    def _heading(parent, text, first=False):
        ttk.Label(parent, text=text, font=("Segoe UI Semibold", 11)).pack(anchor="w", pady=(0 if first else 14, 4))

    # --- Shortcuts tab ------------------------------------------------------
    def _shortcuts(self, f):
        self._heading(f, "Shortcuts", first=True)
        top = ttk.Frame(f)
        top.pack(fill="x")
        top.columnconfigure(0, weight=1)
        ttk.Label(top, text="Type where my cursor is, in any app").grid(row=0, column=0, sticky="w", pady=3)
        self._key_cells(top, 0, "dictate")

        ttk.Style(self.window).configure("Fold.TButton", font=("Segoe UI Symbol", 9), padding=(0, 2))
        self._heading(f, "Chat apps")
        line = ttk.Frame(f)
        line.pack(fill="x", pady=(0, 6))
        ttk.Label(line, text="Find").pack(side="left")
        self.query = tk.StringVar()
        ttk.Entry(line, textvariable=self.query, width=40).pack(side="left", padx=6)
        self.query.trace_add("write", lambda *_: self.show_targets())
        ttk.Button(line, text="Give the chat showing a key", command=self.add_showing).pack(side="right")
        box = tk.Frame(f, highlightthickness=1, highlightbackground="#bbb")
        box.pack(fill="x")
        self.canvas = tk.Canvas(box, width=660, height=330, highlightthickness=0)
        bar = ttk.Scrollbar(box, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.list = ttk.Frame(self.canvas, padding=(8, 4))
        inner = self.canvas.create_window(0, 0, window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(inner, width=e.width))
        self.window.bind("<MouseWheel>", self._wheel)
        self.message = ttk.Label(f, text=self.settings.problem or "", foreground="#b3261e", wraplength=660)
        self.message.pack(anchor="w", pady=(6, 0))

        self._heading(f, "How they work")
        self.mode = tk.StringVar(value=self.settings.mode)
        for value, text in (("hold", "Hold the keys while I speak"), ("toggle", "Press once to start, again to stop"),
                            ("both", "Both: hold for a quick one, or click to start and stop")):
            ttk.Radiobutton(f, text=text, value=value, variable=self.mode,
                            command=lambda: self.save(mode=self.mode.get())).pack(anchor="w")
        self.show_targets()

    def _wheel(self, event):
        if self.list.winfo_height() > self.canvas.winfo_height() and self.tabs.index("current") == 0:
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _key_cells(self, parent, row, name, column=1):
        self.key_labels[name] = ttk.Label(parent, font=BOLD)
        self.key_labels[name].grid(row=row, column=column, sticky="w", padx=8)
        self.buttons[name] = ttk.Button(parent, width=8)
        self.buttons[name].grid(row=row, column=column + 1, sticky="e")
        self._set_key_cells(name)

    def _set_key_cells(self, name):
        waiting = name == self._waiting()
        self.key_labels[name].config(
            text="Press the keys you want…" if waiting else keys.describe(self.settings.shortcut(name).keys))
        self.buttons[name].config(text="Cancel" if waiting else "Change",
                                  command=self.stop_capture if waiting else lambda: self.capture(name))

    def toggle(self, app_key):
        self.open ^= {app_key}
        self.show_targets()

    def show_targets(self):
        """Rebuild the list: one section per app, folded or open, its projects and chats inside."""
        where = self.canvas.yview()[0]
        for child in self.list.winfo_children():
            child.destroy()
        query = self.query.get().strip()
        shortcuts = list(self.settings.shortcuts)
        if self._waiting() == NEW:
            shortcuts.append(Shortcut(NEW, (), self.chooser.choosing))
        for n, app in enumerate(apps.APPS.values()):
            groups = organise(app, shortcuts, [s for s in self.sessions if s["app"] == app.key],
                              self.projects.get(app.key, []), query, gone=GONE if self.loaded else SAVED)
            if query and not groups:
                continue
            is_open = bool(query) or app.key in self.open
            if n:
                ttk.Separator(self.list).pack(fill="x", pady=4)
            head = ttk.Frame(self.list)
            head.pack(fill="x")
            head.columnconfigure(2, weight=1)
            fold_button = ttk.Button(head, text="\u25bc" if is_open else "\u25b6", width=3, style="Fold.TButton",
                                     command=lambda k=app.key: self.toggle(k))
            fold_button.grid(row=0, column=0, padx=(0, 6), pady=4)
            name = ttk.Label(head, text=app.name, font=("Segoe UI Semibold", 11), cursor="hand2")
            name.grid(row=0, column=1, sticky="w")
            mine = [s for s in shortcuts if s.destination.app == app.key and s.destination.kind != "showing" and s.keys]
            summary = ttk.Label(head, foreground=GREY, cursor="hand2",
                                text=f"  {len(mine)} shortcut{'' if len(mine) == 1 else 's'}")
            summary.grid(row=0, column=2, sticky="w")
            for label in (name, summary):
                label.bind("<Button-1>", lambda _e, k=app.key: self.toggle(k))
            ttk.Label(head, text=f"The {app.noun} showing:", foreground=GREY).grid(row=0, column=3, sticky="e")
            self._key_cells(head, 0, app.key, column=4)
            if is_open:
                self._app_body(app, groups, query)
        self.list.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(where)

    def _app_body(self, app, groups, query):
        body = ttk.Frame(self.list, padding=(34, 0, 0, 6))
        body.pack(fill="x")
        body.columnconfigure(0, weight=1)
        row = 0
        if not app.keys_per_chat and not query:
            ttk.Label(body, foreground=GREY, wraplength=560, text=(
                f"{app.name} doesn't let other apps open a chosen {app.noun}, so its {app.noun}s can't each have "
                f"a key. The key above types into whichever {app.noun} is showing.")).grid(
                row=row, column=0, columnspan=5, sticky="w", pady=(2, 4))
            row += 1
        if not groups:
            text = (f"Nothing from {app.name} found on this PC." if self.loaded
                    else f"Looking for your {app.name} {app.noun}s…")
            ttk.Label(body, text=text, foreground=GREY).grid(row=row, column=0, sticky="w", pady=4)
            return
        for group in groups:
            ttk.Label(body, text=group["name"], font=("Segoe UI Semibold", 9), foreground="#444").grid(
                row=row, column=0, columnspan=5, sticky="w", pady=(8, 1))
            row += 1
            folded = (app.key, group["name"])
            shown, hidden = fold(group["rows"], SHOW if folded not in self.more and not query else None)
            for r in shown:
                self._row(body, row, r)
                row += 1
            if hidden:
                ttk.Button(body, text=f"Show {hidden} more", style="Toolbutton",
                           command=lambda k=folded: (self.more.add(k), self.show_targets())).grid(
                    row=row, column=0, sticky="w")
                row += 1

    def _row(self, body, row, r):
        shortcut = r["shortcut"]
        title = ("+ " if r["new"] else "") + short(r["title"], 52)
        ttk.Label(body, text=title, foreground="#1b6e3a" if r["new"] else "").grid(row=row, column=0, sticky="w", pady=1)
        ttk.Label(body, text=r["note"], foreground=GREY, font=("Segoe UI", 8)).grid(row=row, column=1, sticky="e", padx=6)
        if shortcut:
            self._key_cells(body, row, shortcut.id, column=2)
            if shortcut.id != NEW:
                ttk.Button(body, text="Remove", width=8, command=lambda i=shortcut.id: self.remove(i)).grid(
                    row=row, column=4, padx=(4, 0))
        elif r["make"]:
            ttk.Button(body, text="Give it a key", command=lambda m=r["make"]: self.capture(m)).grid(
                row=row, column=2, columnspan=3, sticky="e")

    def _load_sessions(self):
        try:
            import comtypes
            comtypes.CoInitializeEx(0)
            found = apps.all_sessions()
        except Exception:
            log.exception("listing sessions")
            found = []
        projects = {}
        for app in apps.APPS.values():
            try:
                projects[app.key] = app.projects()
            except Exception:
                log.exception("reading %s's projects", app.name)
        self.app.on_ui(self._got_sessions, found, projects)

    def _got_sessions(self, found, projects):
        if not self.window.winfo_exists():
            return
        self.sessions, self.projects, self.loaded = found, projects, True
        self.settings.rename({s["url"]: s["title"] for s in found})
        self.show_targets()

    def remove(self, id_):
        self.stop_capture()
        self.settings.remove(id_)
        self.show_targets()

    def add_showing(self):
        def look():
            try:
                import comtypes
                comtypes.CoInitializeEx(0)
                app, session = apps.showing_now()
            except Exception:
                log.exception("reading the session showing")
                app, session = None, None
            self.app.on_ui(done, app, session)

        def done(app, session):
            if not self.window.winfo_exists():
                return
            if not app or not app.can_reopen(session):
                self.message.config(text=(
                    f"{app.name} doesn't let other apps open a chosen {app.noun}. Use its key for the {app.noun} showing."
                    if app and not app.keys_per_chat else
                    "Open the chat or session you want in Claude or Codex, then click this again."))
                return
            chat = Destination("chat", app.key, session["title"], url=session["url"])
            have = self.settings.going_to(chat)
            self.open.add(app.key)
            self.query.set("")  # or the row could be hidden
            if have and have.keys:
                self.message.config(text=f"“{short(session['title'], 50)}” already has {keys.describe(have.keys)}.")
                self.show_targets()
            else:
                self.capture(chat)
        threading.Thread(target=look, daemon=True).start()

    # --- choosing keys ------------------------------------------------------
    def capture(self, what):
        """Wait for the keys of a shortcut, given its id, or of a new one, given its Destination."""
        before = self._waiting()
        self.chooser.begin(what)
        self.message.config(text="")
        self.show_keys(before, self._waiting())
        self._reveal(self.key_labels[self._waiting()])
        self._left()

    def stop_capture(self):
        name = self._waiting()
        if name:
            self.chooser.cancel()
            self.message.config(text="")
            self.show_keys(name)

    def captured(self, combo):
        name = self._waiting()
        if not name:  # pressed just before it was cancelled
            return
        problem = self.chooser.captured(combo)
        self.message.config(text=problem or "")
        if not problem:
            self.show_keys(name)

    def _waiting(self):
        """The name in key_labels of the shortcut waiting for its keys, or None."""
        return NEW if isinstance(self.chooser.choosing, Destination) else self.chooser.choosing

    def show_keys(self, *names):
        """Bring these up to date. The list is only rebuilt when a row comes or goes, as that is slow."""
        names = [n for n in names if n]
        if all(n != NEW and n in self.key_labels and self.key_labels[n].winfo_exists() for n in names):
            for name in names:
                self._set_key_cells(name)
        else:
            self._set_key_cells("dictate")
            self.show_targets()

    def _left(self, _event=None):
        """Keys are hidden from other apps while choosing, so stop if you go to another one."""
        if self.chooser.choosing is not None:
            self.window.after(50, lambda: self._in_front() or self.stop_capture())

    def _in_front(self):
        return str(self.window.tk.call("focus")).startswith(str(self.window))

    def _reveal(self, label):
        """Scroll the list so that this can be seen."""
        if not str(label).startswith(str(self.list)):
            return
        self.window.update_idletasks()
        top, height = label.winfo_rooty() - self.list.winfo_rooty(), self.list.winfo_height()
        first, last = (part * height for part in self.canvas.yview())
        if top < first or top + label.winfo_height() > last:
            self.canvas.yview_moveto(max(0, top - self.canvas.winfo_height() / 2) / height)

    # --- Speech tab ---------------------------------------------------------
    def _speech(self, f):
        s = self.settings
        self._heading(f, "Microphone", first=True)
        default = "Windows default"
        try:
            names = audio.microphones()
        except Exception:
            log.exception("listing microphones")
            names = []
        self.mic = ttk.Combobox(f, values=[default, *names], state="readonly", width=58)
        self.mic.set(s.mic or default)
        self.mic.bind("<<ComboboxSelected>>", lambda _e: self.save(
            mic=None if self.mic.get() == default else self.mic.get()))
        self.mic.pack(anchor="w")

        self._heading(f, "Languages I speak")
        line = ttk.Frame(f)
        line.pack(fill="x")
        self.spoken = ttk.Label(line, font=BOLD, wraplength=480)
        self.spoken.pack(side="left")
        ttk.Button(line, text="Change…", command=lambda: ChooseLanguages(self)).pack(side="right")
        self.show_languages()
        ttk.Label(f, foreground=GREY, text=(
            "With more than one, it picks the language each time you dictate.")).pack(anchor="w", pady=(2, 0))

        self._heading(f, "Text")
        self._check(f, 'Remove "um", "uh" and repeated words', "remove_fillers")
        ttk.Label(f, text="Corrections, one per line:  what it hears = what you want").pack(anchor="w", pady=(8, 2))
        self.fixes = tk.Text(f, width=72, height=6, font=("Segoe UI", 9), relief="solid", borderwidth=1)
        self.fixes.insert("1.0", "\n".join(f"{a} = {b}" for a, b in s.corrections.items()))
        self.fixes.bind("<FocusOut>", lambda _e: self.save_fixes())
        self.fixes.pack(anchor="w")

        self._heading(f, "Try it")
        tk.Text(f, width=62, height=4, font=("Segoe UI", 10), wrap="word", relief="solid", borderwidth=1).pack(anchor="w")
        ttk.Label(f, text="Click in the box, then use your first shortcut. Press Esc to cancel a dictation.",
                  foreground=GREY).pack(anchor="w", pady=(4, 0))

    def show_languages(self):
        self.spoken.config(text=languages.describe(self.settings.languages))

    def _check(self, parent, text, key):
        var = tk.BooleanVar(value=getattr(self.settings, key))
        ttk.Checkbutton(parent, text=text, variable=var,
                        command=lambda: self.save(**{key: var.get()})).pack(anchor="w")
        setattr(self, key, var)

    def save_fixes(self):
        pairs = (line.split("=", 1) for line in self.fixes.get("1.0", "end").splitlines() if "=" in line)
        fixes = {a.strip(): b.strip() for a, b in pairs if a.strip()}
        if fixes != self.settings.corrections:
            self.save(corrections=fixes)

    # --- General tab --------------------------------------------------------
    def _general(self, f):
        self._heading(f, "Chat apps", first=True)
        self._check(f, "Send as soon as I finish speaking", "auto_send")
        ttk.Label(f, text="New chats and sessions always wait for you to send the first message.",
                  foreground=GREY).pack(anchor="w")
        self._heading(f, "Computer")
        self.startup = tk.BooleanVar(value=autostart_enabled())
        ttk.Checkbutton(f, text="Start with Windows", variable=self.startup,
                        command=lambda: set_autostart(self.startup.get())).pack(anchor="w")
        line = ttk.Frame(f)
        line.pack(anchor="w", pady=(6, 0))
        ttk.Label(line, text="Free the memory after").pack(side="left")
        self.idle = ttk.Combobox(line, values=["1", "5", "15", "30", "60"], state="readonly", width=4)
        self.idle.set(str(self.settings.idle_minutes))
        self.idle.bind("<<ComboboxSelected>>", lambda _e: self.save(idle_minutes=int(self.idle.get())))
        self.idle.pack(side="left", padx=6)
        ttk.Label(line, text="minutes without dictating").pack(side="left")

    # --- shared -------------------------------------------------------------
    def save(self, **changes):
        self.settings.change(**changes)

    def close(self):
        self.stop_capture()
        self.save_fixes()
        self.window.destroy()


class Dialog:
    def __init__(self, parent, title):
        self.parent = parent
        parent.stop_capture()
        w = self.window = tk.Toplevel(parent.window)
        w.title(title)
        w.transient(parent.window)
        w.resizable(False, False)
        w.bind("<Escape>", lambda _e: w.destroy())
        self.body = ttk.Frame(w, padding=16)
        self.body.grid()
        self.build(self.body)
        w.geometry(f"+{parent.window.winfo_rootx() + 60}+{parent.window.winfo_rooty() + 60}")
        w.grab_set()
        w.focus_force()


class ChooseLanguages(Dialog):
    def __init__(self, parent):
        self.chosen = set(parent.settings.languages)
        self.codes = []
        super().__init__(parent, "Languages I speak")

    def build(self, f):
        ttk.Label(f, text="Click each language you want to dictate in.").pack(anchor="w")
        self.query = tk.StringVar()
        ttk.Entry(f, textvariable=self.query, width=44).pack(fill="x", pady=8)
        self.query.trace_add("write", lambda *_: self.fill())
        area = ttk.Frame(f)
        area.pack()
        self.listbox = tk.Listbox(area, width=46, height=14, selectmode="multiple", font=("Segoe UI", 9),
                                  activestyle="none", exportselection=False)
        bar = ttk.Scrollbar(area, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=bar.set)
        self.listbox.pack(side="left")
        bar.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self.pick())
        self.note = ttk.Label(f, foreground=GREY, wraplength=330)
        self.note.pack(anchor="w", pady=(6, 0))
        ttk.Button(f, text="Done", command=self.done).pack(anchor="e", pady=(10, 0))
        self.fill()

    def fill(self):
        """The languages matching the search, chosen ones first."""
        query = self.query.get().lower().strip()
        self.codes = sorted((c for c, name in languages.NAMES.items() if query in name.lower()),
                            key=lambda c: (c not in self.chosen, languages.NAMES[c]))
        self.listbox.delete(0, "end")
        for i, code in enumerate(self.codes):
            self.listbox.insert("end", languages.NAMES[code])
            if code in self.chosen:
                self.listbox.selection_set(i)
        self.show()

    def pick(self):
        shown = {self.codes[i] for i in self.listbox.curselection()}
        self.chosen = (self.chosen - set(self.codes)) | shown
        self.show()

    def show(self):
        self.note.config(text=languages.describe(self.chosen) if self.chosen else "Choose at least one.")

    def done(self):
        if self.chosen:
            self.window.destroy()
            self.parent.save(languages=sorted(self.chosen))
            self.parent.show_languages()
