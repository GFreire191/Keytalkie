"""Keytalkie: hold a shortcut, speak, and the words appear where your cursor is."""
import ctypes
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tkinter import font as tkfont

os.environ["OPENBLAS_NUM_THREADS"] = "1"  # else numpy reserves hundreds of MB, unused
sys.coinit_flags = 0  # comtypes reads this: let any thread use Windows automation

import home

if __name__ == "__main__" and "--check" not in sys.argv:
    home.adopt()  # before anything looks for the folder

import audio
import cleanup
import early
import keys
import languages
import apps
import model
import welcome
import win
from settings import SettingsWindow

HERE = Path(__file__).resolve().parent
HOME = home.folder()
SETTINGS = HOME / "settings.json"
APP = "Keytalkie"
DEFAULTS = {
    "dictate": [0xA2, 0x5B],   # Left Ctrl + Left Win
    "claude": [0xA4, 0x5B],    # Left Alt + Left Win
    "codex": [],               # type into the chat showing in Codex; no keys until you choose
    "cursor": [],              # the same for Cursor
    # Any number of your own shortcuts. Each has "id", "keys", "title" and "app"
    # ("claude", "codex" or "cursor"; missing means Claude), plus
    #   "kind": "session" and "url", or
    #   "kind": "new" and "where": "code" / "chat", or "project" and "project" (its name)
    "targets": [],
    "mode": "hold",
    "mic": None,
    "languages": None,         # codes of the languages you speak; None until first worked out
    "auto_send": False,
    "remove_fillers": True,
    "idle_minutes": 5,
    "corrections": {"cloud code": "Claude Code"},
}
log = logging.getLogger("keytalkie")  # never logs what you say


def load_settings():
    settings = dict(DEFAULTS)
    try:
        settings.update(json.loads(SETTINGS.read_text(encoding="utf-8")))
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        log.exception("settings unreadable, using defaults")
    # Older versions offered English, Portuguese or both.
    language = settings.pop("language", None)
    if not settings["languages"]:
        settings["languages"] = {"??": ["en", "pt"], None: None}.get(language, [language]) or languages.from_windows()
    # Before there could be many, there was one chosen session.
    keys_, session = settings.pop("chosen", []), settings.pop("chosen_session", None)
    if session:
        settings["targets"] = [*settings["targets"], {
            "id": new_id(), "kind": "session", "url": session["url"], "title": session["title"], "keys": keys_}]
        save_settings(settings)
    return settings


def new_id():
    return uuid.uuid4().hex[:8]


def save_settings(settings):
    temp = SETTINGS.with_suffix(".tmp")
    temp.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(SETTINGS)


