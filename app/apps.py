"""The chat apps Keytalkie can type into: Claude, Codex and Cursor.

Each app is one class. To support another app, write a class like these and add it to APPS.
What an app needs to say:
  - which program it is (exe), and what it calls a conversation (noun)
  - which conversation a window is showing, as {"url", "title"}   (session_in)
  - how to open a saved conversation again, if it can               (can_reopen, reopen)
  - the conversations it has, for the Add dialog                    (sessions)
  - what new things a shortcut can start, and how to start them     (new_choices, open_new)
Typing goes into the app's message box, found through Windows' accessibility interface.

None of these apps offers a public interface for this, so the details here (links, page
names, files on disk) come from looking at each app and could change in an update.
Nothing is ever written to an app's files.
"""
import json
import os
import re
import sqlite3
import time
import urllib.parse
from pathlib import Path

from _ctypes import COMError

import win
from destinations import Destination

LOCAL = Path(os.environ.get("LOCALAPPDATA", ""))
NO_PROJECT = "No project"


class ChatApp:
    key = name = exe = ""
    noun = "chat"
    keys_per_chat = True  # whether a saved conversation can have its own key
    new_page = ""  # the "url" of the app's page for a new, empty conversation

    def windows(self):
        return win.app_windows(self.exe)

    def session_in(self, hwnd):
        """The conversation a window is showing, as {"url", "title"}, or None."""
        try:
            return self._read_session(hwnd)
        except COMError:  # the page changed or closed while we read it
            return None

    def _read_session(self, hwnd):
        return None

    def current_session(self, timeout=1.5):
        """The conversation showing in this app's window you used last, or None."""
        def look():
            return next(filter(None, map(self.session_in, self.windows())), None)
        return win.wait_for(look, timeout) if self.windows() else None

    def can_reopen(self, session):
        return False

    def reopen(self, session):
        """Ask the app to show this saved conversation."""

    def sessions(self):
        """[{"url", "title", "folder", "used"}], most recently used first."""
        return []

    def projects(self):
        """Names of the projects a new conversation can start in."""
        return []

    def new_choices(self, projects):
        """[(Destination for a new conversation, note)] that this app offers."""
        return []

    def group_names(self, sessions):
        """{url: the project each conversation belongs to}, for grouping them in Settings."""
        return {s["url"]: os.path.basename(s["folder"].rstrip("\\/")) or NO_PROJECT for s in sessions}

    def _new(self, where, title, project=None):
        return Destination("new", self.key, title, where=where, project=project)

    def new_group(self, destination):
        """The project a new conversation belongs to. Claude names remote ones "HomeLAB · server"."""
        return (destination.project or "").split(" \u00b7 ")[0] or NO_PROJECT

    def open_new(self, destination):
        """Open a new, empty conversation with the cursor in its box. Returns None, or what went wrong."""
        return f"{self.name} can't start new {self.noun}s yet."

    def window_showing(self, url):
        for hwnd in self.windows():
            session = self.session_in(hwnd)
            if session and session["url"] == url:
                return hwnd
        return None

    def _wait_for_page(self, url, timeout=15):
        return win.wait_for(lambda: self.window_showing(url), timeout)

    def focus(self, session=None):
        """Put the cursor in the message box, opening the given conversation if needed.

        Returns None, or what went wrong.
        """
        windows = self.windows()
        if not windows and not self.can_reopen(session):
            return f"The {self.name} app isn't open."
        if session:
            hwnd = self.window_showing(session["url"])
            if not hwnd:
                if not self.can_reopen(session):
                    return f"{self.name} is showing something else now."
                win.press(0xE8)  # lets the window that opens come to the front
                self.reopen(session)
                hwnd = self._wait_for_page(session["url"], 15 if not windows else 8)
                if not hwnd:
                    return f"Couldn't open that {self.noun}."
                time.sleep(0.4)  # the old message box can linger for a moment
        else:
            # The window you used last that has a message box; Cursor's editor windows may not.
            hwnd = next((h for h in windows if win.message_box(h) is not None), windows[0])
        if not win.bring_forward(hwnd):
            return f"Windows wouldn't switch to {self.name}."

        end = time.monotonic() + 6
        while time.monotonic() < end:
            try:
                box = win.message_box(hwnd)
                if box is not None:
                    if not box.CurrentHasKeyboardFocus:
                        box.SetFocus()
                    time.sleep(0.12)
                    # Look it up again: while a page loads, the box can be swapped for a new one.
                    box = win.message_box(hwnd)
                    if box is not None and box.CurrentHasKeyboardFocus:
                        if session and (self.session_in(hwnd) or {}).get("url") != session["url"]:
                            return f"{self.name} switched to another {self.noun}."
                        return None
            except COMError:  # the box vanished while we looked at it
                pass
            time.sleep(0.1)
        return f"Couldn't click into {self.name}'s message box."


