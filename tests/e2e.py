"""Drives the real app with a recorded clip instead of the microphone."""
import ctypes, sys, tempfile, threading, time, tkinter as tk, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent/"app"))
import app as A, win, audio, logging
import numpy as np
logging.basicConfig(level=logging.INFO)
tmp = Path(tempfile.mkdtemp()); A.SETTINGS = tmp/"settings.json"; A.SETTINGS.write_text("{}")  # not a first run, which would open Settings
shots = Path(sys.argv[1])
w = wave.open(str(Path(__file__).parent/"audio/en.wav")); CLIP = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)/32768
class Fake(audio.Recorder):  # "speaks" the clip the moment recording starts, then goes quiet
    silent = False
    def start(self, mic=None):
        clip = np.zeros((96000, 1), np.float32) if self.silent else np.repeat(CLIP, 3)[:, None]
        self._blocks = [clip[i:i+480] for i in range(0, len(clip), 480)]; self._recording = True; self.level = .05
        self.last_loud_frame = 0 if self.silent else len(clip) - 4800; self._last_loud_time = time.monotonic(); self.started.set()
    def stop(self): self._recording = False; self.level = 0; b, self._blocks = self._blocks, []; return b
audio.Recorder = Fake
class LII(ctypes.Structure): _fields_ = [("n", ctypes.c_uint), ("t", ctypes.c_uint)]
def idle():
    l = LII(8, 0); win.user32.GetLastInputInfo(ctypes.byref(l)); return (win.kernel32.GetTickCount() - l.t) / 1000
def key(vk, up=0):  # no MAGIC marker, so the hook treats it as a real key
    a = (win.INPUT*1)(); a[0].type = 1; a[0].u.ki = win.KEYBDINPUT(vk, 0, (2 if up else 0) | (1 if vk in (0x5B,0x5C,0xA3,0xA5) else 0), 0, 0); win.user32.SendInput(1, a, 40)
def hold(*ks, t=1.2):
    if sys.argv[2:] != ["nofront"] and not CAP[0]:
        e = time.time()+45
        while idle() < 3 and time.time() < e: time.sleep(.1)
        on_main(front); time.sleep(.3)
    for k in ks: key(k)
    time.sleep(t)
    for k in ks[::-1]: key(k, 1)
CAP = [False]
try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception: pass
a = A.App(show_settings=False); res = []
box = tk.Toplevel(a.root); box.title("Keytalkie test"); box.geometry("700x160+200+200"); T = tk.Text(box, font=("Segoe UI", 11), wrap="word"); T.pack(); box.update()  # its handle changes when it first appears
real_type = win.type_text
def guarded(text):
    if win.user32.GetForegroundWindow() != H[0]: res.append("SKIPPED typing: test window not in front"); return True
    return real_type(text)
win.type_text = guarded; H = [0]
def on_main(fn, *x):
    out = []; e = threading.Event(); a.on_ui(lambda: (out.append(fn(*x)), e.set())); e.wait(10); return out[0]
def front():
    H[0] = ctypes.windll.user32.GetAncestor(box.winfo_id(), 2); win.bring_forward(H[0]); T.focus_force()
def shot(win_, name):
    from PIL import ImageGrab
    x, y, ww, h = on_main(lambda: (win_.winfo_rootx(), win_.winfo_rooty(), win_.winfo_width(), win_.winfo_height())); 
    try: ImageGrab.grab((x, y, x+ww, y+h), all_screens=True).save(shots/name)
    except OSError: pass
def check(n, ok, extra=""): res.append(f"{'PASS' if ok else 'FAIL'} {n} {extra}")
def text(): return on_main(lambda: T.get("1.0", "end").strip())
def clear(): on_main(lambda: T.delete("1.0", "end"))
def wait(pred, t=20):
    e = time.time()+t
    while time.time() < e:
        if pred(): return True
        time.sleep(.05)
    return False
