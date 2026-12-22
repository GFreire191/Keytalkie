"""Windows plumbing: global key hook, typing text, and finding windows and their chat boxes.

apps.py and dictation.py take this module as their "desktop". The tests give them a pretend one
(tests/fakes.py), so a function they start to use needs a match there.
"""
import ctypes
import ctypes.wintypes as wt
import os
import threading
import time

from _ctypes import COMError

from keys import MODIFIERS, MOUSE

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
MAGIC = 0x48325454  # marks input this app sends, so the hook ignores it


class KBD(ctypes.Structure):
    _fields_ = [("vk", wt.DWORD), ("scan", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("extra", ULONG_PTR)]


class MOUSEDATA(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("data", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("extra", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("extra", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("data", wt.DWORD),
                ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetForegroundWindow.restype = wt.HWND
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
for _name in ("IsWindowVisible", "IsIconic", "SetForegroundWindow", "BringWindowToTop"):
    getattr(user32, _name).argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SetTimer.argtypes = [wt.HWND, ULONG_PTR, wt.UINT, ctypes.c_void_p]
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]

KEYUP, UNICODE = 0x2, 0x4
WM_TIMER, WM_QUIT, WM_MASK, WM_MOUSE = 0x113, 0x12, 0x8001, 0x8002


def is_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def _send(events):
    arr = (INPUT * len(events))()
    for slot, (vk, scan, flags) in zip(arr, events):
        slot.type = 1
        slot.u.ki = KEYBDINPUT(vk, scan, flags, 0, MAGIC)
    return user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) == len(events)


def press(vk):
    return _send([(vk, 0, 0), (vk, 0, KEYUP)])


def wait_for_modifiers(timeout=3.0):
    """Typing while Ctrl or Win is still held would trigger shortcuts."""
    end = time.monotonic() + timeout
    while any(is_down(k) for k in MODIFIERS):
        if time.monotonic() > end:
            return False
        time.sleep(0.01)
    return True


def type_text(text):
    """Type text into whatever has the cursor, without touching the clipboard."""
    raw = text.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    for i in range(0, len(units), 20):
        batch = []
        for u in units[i:i + 20]:
            batch += [(0, u, UNICODE), (0, u, UNICODE | KEYUP)]
        if not _send(batch):
            return False
        time.sleep(0.008)
    return True


class KeyHook(threading.Thread):
    """Watches keys system-wide. Mouse buttons are only watched when a shortcut uses one."""

    def __init__(self, matcher):
        super().__init__(daemon=True, name="keyhook")
        self.matcher = matcher
        self.ready = threading.Event()
        self.ok = False
        self.want_mouse = False
        self._kb = self._mouse = None
        self._kb_proc = HOOKPROC(self._on_key)
        self._mouse_proc = HOOKPROC(self._on_mouse)

    def watch_mouse(self, wanted):
        self.want_mouse = wanted
        user32.PostThreadMessageW(self.native_id, WM_MOUSE, 0, 0)

    def mask(self):
        """Stops a lone Win or Alt press from opening the Start menu or a menu bar."""
        user32.PostThreadMessageW(self.native_id, WM_MASK, 0, 0)

    def stop(self):
        user32.PostThreadMessageW(self.native_id, WM_QUIT, 0, 0)

    def _install(self):
        module = kernel32.GetModuleHandleW(None)
        if self._kb:
            user32.UnhookWindowsHookEx(self._kb)
        self._kb = user32.SetWindowsHookExW(13, self._kb_proc, module, 0)
        if self._mouse:
            user32.UnhookWindowsHookEx(self._mouse)
            self._mouse = None
        if self.want_mouse:
            self._mouse = user32.SetWindowsHookExW(14, self._mouse_proc, module, 0)
        self.ok = bool(self._kb)

    def run(self):
        self._install()
        self.ready.set()
        # Windows quietly drops a hook that was ever slow to answer, so renew it.
        user32.SetTimer(None, 0, 30000, None)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_MASK:
                press(0xE8)
            elif msg.message == WM_MOUSE or (msg.message == WM_TIMER and not self.matcher.pressed):
                self._install()
        for hook in (self._kb, self._mouse):
            if hook:
                user32.UnhookWindowsHookEx(hook)

    def _on_key(self, code, wparam, lparam):
        if code == 0:
            k = ctypes.cast(lparam, ctypes.POINTER(KBD)).contents
            # scan 0x21D is the fake Ctrl that Windows adds to AltGr
            if k.extra != MAGIC and k.scan != 0x21D and k.vk != 0xE7:
                if self.matcher.handle(k.vk, not k.flags & 0x80):
                    return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _on_mouse(self, code, wparam, lparam):
        if code == 0 and wparam in (0x207, 0x208, 0x20B, 0x20C):
            m = ctypes.cast(lparam, ctypes.POINTER(MOUSEDATA)).contents
            vk = 0x04 if wparam in (0x207, 0x208) else 0x04 + (m.data >> 16)
            if vk in MOUSE and self.matcher.handle(vk, wparam in (0x207, 0x20B)):
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)


def process_name(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def window_title(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def top_windows():
    """Visible, titled windows, front to back."""
    found = []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(visit), 0)
    return found


def app_windows(exe):
    """An Electron app's windows, the most recently used first."""
    found = []
    for hwnd in top_windows():
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value == "Chrome_WidgetWin_1" and process_name(hwnd) == exe:
            found.append(hwnd)
    return found


def bring_forward(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    if user32.GetForegroundWindow() == hwnd:
        return True
    press(0xE8)  # Windows only lets the app with the latest input change windows
    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = other and other != me and user32.AttachThreadInput(me, other, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, other, False)
    for _ in range(50):
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.01)
    return False


def chord(*vks):
    """Press keys together, such as Ctrl+N."""
    return _send([(vk, 0, 0) for vk in vks] + [(vk, 0, KEYUP) for vk in reversed(vks)])


def allow_automation():
    """Each thread that reads other apps' windows has to call this first."""
    import comtypes
    comtypes.CoInitializeEx(0)


def _automation():
    """Windows' accessibility interface. The calling thread must have called allow_automation."""
    import comtypes.client
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U
    return comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation), U


def find_all(hwnd, control_type):
    uia, U = _automation()
    condition = uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, getattr(U, control_type))
    hits = uia.ElementFromHandle(hwnd).FindAll(U.TreeScope_Descendants, condition)
    return [hits.GetElement(i) for i in range(hits.Length)], U


def documents(hwnd):
    """The web pages in a window, as [{"url", "name"}]. Empty if it changed or closed while we read it."""
    try:
        found, U = find_all(hwnd, "UIA_DocumentControlTypeId")
        return [{"url": str(d.GetCurrentPropertyValue(U.UIA_ValueValuePropertyId) or ""), "name": d.CurrentName or ""}
                for d in found]
    except COMError:
        return []


def buttons(hwnd):
    """{name: the button, for press_button}. The first one counts if several share a name."""
    found = {}
    for b in find_all(hwnd, "UIA_ButtonControlTypeId")[0]:
        try:
            found.setdefault(b.CurrentName or "", b)
        except COMError:  # it went away while we looked
            continue
    return found


def _message_box(hwnd):
    """The chat box in a window. Claude, Codex and Cursor all build theirs with ProseMirror."""
    try:
        boxes = [b for b in find_all(hwnd, "UIA_EditControlTypeId")[0]
                 if "ProseMirror" in (b.CurrentClassName or "")]
    except COMError:
        return None
    # With a split view or an open side chat there can be several; keep the focused one.
    return next((b for b in boxes if b.CurrentHasKeyboardFocus), boxes[0] if boxes else None)


def has_message_box(hwnd):
    return _message_box(hwnd) is not None


def focus_message_box(hwnd):
    """Put the cursor in a window's chat box. Returns whether it is there."""
    try:
        box = _message_box(hwnd)
        if box is None:
            return False
        if not box.CurrentHasKeyboardFocus:
            box.SetFocus()
        time.sleep(0.12)
        # Look it up again: while a page loads, the box can be swapped for a new one.
        box = _message_box(hwnd)
        return box is not None and bool(box.CurrentHasKeyboardFocus)
    except COMError:  # the box vanished while we looked at it
        return False


def press_button(button):
    _, U = _automation()
    button.GetCurrentPattern(U.UIA_InvokePatternId).QueryInterface(U.IUIAutomationInvokePattern).Invoke()


def open_link(link):
    """Open a link in whichever app it belongs to."""
    press(0xE8)  # lets the window that opens come to the front
    os.startfile(link)


sleep = time.sleep


def wait_for(check, timeout):
    end = time.monotonic() + timeout
    while True:
        result = check()
        if result or time.monotonic() > end:
            return result
        time.sleep(0.1)
