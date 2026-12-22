"""Stand-ins for the parts that need a microphone, a graphics card or a desktop."""
import threading
import time

import numpy as np

import source  # noqa: F401  (finds the app's code)
import audio


def wait(check, seconds=5):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.005)
    return check()


class Stream:
    """A microphone that hears one second of sound the moment it starts."""

    def __init__(self, recorder, mic):
        self.recorder, self.mic, self.closed = recorder, mic, False

    def start(self):
        self.recorder.heard_by.append(self.mic)
        if self.recorder.broken:
            raise RuntimeError("no microphone")
        for _ in range(100):
            self.recorder._on_audio(np.full((480, 1), self.recorder.loudness, np.float32), 480, None, None)

    def stop(self):
        pass

    def close(self):
        self.closed = True


class Recorder(audio.Recorder):
    """The real one, with a pretend microphone."""

    def __init__(self):
        super().__init__()
        self.heard_by, self.broken, self.loudness = [], False, 0.1

    def _open(self):
        self._opened_for = self.mic
        self._stream = Stream(self, self.mic)


class Speech:
    """Answers with the next of says, which can be text, (text, language) or an error.

    Put a threading.Event in hold to keep it from answering until that is set."""

    def __init__(self, *says):
        self.says, self.hold, self.asked = list(says), [], 0

    def prepare(self):
        pass

    def rest(self):
        pass

    def transcribe(self, samples, spoken):
        self.asked += 1
        answer = self.says.pop(0) if self.says else "words"
        if self.hold:
            self.hold.pop(0).wait(10)
        if isinstance(answer, Exception):
            raise answer
        return [list(answer) if isinstance(answer, tuple) else [answer, "en"]]


class Pill:
    """Keeps to the real one's rule: hide() leaves a note alone."""

    def __init__(self):
        self.shown, self.lock = [None], threading.Lock()

    @property
    def now(self):
        return self.shown[-1]

    def listening(self, label):
        self.shown.append(("listening", label))

    def writing(self):
        self.shown.append(("writing",))

    def note(self, text):
        self.shown.append(("note", text))

    def hide(self):
        if not (self.now and self.now[0] == "note"):
            self.shown.append(None)


class Window:
    def __init__(self, exe, url="", name="", box=True, title="", buttons=()):
        self.exe, self.url, self.name, self.box, self.title, self.buttons = exe, url, name, box, title, buttons
        self.readable = True


class Desktop:
    """A pretend win.py: windows showing chats, which one is in front, and what was typed where.

    links maps a link to what opening it does. Nothing really waits."""

    def __init__(self, *windows):
        self.windows = list(windows)  # front to back
        self.links, self.opened, self.typed = {}, [], []
        self.focused = None           # the window whose message box has the cursor
        self.stuck = False
        self.can_type = True

    def show(self, window, url, name=""):
        window.url, window.name = url, name

    def allow_automation(self):
        pass

    def sleep(self, seconds):
        pass

    def wait_for(self, check, timeout):
        return next(filter(None, (check() for _ in range(3))), None)

    def wait_for_modifiers(self, timeout):
        return True

    # --- windows
    def top_windows(self):
        return list(self.windows)

    def app_windows(self, exe):
        return [w for w in self.windows if w.exe == exe]

    def process_name(self, window):
        return window.exe

    def window_title(self, window):
        return window.title

    def bring_forward(self, window):
        if self.stuck:
            return False
        self.windows.remove(window)
        self.windows.insert(0, window)
        return True

    # --- what is in them
    def documents(self, window):
        return [{"url": window.url, "name": window.name}] if window.readable else []

    def buttons(self, window):
        return dict(window.buttons)

    def press_button(self, button):
        button()

    def has_message_box(self, window):
        return window.box

    def focus_message_box(self, window):
        if window.box and self.windows[0] is window:
            self.focused = window
        return self.focused is window

    # --- typing and opening
    def open_link(self, link):
        self.opened.append(link)
        self.links.get(link, lambda: None)()

    def chord(self, *vks):
        self.opened.append(vks)
        self.links.get(vks, lambda: None)()

    def press(self, vk):
        self.typed.append((self.focused and self.focused.url, vk))
        return True

    def type_text(self, text):
        """Words land in the chat that window shows at that moment."""
        if self.can_type:
            self.typed.append((self.focused and self.focused.url, text))
        return self.can_type
