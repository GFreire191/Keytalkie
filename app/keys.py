"""Shortcut matching. No Windows calls here, so it can be tested on its own."""
import time

NAMES = {
    0x04: "Middle mouse", 0x05: "Mouse back", 0x06: "Mouse forward",
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "Caps Lock",
    0x1B: "Esc", 0x20: "Space", 0x21: "Page Up", 0x22: "Page Down", 0x23: "End",
    0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
    0x2C: "Print Screen", 0x2D: "Insert", 0x2E: "Delete", 0x5B: "Left Win",
    0x5C: "Right Win", 0x5D: "Menu", 0x90: "Num Lock", 0x91: "Scroll Lock",
    0xA0: "Left Shift", 0xA1: "Right Shift", 0xA2: "Left Ctrl", 0xA3: "Right Ctrl",
    0xA4: "Left Alt", 0xA5: "Right Alt",
}
NAMES.update({0x70 + i: f"F{i + 1}" for i in range(24)})
NAMES.update({c: chr(c) for c in [*range(0x30, 0x3A), *range(0x41, 0x5B)]})
NAMES.update({0x60 + i: f"Numpad {i}" for i in range(10)})

MODIFIERS = {0x5B, 0x5C, *range(0xA0, 0xA6)}
MOUSE = {0x04, 0x05, 0x06}
ESC = 0x1B
# Keys people type with: fine in a combination, unusable on their own.
TYPING = {0x08, 0x09, 0x0D, 0x20, *range(0x30, 0x3A), *range(0x41, 0x5B), *range(0xBA, 0xE3)}


def describe(combo):
    order = sorted(combo, key=lambda k: (k not in MODIFIERS, k in (0x5B, 0x5C), k))
    return " + ".join(NAMES.get(k, f"Key {k}") for k in order) or "Not set"


def problem_with(combo):
    if not combo:
        return "No key was pressed."
    if ESC in combo:
        return "Esc is used to cancel a dictation."
    if len(combo) == 1 and next(iter(combo)) in TYPING:
        return "That key is needed for typing. Add Ctrl, Alt or Win to it."
    if not (set(combo) - {0xA0, 0xA1} - TYPING) and len(combo) > 1:
        return "That would get in the way of normal typing. Add Ctrl, Alt or Win."
    return None


QUICK = 0.4  # seconds; in "both" mode a shorter press means "keep listening"


class Matcher:
    """Turns key presses into start / stop / cancel / captured events.

    Modes: "hold" records while the keys are down, "toggle" from one press to the
    next, and "both" decides by how long the first press lasted.

    handle() returns True when the key should be hidden from other apps.
    """

    def __init__(self, emit, is_down=lambda vk: True):
        self.emit = emit
        self.is_down = is_down
        self.bindings = {}
        self.mode = "hold"
        self.pressed = {}  # key: when it went down
        self.hidden = set()
        self.active = None
        self.latched = False  # recording continues without the keys being held
        self.began = 0.0
        self.capturing = None

    def configure(self, bindings, mode):
        self.bindings = {name: frozenset(c) for name, c in bindings.items() if c}
        self.mode = mode

    def begin_capture(self):
        """Emit "captured" with every combination pressed, until end_capture()."""
        self.capturing = set()

    def end_capture(self):
        self.capturing = None

    def reset(self):
        self.active = None

    def handle(self, vk, down):
        return self._down(vk) if down else self._up(vk)

    def _down(self, vk):
        if vk in self.pressed:
            return vk in self.hidden
        # Windows can swallow a key-up (lock screen, admin prompt); drop stale keys.
        # Keys pressed a moment ago are kept, as Windows may not report them as down yet.
        now = time.monotonic()
        self.pressed = {k: t for k, t in self.pressed.items()
                        if k in self.hidden or now - t < 0.3 or self.is_down(k)}
        self.pressed[vk] = now

        if self.capturing is not None:
            self.capturing.add(vk)
            self.hidden.add(vk)
            return True

        if self.active and vk == ESC:
            self.active = None
            self.emit("cancel", None)
            self.hidden.add(vk)
            return True

        match = next((n for n, c in self.bindings.items() if c == self.pressed.keys()), None)
        if match:
            if self.active and self.bindings[match] > self.bindings.get(self.active, frozenset()):
                # More keys joined the ones still held: F8 became F8 + F9.
                self.active = match
                self.emit("retarget", match)
            elif self.active and self.latched:
                self.active = None
                self.emit("stop", None)
            else:
                self.active = match
                self.latched = self.mode == "toggle"
                self.began = now
                self.emit("start", match)
            if vk not in MODIFIERS:
                self.hidden.add(vk)
                return True
            return False

        if self.active and not self.latched:
            # Another key joined in, so this is a different shortcut such as Ctrl+Win+D.
            self.active = None
            self.emit("cancel", None)
        return False

    def _up(self, vk):
        self.pressed.pop(vk, None)
        hide = vk in self.hidden
        self.hidden.discard(vk)
        if self.capturing is not None:
            if not self.pressed and self.capturing:
                combo, self.capturing = frozenset(self.capturing), set()  # and wait for more
                self.emit("captured", combo)
            return hide
        if self.active and not self.latched and vk in self.bindings.get(self.active, ()):
            if self.mode == "both" and time.monotonic() - self.began < QUICK:
                self.latched = True
            else:
                self.active = None
                self.emit("stop", None)
        return hide
