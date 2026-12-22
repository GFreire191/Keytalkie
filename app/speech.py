"""Turns sound into text through the speech helper, worker.py, which runs as its own process.

prepare() when someone starts speaking, transcribe() what they said, and rest() if there turned
out to be nothing to write. Everything else happens in here: starting the helper, waiting for the
model, trying again if it crashes or hangs, and closing it after a quiet spell to free its memory.

Any thread may call any of these. Only transcribe() takes long; the others never wait for it.
"""
import json
import logging
import subprocess
import sys
import threading
from pathlib import Path

TRIES = 2  # a crash or a hang gets one more go, with the same sound and twice the time
LOADING = 60  # seconds. It usually takes 5 to 15, and longer when the PC is short of memory
log = logging.getLogger("keytalkie")


def writing_limit(seconds, graphics_card):
    """How long to wait for the text of this much sound. Only a hang should ever take this long."""
    return 30 + 2 * seconds if graphics_card else 120 + 20 * seconds


def _worker():
    return [str(Path(sys.executable).with_name("python.exe")), str(Path(__file__).resolve().with_name("worker.py"))]


class SpeechHelper:
    def __init__(self, idle_minutes, on_slow=lambda: None, command=None, loading=LOADING, writing=writing_limit):
        self.idle_minutes = idle_minutes
        self._on_slow = on_slow  # called when there is no suitable graphics card
        self._command = command or _worker()
        self._loading, self._writing_limit = loading, writing
        self._turn = threading.Lock()    # held while writing: one stretch of sound at a time
        self._state = threading.Lock()   # guards what follows, and is only ever held briefly
        self._helper = None
        self._writing = False
        self._timer = None
        self._closed = False

    @property
    def running(self):
        with self._state:
            return self._helper is not None and self._helper.alive()

    def prepare(self):
        """Have the helper loading while someone speaks."""
        try:
            self._running_helper()
        except OSError:  # transcribe() tries again, and reports it if that fails too
            log.exception("starting the speech helper")

    def transcribe(self, samples, languages):
        """[[text, language], ...] for each stretch of the 16 kHz audio. Raises if it can't."""
        with self._turn:
            try:
                for go in range(1, TRIES + 1):
                    helper = None
                    try:
                        helper = self._running_helper(writing=True)
                        helper.wait_until_ready(self._loading * go, self._on_slow)
                        limit = self._writing_limit(len(samples) / 16000, helper.graphics_card) * go
                        return helper.transcribe(samples, languages, limit)
                    except Exception:
                        self._drop(helper)
                        if self._closed or go == TRIES:
                            raise
                        log.exception("the speech helper failed, trying once more")
            finally:
                with self._state:
                    self._writing = False
                self.rest()

    def rest(self):
        """Start counting down to freeing the memory."""
        with self._state:
            self._stop_timer()
            if self._writing or self._closed:
                return  # it counts down once the writing is done
            timer = self._timer = threading.Timer(self.idle_minutes * 60, lambda: self._unload(timer))
            timer.daemon = True
            timer.start()

    def close(self):
        """For when the app quits. Anything still being written is given up."""
        with self._state:
            self._closed = True
            self._stop_timer()
            helper, self._helper = self._helper, None
            writing = self._writing
        if helper:
            helper.proc.kill() if writing else helper.close()  # transcribe() tidies up after the first

    # --- inside -------------------------------------------------------------
    def _running_helper(self, writing=False):
        with self._state:
            if self._closed:
                raise RuntimeError("the app is closing")
            self._stop_timer()
            self._writing = self._writing or writing
            if not (self._helper and self._helper.alive()):
                self._helper = _Helper(self._command)
            return self._helper

    def _drop(self, helper):
        with self._state:
            if helper and self._helper is helper:
                self._helper = None
        if helper:
            helper.kill()

    def _unload(self, timer):
        with self._state:
            if self._timer is not timer:  # someone started speaking just as it ran out
                return
            self._timer = None
            helper, self._helper = self._helper, None
        if helper:
            helper.close()

    def _stop_timer(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None


class _Helper:
    """One running worker.py. worker.py describes what goes over the pipes."""

    def __init__(self, command):
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        self.ready = False
        self.graphics_card = True
        self._printed = b""
        self._reader = threading.Thread(target=self._keep_printed, daemon=True)
        self._reader.start()

    def alive(self):
        return self.proc.poll() is None

    def wait_until_ready(self, limit, on_slow):
        if self.ready:
            return
        hello = self._ask(b"", limit)
        if not hello.get("ready"):
            raise RuntimeError(hello.get("error", "model did not load"))
        self.ready = True
        self.graphics_card = hello.get("graphics_card", True)
        if not self.graphics_card:
            on_slow()

    def transcribe(self, samples, languages, limit):
        raw = samples.tobytes()
        reply = self._ask(json.dumps({"bytes": len(raw), "languages": languages}).encode() + b"\n" + raw, limit)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["parts"]

    def _ask(self, request, limit):
        """Send this, and wait up to limit seconds for a reply."""
        late = threading.Event()

        def give_up():
            late.set()
            self.proc.kill()  # which ends the wait below
        timer = threading.Timer(limit, give_up)
        timer.daemon = True
        timer.start()
        line = b""
        try:
            self.proc.stdin.write(request)
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        except OSError:  # it closed before taking the request
            pass
        finally:
            timer.cancel()
        if line:
            return json.loads(line)
        doing = "writing" if self.ready else "loading"
        if late.is_set():
            raise RuntimeError(f"the speech helper was still {doing} after {limit:.0f} s")
        raise RuntimeError(f"the speech helper closed while {doing}{self._why()}")

    def _keep_printed(self):
        """Its last words, but only from before it is given any sound, so they can go in the log."""
        for line in self.proc.stderr:
            if not self.ready:
                self._printed = (self._printed + line)[-1500:]

    def _why(self):
        try:
            code = f" (exit code {self.proc.wait(2) & 0xffffffff:#x})"
        except subprocess.TimeoutExpired:
            code = ""
        self._reader.join(2)
        printed = "" if self.ready else self._printed.decode(errors="replace").strip()
        return code + (f", saying: {printed}" if printed else "")

    def close(self):
        try:
            self.proc.stdin.close()  # the helper exits when its input closes
            self.proc.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            pass
        self.kill()

    def kill(self):
        self.proc.kill()
        self.proc.wait()
        self._reader.join(2)
        for pipe in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            try:
                pipe.close()
            except OSError:  # it still held sound for a helper that has gone
                pass
