"""The Settings window. Changes are saved as you make them."""
import logging
import os
import sys
import threading
import tkinter as tk
import uuid
import winreg
from pathlib import Path
from tkinter import ttk

import apps
import audio
import keys
import languages

HERE = Path(__file__).resolve().parent
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP = "Keytalkie"
BOLD = ("Segoe UI Semibold", 9)
GREY = "#666"
FIXED = (("dictate", "Type where my cursor is"),
         *((a.key, f"Type into the {a.name} {a.noun} showing") for a in apps.APPS.values()))
log = logging.getLogger("keytalkie")


def short(text, limit):
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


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
        self.capturing = None
        self.sessions = []
        self.key_labels, self.buttons = {}, {}
        w = self.window = tk.Toplevel(app.root)
        w.title(APP)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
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
        fixed = ttk.Frame(f)
        fixed.pack(fill="x")
        fixed.columnconfigure(0, weight=1)
        for row, (name, text) in enumerate(FIXED):
            ttk.Label(fixed, text=text).grid(row=row, column=0, sticky="w", pady=3)
            self._key_cells(fixed, row, name)

        self._heading(f, "Your chat shortcuts")
        box = tk.Frame(f, highlightthickness=1, highlightbackground="#bbb")
        box.pack(fill="x")
        self.canvas = tk.Canvas(box, width=600, height=170, highlightthickness=0)
        bar = ttk.Scrollbar(box, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.list = ttk.Frame(self.canvas, padding=(10, 6))
        self.list.columnconfigure(0, weight=1)
        inner = self.canvas.create_window(0, 0, window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(inner, width=e.width))
        self.window.bind("<MouseWheel>", self._wheel)

        line = ttk.Frame(f)
        line.pack(fill="x", pady=(8, 0))
        ttk.Button(line, text="Add chats and sessions…", command=lambda: AddSessions(self)).pack(side="left")
        ttk.Button(line, text="Add shortcuts that start something new…",
                   command=lambda: AddNew(self)).pack(side="left", padx=8)
        self.message = ttk.Label(f, text="", foreground="#b3261e", wraplength=600)
        self.message.pack(anchor="w", pady=(8, 0))
        self._heading(f, "How they work")
        self.mode = tk.StringVar(value=self.app.settings["mode"])
        for value, text in (("hold", "Hold the keys while I speak"), ("toggle", "Press once to start, again to stop"),
                            ("both", "Both: hold for a quick one, or click to start and stop")):
            ttk.Radiobutton(f, text=text, value=value, variable=self.mode,
                            command=lambda: self.save(mode=self.mode.get())).pack(anchor="w")
        self.show_targets()

    def _wheel(self, event):
        if self.list.winfo_height() > self.canvas.winfo_height() and self.tabs.index("current") == 0:
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _key_cells(self, parent, row, name):
        self.key_labels[name] = ttk.Label(parent, text=keys.describe(self.combo(name)), width=25, font=BOLD)
        self.key_labels[name].grid(row=row, column=1, sticky="w", padx=8)
        self.buttons[name] = ttk.Button(parent, text="Change", width=8, command=lambda: self.capture(name))
        self.buttons[name].grid(row=row, column=2, sticky="e")

    def show_targets(self):
        for child in self.list.winfo_children():
            child.destroy()
        targets = self.app.settings["targets"]
        if not targets:
            ttk.Label(self.list, foreground=GREY, wraplength=540, text=(
                "None yet. Give any Claude session or Codex chat its own key, or make a key "
                "that starts a new one in one of your projects.")).grid(sticky="w", pady=8)
        for row, t in enumerate(targets):
            cell = ttk.Frame(self.list)
            cell.grid(row=row, column=0, sticky="w", pady=3)
            ttk.Label(cell, text=short(t["title"], 42)).pack(anchor="w")
            ttk.Label(cell, text=self._detail(t), foreground=GREY, font=("Segoe UI", 8)).pack(anchor="w")
            self._key_cells(self.list, row, t["id"])
            ttk.Button(self.list, text="Remove", width=8, command=lambda i=t["id"]: self.remove(i)).grid(
                row=row, column=3, padx=(4, 0))

    def _detail(self, target):
        app = apps.get(target.get("app"))
        if target["kind"] == "new":
            return f"{app.name}: starts something new"
        kind = f"{app.name} {app.noun}"
        known = next((s for s in self.sessions if s["url"] == target["url"]), None)
        if known:
            return short(f"{kind} in {os.path.basename(known['folder'])}", 52) if known["folder"] else kind
        mine = any(s["app"] == app.key for s in self.sessions)
        return f"{kind}, archived or deleted" if mine else kind

    def _load_sessions(self):
        try:
            found = apps.all_sessions()
        except Exception:
            log.exception("listing sessions")
            found = []
        self.app.on_ui(self._got_sessions, found)

    def _got_sessions(self, found):
        if not self.window.winfo_exists():
            return
        self.sessions = found
        titles = {s["url"]: s["title"] for s in found}
        fresh = [{**t, "title": titles.get(t.get("url"), t["title"])} for t in self.app.settings["targets"]]
        if fresh != self.app.settings["targets"]:  # a session was renamed
            self.save(targets=fresh)
        if not self.capturing:
            self.show_targets()

    def add(self, new):
        """Add shortcuts; with a single one, go straight to choosing its keys."""
        new = [{"id": uuid.uuid4().hex[:8], "keys": [], **t} for t in new]
        self.stop_capture()
        self.save(targets=[*self.app.settings["targets"], *new])
        self.show_targets()
        self.window.update_idletasks()
        self.canvas.yview_moveto(1)
        self.window.lift()
        self.window.focus_force()
        if len(new) == 1:
            self.capture(new[0]["id"])
        elif new:
            self.message.config(text="Now click Change next to each one to give it a shortcut.")

    def remove(self, target_id):
        self.stop_capture()
        self.save(targets=[t for t in self.app.settings["targets"] if t["id"] != target_id])
        self.show_targets()

    # --- choosing keys ------------------------------------------------------
    def combo(self, name):
        return self.app.bindings().get(name, [])

    def set_combo(self, name, combo):
        if name in dict(FIXED):
            self.save(**{name: combo})
        else:
            self.save(targets=[{**t, "keys": combo} if t["id"] == name else t for t in self.app.settings["targets"]])

    def title_of(self, name):
        return dict(FIXED).get(name) or next(t["title"] for t in self.app.settings["targets"] if t["id"] == name)

    def capture(self, name):
        if self.capturing == name:
            return self.stop_capture()
        self.stop_capture()
        self.capturing = name
        self.message.config(text="")
        self.key_labels[name].config(text="Press the keys you want…")
        self.buttons[name].config(text="Cancel")
        self.app.hook.watch_mouse(True)
        self.app.matcher.begin_capture()

    def stop_capture(self):
        name, self.capturing = self.capturing, None
        self.app.matcher.end_capture()
        self.app.apply_settings()
        if name and name in self.app.bindings() and self.key_labels[name].winfo_exists():
            self.key_labels[name].config(text=keys.describe(self.combo(name)))
            self.buttons[name].config(text="Change")

    def captured(self, combo):
        name = self.capturing
        if not name:
            return
        problem = keys.problem_with(combo)
        taken = next((n for n, c in self.app.bindings().items() if n != name and set(c) == set(combo)), None)
        if not problem and taken:
            problem = f"“{short(self.title_of(taken), 50)}” already uses {keys.describe(combo)}."
        if problem:
            self.message.config(text=problem)
        else:
            self.set_combo(name, sorted(combo))
        self.stop_capture()

    # --- Speech tab ---------------------------------------------------------
    def _speech(self, f):
        s = self.app.settings
        self._heading(f, "Microphone", first=True)
        default = "Windows default"
        try:
            names = audio.microphones()
        except Exception:
            log.exception("listing microphones")
            names = []
        self.mic = ttk.Combobox(f, values=[default, *names], state="readonly", width=58)
        self.mic.set(s["mic"] or default)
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
        self.fixes.insert("1.0", "\n".join(f"{a} = {b}" for a, b in s["corrections"].items()))
        self.fixes.bind("<FocusOut>", lambda _e: self.save_fixes())
        self.fixes.pack(anchor="w")

        self._heading(f, "Try it")
        tk.Text(f, width=62, height=4, font=("Segoe UI", 10), wrap="word", relief="solid", borderwidth=1).pack(anchor="w")
        ttk.Label(f, text="Click in the box, then use your first shortcut. Press Esc to cancel a dictation.",
                  foreground=GREY).pack(anchor="w", pady=(4, 0))

    def show_languages(self):
        self.spoken.config(text=languages.describe(self.app.settings["languages"]))

    def _check(self, parent, text, key):
        var = tk.BooleanVar(value=self.app.settings[key])
        ttk.Checkbutton(parent, text=text, variable=var,
                        command=lambda: self.save(**{key: var.get()})).pack(anchor="w")
        setattr(self, key, var)

    def save_fixes(self):
        pairs = (line.split("=", 1) for line in self.fixes.get("1.0", "end").splitlines() if "=" in line)
        fixes = {a.strip(): b.strip() for a, b in pairs if a.strip()}
        if fixes != self.app.settings["corrections"]:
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
        self.idle.set(str(self.app.settings["idle_minutes"]))
        self.idle.bind("<<ComboboxSelected>>", lambda _e: self.save(idle_minutes=int(self.idle.get())))
        self.idle.pack(side="left", padx=6)
        ttk.Label(line, text="minutes without dictating").pack(side="left")

    # --- shared -------------------------------------------------------------
    def save(self, **changes):
        self.app.change_settings(changes)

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

    def finish(self, new):
        self.window.destroy()
        if new:
            self.parent.add(new)


class AddSessions(Dialog):
    def __init__(self, parent):
        super().__init__(parent, "Add chats and sessions")

    def build(self, f):
        ttk.Label(f, text="Pick one or more. Hold Ctrl to pick several.").pack(anchor="w")
        self.query = tk.StringVar()
        self.entry = ttk.Entry(f, textvariable=self.query, width=70)
        self.entry.pack(fill="x", pady=8)
        self.query.trace_add("write", lambda *_: self.fill())
        area = ttk.Frame(f)
        area.pack()
        self.listbox = tk.Listbox(area, width=76, height=14, selectmode="extended", font=("Segoe UI", 9),
                                  activestyle="none", exportselection=False)
        bar = ttk.Scrollbar(area, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=bar.set)
        self.listbox.pack(side="left")
        bar.pack(side="right", fill="y")
        self.listbox.bind("<Double-Button-1>", lambda _e: self.add())
        self.note = ttk.Label(f, foreground=GREY)
        self.note.pack(anchor="w", pady=(6, 0))
        line = ttk.Frame(f)
        line.pack(fill="x", pady=(10, 0))
        ttk.Button(line, text="Add", command=self.add).pack(side="right")
        ttk.Button(line, text="Add the one showing in the app I used last",
                   command=self.add_showing).pack(side="left")
        self.fill()

    def fill(self):
        have = {t.get("url") for t in self.parent.app.settings["targets"]}
        wanted = self.query.get().lower().split()
        self.shown = [s for s in self.parent.sessions if s["url"] not in have
                      and all(q in f"{s['title']} {s['folder']} {s['app']}".lower() for q in wanted)]
        self.shown.sort(key=lambda s: -s["used"])
        self.listbox.delete(0, "end")
        for s in self.shown:
            place = os.path.basename(s["folder"])
            where = apps.get(s["app"]).name + (f", {short(place, 26)}" if place else "")
            self.listbox.insert("end", f"{short(s['title'], 54)}    ({where})")
        self.note.config(text="" if self.shown else "Nothing else found. Type to search by name, folder or app."
                         if not wanted else "Nothing matches that.")

    def add(self):
        self.finish([{"kind": "session", "app": s["app"], "url": s["url"], "title": s["title"]}
                     for s in (self.shown[i] for i in self.listbox.curselection())])

    def add_showing(self):
        def look():
            try:
                import comtypes
                comtypes.CoInitializeEx(0)
                app, session = apps.showing_now()
            except Exception:
                log.exception("reading the session showing")
                app, session = None, None
            self.parent.app.on_ui(done, app, session)

        def done(app, session):
            if not self.window.winfo_exists():
                return
            if not app or not app.can_reopen(session):
                self.note.config(text=(
                    f"{app.name} doesn't let other apps open a chosen {app.noun}, so it can't have its own key. "
                    f"Use “Type into the {app.name} {app.noun} showing” instead."
                    if app and not app.keys_per_chat else
                    "Open the chat or session you want in Claude or Codex, then click this again."))
            elif any(t.get("url") == session["url"] for t in self.parent.app.settings["targets"]):
                self.note.config(text="That one already has a shortcut.")
            else:
                self.finish([{"kind": "session", "app": app.key, **session}])
        threading.Thread(target=look, daemon=True).start()


class ChooseLanguages(Dialog):
    def __init__(self, parent):
        self.chosen = set(parent.app.settings["languages"])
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


class AddNew(Dialog):
    def __init__(self, parent):
        self.choices = []
        super().__init__(parent, "Start something new")
        threading.Thread(target=self._look, daemon=True).start()

    def build(self, f):
        ttk.Label(f, text="What should the shortcuts start? Hold Ctrl to pick several.").pack(anchor="w", pady=(0, 8))
        self.listbox = tk.Listbox(f, width=76, height=12, selectmode="extended", font=("Segoe UI", 9),
                                  activestyle="none", exportselection=False)
        self.listbox.pack()
        self.listbox.bind("<Double-Button-1>", lambda _e: self.add())
        self.note = ttk.Label(f, text="Looking at your projects…", foreground=GREY, wraplength=530)
        self.note.pack(anchor="w", pady=(6, 0))
        ttk.Button(f, text="Add", command=self.add).pack(anchor="e", pady=(10, 0))
        self.fill({})

    def _look(self):
        try:
            import comtypes
            comtypes.CoInitializeEx(0)
            found = {}
            for app in apps.APPS.values():
                try:
                    found[app.key] = app.projects()
                except Exception:
                    log.exception("reading %s's projects", app.name)
        except Exception:
            log.exception("reading the projects")
            found = {}
        self.parent.app.on_ui(self._found, found)

    def _found(self, found):
        if self.window.winfo_exists():
            self.fill(found)
            self.note.config(text=(
                "Your words are typed into the new chat or session, ready for you to check and send. "
                + ("" if found.get("claude") else
                   "To see your Claude projects here too, open the Claude app with its sidebar showing, then try again.")))

    def fill(self, projects):
        have = [(apps.get(t.get("app")).key, t.get("where"), t.get("project"))
                for t in self.parent.app.settings["targets"] if t["kind"] == "new"]
        options = [({"app": a.key, **o}, title, extra)
                   for a in apps.APPS.values() for o, title, extra in a.new_choices(projects.get(a.key, []))]
        self.choices = [o for o in options if (o[0]["app"], o[0]["where"], o[0].get("project")) not in have]
        self.listbox.delete(0, "end")
        for _, title, extra in self.choices:
            self.listbox.insert("end", title + (f"    ({extra})" if extra else ""))

    def add(self):
        self.finish([{"kind": "new", **self.choices[i][0], "title": self.choices[i][1]}
                     for i in self.listbox.curselection()])
