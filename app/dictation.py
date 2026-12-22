"""One dictation after another, from the key press to the words being typed.

post() what the keys do; the rest happens here, on two threads. One follows the keys and
records. The other writes, one dictation at a time, so words always arrive in the order you
spoke them. You can start speaking again while earlier words are still being written.

The pill belongs to whatever you're saying now. Anything that went wrong with an earlier
dictation waits until you stop speaking.
"""
import logging
import queue
import threading
import time

import apps
import audio
import cleanup
import early
import languages
import win

TOO_SHORT = 0.3  # seconds
COPY = " Use Copy last dictation."
log = logging.getLogger("keytalkie")  # never logs what you say


class _Dictation:
    """What is known about one dictation. Each has its own, as several can be under way."""

    def __init__(self, began):
        self.began = began
        self.to = None              # its Destination
        self.app = None             # its chat app; None for the cursor
        self.chat = None            # the chat it goes to, as {"url", "title"}, once known
        self.known = threading.Event()
        self.language = "en"
        self.head_start = None

    def space(self):
        """What goes between two stretches of its text, and after it."""
        return "" if self.language in languages.UNSPACED else " "

    def label(self):
        if self.to.kind == "cursor":
            return "Listening"
        if self.to.kind == "new":
            return self.to.title
        title = (self.chat or {}).get("title")
        return f"For: {title}" if title else f"For {self.app.name}"