class Transcriber:
    """Runs worker.py on demand and closes it after a quiet spell to free its memory."""

    def __init__(self, idle_minutes, on_slow=lambda: None):
        self.on_slow = on_slow  # called when there is no suitable graphics card
        self.idle_minutes = idle_minutes
        self.lock = threading.RLock()
        self.proc = None
        self.timer = None

    def start(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.proc and self.proc.poll() is None:
                return
            python = Path(sys.executable).with_name("python.exe")
            self.proc = subprocess.Popen(
                [str(python), str(HERE / "worker.py")], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
            self.ready = False

    def transcribe(self, samples, spoken):
        """[[text, language], ...] for each stretch of the audio."""
        with self.lock:
            self.start()
            try:
                if not self.ready:
                    hello = self._read()
                    if not hello.get("ready"):
                        raise RuntimeError(hello.get("error", "model did not load"))
                    self.ready = True
                    if not hello.get("graphics_card", True):
                        self.on_slow()
                raw = samples.tobytes()
                request = {"bytes": len(raw), "languages": spoken}
                self.proc.stdin.write(json.dumps(request).encode() + b"\n" + raw)
                self.proc.stdin.flush()
                reply = self._read()
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply["parts"]
            except Exception:
                self.stop()
                raise
            finally:
                self.rest()

    def _read(self):
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("the speech helper closed unexpectedly")
        return json.loads(line)

    def rest(self):
        """Start counting down to unloading the model."""
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(self.idle_minutes * 60, self.stop)
            self.timer.daemon = True
            self.timer.start()

    def stop(self):
        with self.lock:
            proc, self.proc = self.proc, None
            if proc:
                try:
                    proc.stdin.close()  # the helper exits when its input closes
                    proc.wait(5)
                except (OSError, subprocess.TimeoutExpired):
                    proc.kill()


class Overlay:
    """Small pill at the bottom of the screen. Never takes the cursor away."""
    W, WIDE, H = 250, 400, 44

    def __init__(self, root, level):
        self.level = level
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.scale = self.win.winfo_fpixels("1i") / 96
        self.font = tkfont.Font(family="Segoe UI", size=10)
        self.w, self.h = int(self.W * self.scale), int(self.H * self.scale)
        self.canvas = tk.Canvas(self.win, width=self.w, height=self.h, bg="#1f1e1d", highlightthickness=0)
        self.canvas.pack()
        self.win.update_idletasks()
        user32 = win.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        self.hwnd = ctypes.c_void_p(user32.GetAncestor(ctypes.c_void_p(self.win.winfo_id()), 2))
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        style = user32.GetWindowLongPtrW(self.hwnd, -20)
        # no-activate, tool window (hidden from Alt+Tab), click-through
        user32.SetWindowLongPtrW(self.hwnd, -20, style | 0x08000000 | 0x80 | 0x20)
        corner = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, 33, ctypes.byref(corner), 4)
        self.state = None
        self.bars = [0.0] * 14
        self.job = None

    def show(self, state, text):
        if self.job:
            self.win.after_cancel(self.job)
            self.job = None
        self.state, self.text = state, text
        if state is None:
            self.win.withdraw()
            return
        room = self.w - int(150 * self.scale)
        if state == "listen" and self.font.measure(text) > room:
            self.w = int(self.WIDE * self.scale)
            room = self.w - int(150 * self.scale)
            if self.font.measure(text) > room:
                while self.font.measure(text + "…") > room:
                    text = text[:-1]
                self.text = text.rstrip() + "…"
        elif state != "busy":
            self.w = int(self.W * self.scale)
        if not self.win.winfo_viewable() or self.canvas.winfo_width() != self.w:
            self.canvas.config(width=self.w)
            x, y, w, h = self._screen()
            self.win.geometry(f"{self.w}x{self.h}+{x + (w - self.w) // 2}+{y + h - self.h - int(40 * self.scale)}")
            self.win.deiconify()
            self.win.attributes("-topmost", True)
        self._draw()
        if state == "note":
            self.job = self.win.after(3200, lambda: self.show(None, ""))

    def _screen(self):
        """Usable area of the monitor you're working on."""
        class INFO(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("all", ctypes.c_long * 4),
                        ("work", ctypes.c_long * 4), ("flags", ctypes.c_uint32)]
        info = INFO(size=ctypes.sizeof(INFO))
        win.user32.MonitorFromWindow.restype = ctypes.c_void_p
        monitor = win.user32.MonitorFromWindow(ctypes.c_void_p(win.user32.GetForegroundWindow()), 1)
        win.user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(info))
        left, top, right, bottom = info.work
        return left, top, right - left, bottom - top

    def _draw(self):
        c, s, mid = self.canvas, self.scale, self.h / 2
        c.delete("all")
        colour = {"listen": "#d97757", "busy": "#a8a29a", "note": "#e0b04c"}[self.state]
        c.create_oval(16 * s, mid - 5 * s, 26 * s, mid + 5 * s, fill=colour, outline="")
        c.create_text(36 * s, mid, text=self.text, anchor="w", fill="#f5f4ef", font=self.font,
                      width=self.w - 46 * s if self.state == "note" else 0)
        if self.state == "listen":
            self.bars = self.bars[1:] + [min(1.0, (self.level() * 14) ** 0.6)]
            for i, v in enumerate(self.bars):
                x = self.w - (18 + (len(self.bars) - i) * 6) * s
                half = (2 + v * 12) * s
                c.create_line(x, mid - half, x, mid + half, fill=colour, width=3 * s, capstyle="round")
            self.job = self.win.after(50, self._draw)