class Claude(ChatApp):
    key, name, exe, noun = "claude", "Claude", "claude.exe", "session"
    STORE = LOCAL / "Claude-Data"
    PREFIX = "https://claude.ai/epitaxy/"
    # Where Claude's own "start something new" links lead.
    NEW_PAGES = {
        "code": ("claude://code/new", "https://claude.ai/epitaxy"),
        "chat": ("claude://claude.ai/new", "https://claude.ai/new"),
    }
    NEW_IN = "New session in "
    new_page = NEW_PAGES["code"][1]

    def _read_session(self, hwnd):
        for d in win.documents(hwnd):
            url = d["url"].split("?")[0].split("#")[0]
            if url.startswith("https://claude.ai/"):
                title = re.sub(r"\s+[-\u2013\u2014]\s+Claude( Code)?$", "", d["name"]).strip()
                return {"url": url, "title": title or "Claude"}
        return None

    def can_reopen(self, session):
        """Whether this is a saved session, rather than a blank new one or a settings page."""
        return bool(session and re.fullmatch(r"https://claude\.ai/(epitaxy|chat)/[\w-]{8,}", session["url"]))

    def reopen(self, session):
        os.startfile("claude://" + session["url"].removeprefix("https://"))

    def sessions(self):
        """Claude Code sessions, from the Claude app's own files, without archived ones."""
        found = {}
        for path in self.STORE.glob("*/claude-code-sessions/*/*/local_*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("isArchived") or not data.get("title"):
                    continue
                found[data["sessionId"]] = {
                    "url": self.PREFIX + data["sessionId"], "title": " ".join(data["title"].split()),
                    "folder": data.get("originCwd") or data.get("cwd") or "", "used": data.get("lastActivityAt") or 0}
            except (OSError, ValueError, KeyError, AttributeError):
                continue
        return sorted(found.values(), key=lambda s: -s["used"])

    def _project_buttons(self, hwnd):
        found = {}
        for b in win.find_all(hwnd, "UIA_ButtonControlTypeId")[0]:
            try:
                name = b.CurrentName or ""
            except COMError:
                continue
            if name.startswith(self.NEW_IN):
                found.setdefault(name, b)
        return found

    def projects(self):
        """The projects and environments in Claude's sidebar, as on its "New session in" buttons."""
        for hwnd in self.windows():
            found = self._project_buttons(hwnd)
            if found:
                return [name[len(self.NEW_IN):] for name in found if name != self.NEW_IN + "No folder"]
        return []

    def new_choices(self, projects):
        return [*((self._new("project", f"New session in {p}", p), "") for p in projects),
                (self._new("code", "New Claude Code session"), "wherever I last worked"),
                (self._new("chat", "New Claude chat"), "")]

    def open_new(self, destination):
        if destination.where == "project":
            if not self.windows():
                return "The Claude app isn't open."
            for hwnd in self.windows():
                button = self._project_buttons(hwnd).get(self.NEW_IN + destination.project)
                if button is not None:
                    break
            else:
                return "That project isn't in Claude's sidebar."
            if not win.bring_forward(hwnd):
                return "Windows wouldn't switch to Claude."
            win.invoke(button)
            page = self.NEW_PAGES["code"][1]
        else:
            link, page = self.NEW_PAGES[destination.where]
            win.press(0xE8)  # lets the window that opens come to the front
            os.startfile(link)
        if not self._wait_for_page(page):
            return "Claude didn't open a new session."
        time.sleep(0.5)  # the previous page's box or project can linger for a moment
        return self.focus({"url": page, "title": ""})


class Codex(ChatApp):
    """OpenAI's Codex desktop app, which on Windows comes inside the ChatGPT app."""
    key, name, exe = "codex", "Codex", "chatgpt.exe"
    HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    PREFIX = "codex://threads/"
    new_page = PREFIX + "new"
    BLANK = "ChatGPT"  # what the page is called before a chat has a name

    def _db(self):
        path = self.HOME / "state_5.sqlite"
        if not path.exists():
            return None
        return sqlite3.connect(f"file:{urllib.parse.quote(str(path))}?mode=ro", uri=True, timeout=1)

    def _query(self, sql):
        try:
            db = self._db()
            if db is None:
                return []
            with db:
                rows = db.execute(sql).fetchall()
            db.close()
            return rows
        except sqlite3.Error:
            return []

    def sessions(self):
        """Your Codex chats, from Codex's own files, without archived ones or its helpers' threads."""
        rows = self._query("select id, name, title, cwd, updated_at_ms from threads "
                           "where archived = 0 and thread_source = 'user' order by updated_at_ms desc")
        return [{"url": self.PREFIX + id_, "title": " ".join((name or title or "Untitled").split()),
                 "folder": (cwd or "").removeprefix("\\\\?\\"), "used": used or 0}
                for id_, name, title, cwd, used in rows]

    def _read_session(self, hwnd):
        for d in win.documents(hwnd):
            if not d["url"].startswith("app://"):
                continue
            title = d["name"].strip()
            if title in ("", self.BLANK):
                return {"url": self.new_page, "title": ""}
            # The page only shows the chat's name, so look the name up; the latest one wins.
            known = next((s for s in self.sessions() if s["title"] == " ".join(title.split())), None)
            return {"url": known["url"] if known else "codex:" + title, "title": title}
        return None

    def can_reopen(self, session):
        return bool(session and re.fullmatch(re.escape(self.PREFIX) + r"[0-9a-f-]{36}", session["url"]))

    def reopen(self, session):
        os.startfile(session["url"])

    def _roots(self):
        """{project name: its folder}, from Codex's own files."""
        rows = self._query("select p.name, r.path from projects p join project_roots r on r.project_id = p.id "
                           "order by p.position, r.position")
        roots = {}
        for name, path in rows:
            roots.setdefault(name, path)
        return roots

    def projects(self):
        return list(self._roots())

    def group_names(self, sessions):
        """Codex knows which folder each project is, so chats go under their project's name."""
        roots = [(name, os.path.normcase(path.rstrip("\\/"))) for name, path in self._roots().items()]
        found = {}
        for s in sessions:
            folder = os.path.normcase(s["folder"].rstrip("\\/"))
            found[s["url"]] = next((name for name, root in roots
                                    if folder == root or folder.startswith(root + os.sep)), NO_PROJECT)
        return found

    def new_choices(self, projects):
        return [*((self._new("project", f"New Codex chat in {p}", p), "") for p in projects),
                (self._new("chat", "New Codex chat"), "")]

    def open_new(self, destination):
        link = self.new_page
        if destination.where == "project":
            folder = self._roots().get(destination.project)
            if not folder:
                return "That project isn't in Codex anymore."
            link += "?path=" + urllib.parse.quote(folder)
        win.press(0xE8)  # lets the window that opens come to the front
        os.startfile(link)
        if not self._wait_for_page(self.new_page):
            return "Codex didn't open a new chat."
        time.sleep(0.5)  # the previous chat's box can linger for a moment
        return self.focus({"url": self.new_page, "title": ""})


class Cursor(ChatApp):
    """Cursor's chat. New chats open in its Agents window, using Cursor's own keys rather than
    its cursor:// links, which not every install registers with Windows."""
    key, name, exe = "cursor", "Cursor", "cursor.exe"
    keys_per_chat = False  # Cursor has no way for other apps to open a chosen local chat

    def _agents_window(self):
        return next((h for h in self.windows() if win.window_title(h).endswith("Agents")), None)

    def new_choices(self, projects):
        return [(self._new("chat", "New Cursor chat"), "in its Agents window")]

    def new_group(self, destination):
        return "New chats"

    def open_new(self, destination):
        windows = self.windows()
        if not windows:
            return "The Cursor app isn't open."
        hwnd = self._agents_window()
        if not hwnd:
            if not win.bring_forward(windows[0]):
                return "Windows wouldn't switch to Cursor."
            win.chord(0x11, 0x12, 0x4E)  # Ctrl+Alt+N: Cursor's key for its Agents window
            hwnd = win.wait_for(self._agents_window, 10)
            if not hwnd:
                return "Cursor didn't open its Agents window."
        if not win.bring_forward(hwnd):
            return "Windows wouldn't switch to Cursor."
        win.chord(0x11, 0x4E)  # Ctrl+N: Cursor's key for a new chat
        time.sleep(0.5)
        return self.focus()


APPS = {a.key: a for a in (Claude(), Codex(), Cursor())}


def get(key):
    """The app a shortcut belongs to. Shortcuts from before there was a choice are Claude's."""
    return APPS.get(key or "claude", APPS["claude"])


def all_sessions():
    """Every app's conversations, each marked with its "app"."""
    found = []
    for app in APPS.values():
        try:
            found += [{**s, "app": app.key} for s in app.sessions()]
        except Exception:  # one app's files changing shape mustn't hide the others
            continue
    return found


def showing_now():
    """The app you used last of those that can reopen a conversation, and what it shows."""
    for hwnd in win.top_windows():
        app = next((a for a in APPS.values() if win.process_name(hwnd) == a.exe), None)
        if app:
            return app, app.session_in(hwnd)
    return None, None