class Dictations:
    def __init__(self, settings, recorder, speech, pill, ready=lambda: True, forget_keys=lambda: None,
                 desktop=win, chat_app=apps.get):
        """pill has listening(label), writing(), note(text) and hide(), which leaves a note alone.
        ready() says whether the model is there. forget_keys() makes the next press a fresh start."""
        self.settings, self.recorder, self.speech, self.pill = settings, recorder, speech, pill
        self.ready, self.forget_keys = ready, forget_keys
        self.desktop, self.chat_app = desktop, chat_app
        self.last_text = ""
        self._lock = threading.RLock()  # keeps the pill in step with what follows
        self._now = None                # the dictation being spoken
        self._writing = 0               # how many are waiting for their words
        self._later = None              # a note about an earlier one, for when you stop speaking
        self._events = queue.SimpleQueue()
        self._jobs = queue.SimpleQueue()
        for work, name in ((self._follow_keys, "control"), (self._write, "writer")):
            threading.Thread(target=work, daemon=True, name=name).start()

    def post(self, kind, value=None):
        """What the keys did: "start" or "retarget" with a shortcut's id, "stop" or "cancel".

        Returns at once, so the key hook can call it."""
        self._events.put((kind, value, time.monotonic()))

    @property
    def recording(self):
        return self._now is not None

    def note(self, text):
        """Tell the user something, without covering up a dictation they are speaking."""
        with self._lock:
            if self._now:
                self._later = text
            else:
                self.pill.note(text)

    # --- recording ----------------------------------------------------------
    def _follow_keys(self):
        self.desktop.allow_automation()
        while True:
            kind, value, when = self._events.get()
            try:
                if kind == "start":
                    self._start(value, when)
                elif not self._now:
                    pass  # it never started, or has already ended
                elif kind == "retarget":
                    self._aim(self._now, value)
                elif kind == "cancel":
                    self._drop()
                elif kind == "stop":
                    self._stop(when)
            except Exception:
                log.exception("recording failed")
                self.forget_keys()
                self._drop("Couldn't use the microphone. Check it in Settings.")

    def _start(self, shortcut, when):
        if self._now:  # its keys were never let go; what's being said now is what counts
            self._end()
        if not self.ready():
            self.forget_keys()
            return self.note("The speech model isn't downloaded yet.")
        self.recorder.start(self.settings.mic)  # first, so no speech is missed
        now = _Dictation(when)
        with self._lock:
            self._now = now
        self.speech.prepare()
        now.head_start = early.HeadStart(self.recorder, lambda samples: self._transcribe(now, samples), now.space)
        self.recorder.started.wait(1.5)
        self._aim(now, shortcut)

    def _stop(self, when):
        now = self._now
        if when - now.began < TOO_SHORT:
            return self._drop("Hold the keys while you speak." if self.settings.mode == "hold"
                              else "That was too quick. Try again.")
        self.recorder.wait_for_quiet()
        blocks = self._end()
        last_loud_frame = self.recorder.last_loud_frame
        if not audio.has_speech(audio.cut(blocks)):
            return self._drop("No sound from the microphone. Check it in Settings.")
        with self._lock:
            self._writing += 1
            self._settle()
        self._jobs.put((now, blocks, last_loud_frame, time.perf_counter()))

    def _end(self):
        """Stop recording, and return the sound."""
        with self._lock:
            now, self._now = self._now, None
        if now and now.head_start:
            now.head_start.ended = True
        return self.recorder.stop()

    def _drop(self, why=None):
        self._end()
        self.speech.rest()
        self._settle(why)

    def _settle(self, note=None):
        """Show what matters now that nobody is speaking."""
        with self._lock:
            note, self._later = self._later or note, None
            if note:
                self.pill.note(note)
            elif self._writing:
                self.pill.writing()
            else:
                self.pill.hide()

    # --- where it goes ------------------------------------------------------
    def _aim(self, now, shortcut):
        """Fix where the words are going, and show it."""
        found = self.settings.shortcut(shortcut)
        if not found:  # removed in Settings a moment ago
            return self._drop("That shortcut was removed.")
        now.to = to = found.destination
        now.app = self.chat_app(to.app) if to.app else None
        now.chat = {"url": to.url, "title": to.title} if to.kind == "chat" else None
        now.known = threading.Event()
        self._show_label(now)
        if to.kind == "showing":
            threading.Thread(target=self._look_up_chat, args=(now, to, now.app, now.known), daemon=True).start()
        else:
            now.known.set()

    def _look_up_chat(self, now, to, app, known):
        chat = None
        try:
            self.desktop.allow_automation()
            chat = app.current_session()
        except Exception:
            log.exception("reading the session name")
        with self._lock:
            if now.to is to:  # otherwise more keys joined in, and it goes elsewhere now
                now.chat = chat
                if chat:
                    self._show_label(now)
        known.set()

    def _show_label(self, now):
        with self._lock:
            if now is self._now:
                self.pill.listening(now.label())

    # --- writing ------------------------------------------------------------
    def _transcribe(self, dictation, samples):
        """Tidied text. Each stretch is tidied by the rules of its own language."""
        parts = self.speech.transcribe(samples, self.settings.languages)
        dictation.language = parts[-1][1]
        tidy = [cleanup.clean(text, language, self.settings.remove_fillers) for text, language in parts]
        return dictation.space().join(t for t in tidy if t)

    def _write(self):
        self.desktop.allow_automation()
        while True:
            dictation, blocks, last_loud_frame, stopped = self._jobs.get()
            try:
                problem = self._write_one(dictation, blocks, last_loud_frame, stopped)
            except Exception:
                log.exception("writing failed")
                problem = "Something went wrong. Please try again."
            with self._lock:
                self._writing -= 1
                if problem:
                    self.note(problem)
                elif not self._writing and not self._now:
                    self.pill.hide()

    def _write_one(self, dictation, blocks, last_loud_frame, stopped):
        """Returns None, or what went wrong."""
        head_start = dictation.head_start
        heard = head_start.finish(last_loud_frame, blocks)
        text = cleanup.apply_corrections(heard, self.settings.corrections)
        log.info("%.1fs of speech: text ready %.2fs after stopping%s", sum(map(len, blocks)) / audio.CAPTURE_RATE,
                 time.perf_counter() - stopped, " (head start)" if head_start.reused else "")
        if not text:
            return "Didn't catch any words."
        self.last_text = text
        self.desktop.wait_for_modifiers(600)
        problem = self._deliver(dictation, text)
        if problem:
            log.info("not delivered (%s, %s): %s", dictation.to.kind, dictation.to.app, problem)  # never the words
            return problem + COPY
        return None

    def _deliver(self, dictation, text):
        """Put the text where it belongs. Returns None, or what went wrong."""
        kind, problem = dictation.to.kind, None
        if kind == "new":
            problem = dictation.app.open_new(dictation.to)
        elif kind != "cursor":
            in_time = dictation.known.wait(3)
            problem = dictation.app.focus(dictation.chat if in_time else None)
        if problem:
            return problem
        if not self.desktop.type_text(text + dictation.space()):
            return "Couldn't type here."
        if kind in ("showing", "chat") and self.settings.auto_send:
            time.sleep(0.15)
            self.desktop.press(0x0D)
        return None