class App:
    def __init__(self, show_settings):
        self.settings = load_settings()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP)
        if (HERE / "icon.ico").exists():
            self.root.iconbitmap(default=str(HERE / "icon.ico"))
        self.recording = False
        self.head_start = None
        self.ui = queue.SimpleQueue()
        self.root.bind("<<wake>>", self._drain)
        self.events = queue.SimpleQueue()
        self.jobs = queue.SimpleQueue()
        self.recorder = audio.Recorder()
        self.transcriber = Transcriber(self.settings["idle_minutes"], lambda: self.note(
            "No suitable graphics card, so writing will be slow."))
        self.overlay = Overlay(self.root, lambda: self.recorder.level)
        self.last_text = ""
        self.last_language = "en"
        self.settings_window = None
        self.welcome = None
        self.model_ready = False
        self.busy = 0
        self.aim = None
        self.matcher = keys.Matcher(self._on_key_event, win.is_down)
        self.hook = win.KeyHook(self.matcher)
        self.apply_settings()
        self.hook.start()
        self.hook.ready.wait(5)
        self.apply_settings()
        self.recorder.mic = self.settings["mic"]
        threading.Thread(target=self.recorder.watch, daemon=True, name="microphone").start()
        threading.Thread(target=self._control, daemon=True, name="control").start()
        threading.Thread(target=self._write, daemon=True, name="writer").start()
        self._tray()
        self.model_ready = model.ready()
        if not self.model_ready or show_settings:
            self.root.after(200, self.open_settings)
        if not self.hook.ok:
            self.note("Couldn't watch the keyboard. Try restarting the app.")

    # --- plumbing ---------------------------------------------------------
    def on_ui(self, fn, *args):
        self.ui.put((fn, args))
        try:
            self.root.event_generate("<<wake>>", when="tail")
        except (tk.TclError, RuntimeError):
            pass

    def _drain(self, _event=None):
        while not self.ui.empty():
            fn, args = self.ui.get()
            fn(*args)

    def note(self, text):
        self.on_ui(self.overlay.show, "note", text)

    def apply_settings(self):
        s = self.settings
        self.matcher.configure(self.bindings(), s["mode"])
        self.transcriber.idle_minutes = s["idle_minutes"]
        if not self.recording:
            self.recorder.mic = s["mic"]
        if self.hook.native_id:
            self.hook.watch_mouse(bool(keys.MOUSE & {k for combo in self.bindings().values() for k in combo}))

    def change_settings(self, changes):
        self.settings = {**self.settings, **changes}
        save_settings(self.settings)
        self.apply_settings()

    def bindings(self):
        """{shortcut name: keys}. Your own shortcuts go by their id."""
        s = self.settings
        return {"dictate": s["dictate"], **{key: s[key] for key in apps.APPS},
                **{t["id"]: t["keys"] for t in s["targets"]}}

    def _on_key_event(self, kind, value):
        """Called inside the key hook, so it must return at once."""
        if kind == "start":
            self.hook.mask()
        self.events.put((kind, value, time.monotonic()))

    # --- recording --------------------------------------------------------
    def _control(self):
        import comtypes
        comtypes.CoInitializeEx(0)
        target, began = None, 0.0
        while True:
            kind, value, when = self.events.get()
            try:
                if kind == "captured":
                    self.on_ui(self._captured, value)
                elif kind == "start":
                    target, began = value, when
                    if not self.model_ready:
                        self.matcher.reset()
                        self.note("The speech model isn't downloaded yet.")
                        continue
                    self.recorder.start(self.settings["mic"])  # first, so no speech is missed
                    self.recording = True
                    self.transcriber.start()
                    self.head_start = early.HeadStart(self.recorder, self._transcribe, self._space)
                    self.recorder.started.wait(1.5)
                    self._aim(target)
                elif kind == "retarget":
                    target = value
                    self._aim(target)
                elif kind == "cancel" and self.recording:
                    self._finish()
                    self.transcriber.rest()
                    self.on_ui(self.overlay.show, None, "")
                elif kind == "stop" and self.recording:
                    if when - began < 0.3:
                        self._finish()
                        self.transcriber.rest()
                        self.note("Hold the keys while you speak." if self.settings["mode"] == "hold"
                                  else "That was too quick. Try again.")
                        continue
                    self.recorder.wait_for_quiet()
                    head_start, blocks = self.head_start, self._finish()
                    seconds = sum(map(len, blocks)) / audio.CAPTURE_RATE
                    if not audio.has_speech(audio.cut(blocks)):
                        self.transcriber.rest()
                        self.note("No sound from the microphone. Check it in Settings.")
                        continue
                    self.busy += 1
                    self.on_ui(self.overlay.show, "busy", "Writing…")
                    self.jobs.put((self.aim, seconds, time.perf_counter(),
                                   lambda h=head_start, n=self.recorder.last_loud_frame, b=blocks: (h.finish(n, b), h.reused)))
            except Exception:
                log.exception("recording failed")
                self._finish()
                self.matcher.reset()
                self.note("Couldn't use the microphone. Check it in Settings.")

    def _transcribe(self, samples):
        """Tidied text. Each stretch is tidied by the rules of its own language."""
        parts = self.transcriber.transcribe(samples, self.settings["languages"])
        self.last_language = parts[-1][1]
        tidy = [cleanup.clean(text, language, self.settings["remove_fillers"]) for text, language in parts]
        return self._space().join(t for t in tidy if t)

    def _space(self):
        return "" if self.last_language in languages.UNSPACED else " "

    def _finish(self):
        self.recording = False
        if self.head_start:
            self.head_start.ended = True
        return self.recorder.stop()

    def _aim(self, name):
        """Fix where the words are going, and show it."""
        target = next((t for t in self.settings["targets"] if t["id"] == name), None)
        kind = target["kind"] if target else "dictate" if name == "dictate" else "showing"
        self.aim = aim = {"kind": kind, "target": target,
                          "app": apps.get(target.get("app") if target else name),
                          "session": target if kind == "session" else None,
                          "known": threading.Event()}
        self.on_ui(self.overlay.show, "listen", self._label(aim))
        if kind == "showing":
            threading.Thread(target=self._look_up_session, args=(aim,), daemon=True).start()
        else:
            aim["known"].set()

    def _look_up_session(self, aim):
        try:
            import comtypes
            comtypes.CoInitializeEx(0)
            aim["session"] = aim["app"].current_session()
        except Exception:
            log.exception("reading the session name")
        finally:
            aim["known"].set()
        if aim["session"]:
            self.on_ui(self._rename_pill, aim)

    def _rename_pill(self, aim):
        if aim is self.aim and self.overlay.state == "listen":
            self.overlay.show("listen", self._label(aim))

    @staticmethod
    def _label(aim):
        if aim["kind"] == "dictate":
            return "Listening"
        if aim["kind"] == "new":
            return aim["target"]["title"]
        title = (aim["session"] or {}).get("title")
        return f"For: {title}" if title else f"For {aim['app'].name}"

    # --- writing ----------------------------------------------------------
    def _write(self):
        import comtypes
        comtypes.CoInitializeEx(0)
        while True:
            aim, seconds, began, get_text = self.jobs.get()
            problem = None
            try:
                heard, reused = get_text()
                text = cleanup.apply_corrections(heard, self.settings["corrections"])
                log.info("%.1fs of speech: text ready %.2fs after stopping%s", seconds,
                         time.perf_counter() - began, " (head start)" if reused else "")
                if not text:
                    problem = "Didn't catch any words."
                else:
                    self.last_text = text
                    win.wait_for_modifiers(600)
                    problem = self._deliver(aim, text)
                    if problem:
                        log.info("not delivered (%s, %s): %s", aim["kind"], aim["app"].key, problem)  # never the words
                        problem += " Use Copy last dictation."
            except Exception:
                log.exception("writing failed")
                problem = "Something went wrong. Please try again."
            self.busy -= 1
            if problem:
                self.note(problem)
            elif not self.busy and not self.recording:
                self.on_ui(self.overlay.show, None, "")

    def _deliver(self, aim, text):
        """Put the text where it belongs. Returns None, or what went wrong."""
        if aim["kind"] == "new":
            problem = aim["app"].open_new(aim["target"])
            if problem:
                return problem
        elif aim["kind"] != "dictate":
            aim["known"].wait(3)
            problem = aim["app"].focus(aim["session"])
            if problem:
                return problem
        if not win.type_text(text + self._space()):
            return "Couldn't type here."
        if aim["kind"] in ("showing", "session") and self.settings["auto_send"]:
            time.sleep(0.15)
            win.press(0x0D)
        return None

    # --- tray -------------------------------------------------------------
    def _tray(self):
        import pystray
        from PIL import Image, ImageDraw
        image = Image.new("RGBA", (64, 64))
        d = ImageDraw.Draw(image)
        d.rounded_rectangle((2, 2, 62, 62), 16, fill="#d97757")
        d.rounded_rectangle((25, 12, 39, 37), 7, fill="white")
        d.arc((18, 20, 46, 46), 0, 180, fill="white", width=4)
        d.line((32, 46, 32, 53), fill="white", width=4)
        self.tray = pystray.Icon("keytalkie", image, APP, pystray.Menu(
            pystray.MenuItem("Settings", lambda: self.on_ui(self.open_settings), default=True),
            pystray.MenuItem("Copy last dictation", lambda: self.on_ui(self.copy_last)),
            pystray.MenuItem("Quit", lambda: self.on_ui(self.quit))))
        self.tray.run_detached()

    def copy_last(self):
        if self.last_text:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.last_text)
            self.overlay.show("note", "Copied your last dictation.")
        else:
            self.overlay.show("note", "Nothing dictated yet.")

    def quit(self):
        self.tray.stop()
        self.hook.stop()
        self.recorder.stop()
        threading.Thread(target=self.transcriber.stop, daemon=True).start()
        self.root.after(300, self.root.destroy)

    def open_settings(self):
        if not self.model_ready:
            if not (self.welcome and self.welcome.window.winfo_exists()):
                self.welcome = welcome.Welcome(self.root, self.on_ui, self._model_arrived, self._no_model)
            self.welcome.window.lift()
            return
        if self.settings_window and self.settings_window.window.winfo_exists():
            self.settings_window.window.deiconify()
            self.settings_window.window.lift()
            self.settings_window.window.focus_force()
        else:
            self.settings_window = SettingsWindow(self)

    def _model_arrived(self):
        self.model_ready = True
        self.open_settings()

    def _no_model(self):
        self.note("Click the microphone by the clock to continue.")

    def _captured(self, combo):
        if self.settings_window:
            self.settings_window.captured(combo)


