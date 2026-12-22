"""Your settings and shortcuts, kept in settings.json. Nothing else knows how that file is laid out.

Read an option as an attribute, such as settings.mode. Every change is saved at once and then
reported through on_change. Changes come from one thread; any thread may read.
"""
import json
import logging
import time
import uuid
from dataclasses import dataclass

import apps
import languages
from destinations import CURSOR, Destination

OPTIONS = {
    "mode": "hold",
    "mic": None,
    "languages": None,         # codes of the languages you speak; None until first worked out
    "auto_send": False,
    "remove_fillers": True,
    "idle_minutes": 5,
    "corrections": {"cloud code": "Claude Code"},
}
# The shortcuts everyone has, by their name in the file: the cursor, and the chat showing in each app.
FIXED = {"dictate": CURSOR, **{key: Destination("showing", key) for key in apps.APPS}}
KEYS = {"dictate": [0xA2, 0x5B],  # Left Ctrl + Left Win
        "claude": [0xA4, 0x5B]}   # Left Alt + Left Win; the others have none until you choose
# Your own shortcuts are in "targets". Each has "id", "keys", "title" and "app" (missing means
# Claude), plus
#   "kind": "session" and "url", or
#   "kind": "new" and "where": "code" / "chat", or "project" and "project" (its name)
log = logging.getLogger("keytalkie")


@dataclass(frozen=True)
class Shortcut:
    id: str
    keys: tuple
    destination: Destination


class Settings:
    def __init__(self, path, on_change=lambda: None):
        self.path = path
        self.on_change = on_change
        self.is_new = False
        self.problem = None  # what to tell the user, if the file couldn't be read
        self._keep_old = False
        try:
            self._load(json.loads(path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            self.is_new = True
            self._load({})
            self._save()
        except OSError:  # perhaps only for now, so the file is left alone until something has to be saved
            log.exception("settings couldn't be opened, using defaults")
            self._load({})
            self._keep_old = True
            self.problem = "Your settings file couldn't be opened, so Keytalkie started with the defaults."
        except (ValueError, TypeError, KeyError, AttributeError):
            log.error("settings damaged, using defaults")
            self._load({})
            self._keep_old = True
            self.problem = "Your settings file was damaged, so Keytalkie started with the defaults."
            try:
                self._save()
            except OSError:
                log.exception("keeping the damaged settings")

    def __getattr__(self, name):
        if name in OPTIONS:
            return self._data[name]
        raise AttributeError(name)

    def change(self, **options):
        unknown = options.keys() - OPTIONS.keys()
        if unknown:
            raise ValueError(f"no such option: {unknown}")
        self._change(options)

    # --- shortcuts ----------------------------------------------------------
    @property
    def shortcuts(self):
        """All of them: the fixed ones first, then your own."""
        return self._shortcuts

    def shortcut(self, id_):
        return next((s for s in self._shortcuts if s.id == id_), None)

    def going_to(self, destination):
        """The shortcut that sends words there, or None."""
        return next((s for s in self._shortcuts if s.destination.same_place(destination)), None)

    def add(self, destination, keys=()):
        d = destination
        new = {"id": uuid.uuid4().hex[:8], "keys": list(keys), "app": d.app, "title": d.title}
        if d.kind == "chat":
            new |= {"kind": "session", "url": d.url}
        else:
            new |= {"kind": "new", "where": d.where} | ({"project": d.project} if d.project else {})
        self._change({"targets": [*self._data["targets"], new]})
        return self.shortcut(new["id"])

    def give_keys(self, id_, keys):
        if id_ in FIXED:
            self._change({id_: list(keys)})
        else:
            self._change({"targets": [{**t, "keys": list(keys)} if t["id"] == id_ else t
                                      for t in self._data["targets"]]})

    def remove(self, id_):
        self._change({"targets": [t for t in self._data["targets"] if t["id"] != id_]})

    def rename(self, titles):
        """Follow chats that have a new title, given as {url: title}."""
        fresh = [{**t, "title": titles.get(t.get("url"), t["title"])} for t in self._data["targets"]]
        if fresh != self._data["targets"]:
            self._change({"targets": fresh})

    # --- the file -----------------------------------------------------------
    def _load(self, saved):
        data = {**OPTIONS, **{name: KEYS.get(name, []) for name in FIXED}, "targets": [], **saved}
        # Older versions offered English, Portuguese or both.
        language = data.pop("language", None)
        if not data["languages"]:
            data["languages"] = {"??": ["en", "pt"], None: None}.get(language, [language]) or languages.from_windows()
        # Before there could be many, there was one chosen session.
        keys, session = data.pop("chosen", []), data.pop("chosen_session", None)
        if session:
            data["targets"] = [*data["targets"], {
                "id": uuid.uuid4().hex[:8], "kind": "session", "url": session["url"], "title": session["title"],
                "keys": keys}]
        for name, usual in OPTIONS.items():
            kind = {"mic": (str, type(None)), "languages": list, "idle_minutes": (int, float)}.get(name, type(usual))
            if not isinstance(data[name], kind):
                raise TypeError(f"{name} isn't what it should be")
        self._data, self._shortcuts = data, self._read_shortcuts(data)
        if session:
            self._save()

    @staticmethod
    def _read_shortcuts(data):
        found = [Shortcut(name, tuple(data[name]), where) for name, where in FIXED.items()]
        for t in data["targets"]:
            app = apps.get(t.get("app")).key
            where = (Destination("chat", app, t["title"], url=t["url"]) if t["kind"] == "session" else
                     Destination("new", app, t["title"], where=t["where"], project=t.get("project")))
            found.append(Shortcut(t["id"], tuple(t["keys"]), where))
        return tuple(found)

    def _change(self, changes):
        data = {**self._data, **changes}
        self._data, self._shortcuts = data, self._read_shortcuts(data)
        self._save()
        self.on_change()

    def _save(self):
        if self._keep_old:  # never write over a file that couldn't be read
            kept = self.path.with_name(f"settings-old-{time.strftime('%Y%m%d-%H%M%S')}.json")
            self.path.replace(kept)
            self._keep_old = False
            if self.problem:
                self.problem += f" The old file is kept as {kept.name} in {kept.parent}."
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.path)
