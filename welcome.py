"""The first-run window, shown while the speech model downloads."""
import logging
import threading
import tkinter as tk
from tkinter import ttk

import model

log = logging.getLogger("micai-orchestrator")


class Welcome:
    def __init__(self, root, on_ui, ready, cancelled):
        self.on_ui, self.ready, self.cancelled = on_ui, ready, cancelled
        self.stop = threading.Event()
        w = self.window = tk.Toplevel(root)
        w.title("Welcome to MicAI-Orchestrator")
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.cancel)
        f = ttk.Frame(w, padding=24)
        f.grid()
        ttk.Label(f, text="One download, then you can talk", font=("Segoe UI Semibold", 13)).pack(anchor="w")
        ttk.Label(f, wraplength=430, justify="left", text=(
            f"MicAI-Orchestrator turns speech into text on your PC, so it needs a speech model "
            f"({model.TOTAL / 1e9:.1f} GB). You only download it once.")).pack(anchor="w", pady=(8, 16))
        self.bar = ttk.Progressbar(f, length=430, maximum=1000)
        self.bar.pack()
        self.status = ttk.Label(f, text="", wraplength=430, foreground="#666")
        self.status.pack(anchor="w", pady=(8, 16))
        line = ttk.Frame(f)
        line.pack(fill="x")
        self.later = ttk.Button(line, text="Not now", command=self.cancel)
        self.later.pack(side="right")
        self.go = ttk.Button(line, text="Download", command=self.begin)
        self.go.pack(side="right", padx=8)
        w.update_idletasks()
        w.geometry(f"+{(w.winfo_screenwidth() - w.winfo_width()) // 2}"
                   f"+{(w.winfo_screenheight() - w.winfo_height()) // 3}")
        w.lift()
        w.focus_force()

    def begin(self):
        self.go.config(state="disabled")
        self.later.config(text="Stop")
        self.status.config(text="Starting…")
        threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        shown = [-1]

        def progress(done, total):
            step = done * 1000 // total
            if step != shown[0]:
                shown[0] = step
                self.on_ui(self._show, done, total)
        try:
            model.download(progress, self.stop)
        except model.Stopped:
            return
        except Exception as exc:
            log.exception("downloading the model")
            self.on_ui(self._failed, "Your disk is full." if getattr(exc, "errno", None) == 28 else
                       "The download stopped. Check your internet connection, then click Continue.")
        else:
            self.on_ui(self._finished)

    def _show(self, done, total):
        if self.window.winfo_exists():
            self.bar["value"] = done * 1000 / total
            self.status.config(text=f"{done / 1e6:,.0f} of {total / 1e6:,.0f} MB")

    def _failed(self, text):
        if self.window.winfo_exists():
            self.status.config(text=text)
            self.go.config(state="normal", text="Continue")
            self.later.config(text="Not now")

    def _finished(self):
        if self.window.winfo_exists():
            self.window.destroy()
            self.ready()

    def cancel(self):
        self.stop.set()
        self.window.destroy()
        self.cancelled()
