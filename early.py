"""Gets a head start: writes up what you've said whenever you pause.

If you say nothing more before letting go, the text is already there. Whisper
always sees a whole stretch of speech, so this costs no accuracy.
"""
import logging
import threading
import time

import audio

PAUSE = 0.15      # seconds of quiet that count as a pause
# Once a stretch is this long, its text is final and the next one starts: at a clear
# pause if there is one, or at any pause before it outgrows Whisper's window.
SETTLE_AFTER, CLEAR_PAUSE = 12, 0.45
SETTLE_ANYWAY = 22
log = logging.getLogger("micai-orchestrator")


class HeadStart:
    def __init__(self, recorder, transcribe, space=lambda: " "):
        self.space = space       # what goes between two stretches of text
        self.recorder = recorder
        self.transcribe = transcribe
        self.settled = []        # text of finished stretches
        self.settled_frame = 0   # where the next stretch begins
        self.frame = 0           # everything before this is in self.settled + self.text
        self.text = ""
        self.ended = False
        self.thread = threading.Thread(target=self._run, daemon=True, name="head start")
        self.thread.start()

    def _run(self):
        rec = self.recorder
        while not self.ended:
            if rec.last_loud_frame > self.frame and rec.quiet_for() >= PAUSE:
                quiet_since = rec.last_loud_frame
                try:
                    end, samples = rec.snapshot(self.settled_frame)
                    text = self._write(samples)
                except Exception:
                    log.exception("head start failed; the normal way still works")
                    return
                self.text, self.frame = text, end
                seconds = len(samples) / audio.RATE
                while seconds >= SETTLE_AFTER and not self.ended and rec.last_loud_frame == quiet_since \
                        and rec.quiet_for() < CLEAR_PAUSE:
                    time.sleep(0.02)
                clear = rec.last_loud_frame == quiet_since and rec.quiet_for() >= CLEAR_PAUSE
                if seconds >= SETTLE_ANYWAY or (seconds >= SETTLE_AFTER and clear):
                    self.settled.append(text)
                    self.settled_frame, self.text = end, ""
            else:
                time.sleep(0.02)

    def _write(self, samples):
        return self.transcribe(samples) if audio.has_speech(samples) else ""

    def finish(self, last_loud_frame, blocks):
        """The full text, given where speech ended and everything that was recorded."""
        self.ended = True
        self.thread.join()
        if last_loud_frame > self.frame:
            self.text = self._write(audio.cut(blocks, self.settled_frame))
            self.reused = False
        else:
            self.reused = True
        return self.space().join(t for t in (*self.settled, self.text) if t)