def check(report):
    """Used when building: is everything the app needs included?"""
    problems = []

    def automation():  # on a thread of its own, as in the app
        try:
            import comtypes
            comtypes.CoInitializeEx(0)
            win._automation()
        except Exception as exc:
            problems.append(repr(exc))
    thread = threading.Thread(target=automation)
    thread.start()
    thread.join()
    import pystray  # noqa: F401
    from PIL import Image
    Image.open(HERE / "icon.ico").load()
    root = tk.Tk()
    root.withdraw()
    root.iconbitmap(default=str(HERE / "icon.ico"))
    root.destroy()
    Path(report).write_text(f"languages {len(languages.NAMES)}, model ready {model.ready()}, problems {problems}\n")
    sys.exit(bool(problems))


def main():
    if "--check" in sys.argv:
        return check(sys.argv[sys.argv.index("--check") + 1])
    HOME.mkdir(exist_ok=True)
    handler = RotatingFileHandler(HOME / "log.txt", maxBytes=200_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
    k32 = win.kernel32
    k32.CreateEventW.restype = ctypes.c_void_p
    event = ctypes.c_void_p(k32.CreateEventW(None, False, False, "KeytalkieShowSettings"))
    if ctypes.get_last_error() == 183:  # already running: ask that one to open Settings
        k32.SetEvent(event)
        return
    k32.CreateMutexW(None, False, "KeytalkieRunning")  # lets the installer see it's open
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GFreire191.Keytalkie")
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    first_run = not SETTINGS.exists()
    app = App(show_settings=first_run or "--quiet" not in sys.argv)
    if first_run:
        save_settings(app.settings)

    def wait_for_second_launch():
        while k32.WaitForSingleObject(event, -1) == 0:
            app.on_ui(app.open_settings)
    threading.Thread(target=wait_for_second_launch, daemon=True).start()
    log.info("started")
    app.root.mainloop()
    log.info("closed")


if __name__ == "__main__":
    main()
