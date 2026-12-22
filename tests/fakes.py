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