def run():
    try:
        want = "Please open the settings page, and add a button that lets me change the keyboard shortcut. Then run the tests and tell me what failed."
        e = time.time()+60
        while idle() < 4 and time.time() < e: time.sleep(.3)
        on_main(front); time.sleep(.5); check("test window in front at start", win.user32.GetForegroundWindow() == H[0], win.process_name(win.user32.GetForegroundWindow()))
        threading.Thread(target=hold, args=(0xA2, 0x5B), kwargs={"t": 1.5}).start(); seen = wait(lambda: a.overlay.state == "listen", 60); time.sleep(.5); check("listening pill shown", seen); on_main(a.overlay.win.update); shot(a.overlay.win, "listen.png") if seen else None
        wait(lambda: a.overlay.state != "listen", 5); t = time.time(); ok = wait(lambda: text().endswith("failed.")); check("first dictation, model not loaded", ok and text() == want, f"{time.time()-t:.2f}s after release | {text()!r}")
        check("cursor stayed in test window (no Start menu)", win.user32.GetForegroundWindow() == H[0], win.process_name(win.user32.GetForegroundWindow()))
        clear(); hold(0xA2, 0x5B); t = time.time(); ok = wait(lambda: text().endswith("failed.")); check("second dictation, model loaded", ok and text() == want, f"{time.time()-t:.2f}s after release")
        clear(); hold(0xA2, 0x5B, t=.1); time.sleep(1.5); check("quick tap types nothing", text() == "")
        a.recorder.silent = True; hold(0xA2, 0x5B); time.sleep(.6); shot(a.overlay.win, "note.png"); check("silence types nothing", text() == ""); a.recorder.silent = False
        key(0xA2); key(0x5B); time.sleep(.8); key(0x1B); key(0x1B, 1); time.sleep(.2); key(0x5B, 1); key(0xA2, 1); time.sleep(1.5); check("Esc cancels", text() == "")
        a.settings.give_keys("dictate", [0x77]); a.settings.change(mode="toggle"); hold(0x77, t=.05); time.sleep(1); hold(0x77, t=.05); check("single key F8, press to start and stop", wait(lambda: text() == want))
        CAP[0] = True; sw = on_main(lambda: (a.open_settings(), a.settings_window)[1]); time.sleep(1)
        on_main(sw.capture, "dictate"); time.sleep(.2); hold(0xA3, 0x79, t=.2); time.sleep(.4); check("change shortcut in Settings", sorted(a.settings.shortcut("dictate").keys) == [0x79, 0xA3], on_main(lambda: sw.key_labels["dictate"]["text"]))
        on_main(sw.capture, "claude"); time.sleep(.2); hold(0x44, t=.1); time.sleep(.3); check("plain letter refused", a.settings.shortcut("claude").keys == (0xA4, 0x5B), on_main(lambda: sw.message["text"])); on_main(sw.close)
        a.speech.idle_minutes = 0.05; a.speech.rest(); check("model unloads when idle", wait(lambda: not a.speech.running, 12))
        import psutil; m = psutil.Process().memory_info(); check("app memory when idle", m.rss < 150e6, f"{m.rss/1e6:.0f} MB, private {m.private/1e6:.0f} MB")
        CAP[0] = False; aimed = []; opened = []
        def fake_focus(session=None): aimed.append(session); on_main(front); time.sleep(.2); return None
        def fake_new(target): opened.append(target); on_main(front); time.sleep(.2); return None
        import apps
        from destinations import Destination
        for ap in apps.APPS.values(): ap.focus, ap.open_new = fake_focus, fake_new
        T = [(Destination("chat", "claude", f"Session {i}", url=f"https://claude.ai/epitaxy/local_test{i}"), 0x70+i) for i in range(4)] + [(Destination("chat", "codex", "Codex chat", url="codex://threads/01a169f6-bb4a-7af0-8a14-eec1e03278ab"), 0x74), (Destination("new", "claude", "New session in web-shop", where="project", project="web-shop"), 0x77)]
        a.settings.give_keys("dictate", [0xA2, 0x5B]); a.settings.give_keys("claude", [0xA4, 0x5B]); a.settings.change(mode="hold")
        for to, k in T: a.settings.add(to, [0xA3, k])
        clear(); threading.Thread(target=hold, args=(0xA4, 0x5B), kwargs={"t": 1.5}).start(); wait(lambda: a.overlay.state == "listen", 60); time.sleep(.9); label = a.overlay.text
        ok = wait(lambda: text() == want); check("Claude shortcut names the session and keeps to it", ok and label.startswith("For: ") and aimed and aimed[0], label)
        for i in (0, 4):
            clear(); aimed.clear(); hold(0xA3, 0x70+i); ok = wait(lambda: text() == want); check(f"session shortcut {i+1} of 5 goes to its own session" + (" (Codex)" if i == 4 else ""), ok and [x["url"] for x in aimed] == [T[i][0].url])
        clear(); aimed.clear(); threading.Thread(target=hold, args=(0xA3, 0x77)).start(); wait(lambda: a.overlay.state == "listen", 60); time.sleep(.3); label = a.overlay.text; ok = wait(lambda: text() == want); check("new-session shortcut", ok and opened == [T[5][0]] and not aimed, label)
        a.settings.give_keys("dictate", [0x77]); a.settings.change(mode="both")
        clear(); hold(0x77, t=.1); time.sleep(1.2); going = a.dictations.recording and text() == ""; hold(0x77, t=.1); check("both: click, speak, click", going and wait(lambda: text() == want))
        clear(); hold(0x77, t=1.2); check("both: hold and release", wait(lambda: text() == want)); a.settings.give_keys("dictate", [0xA2, 0x5B]); a.settings.change(mode="hold")
        clear(); aimed.clear(); hold(0xA2, 0x5B); ok = wait(lambda: text() == want); check("cursor shortcut still works", ok and not aimed)
    except Exception as x:
        import traceback; res.append("ERROR " + traceback.format_exc())
    finally:
        for k in (0xA2, 0x5B, 0xA3, 0x79, 0x77): win.is_down(k) and key(k, 1)
        a.on_ui(a.quit)
threading.Thread(target=run, daemon=True).start(); a.root.mainloop(); print("\n".join(res))
