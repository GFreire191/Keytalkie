"""Windows plumbing: global key hook, typing text, and finding Claude's message box."""
import ctypes
import ctypes.wintypes as wt
import os
import re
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


def claude_windows():
    """Claude desktop app windows, the most recently used first."""
    found = []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == "Chrome_WidgetWin_1" and process_name(hwnd) == "claude.exe":
                found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(visit), 0)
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


def _automation():
    """Windows' accessibility interface. The calling thread must have initialised COM."""
    import comtypes.client
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U
    return comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation), U


def _find_all(hwnd, control_type):
    uia, U = _automation()
    condition = uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, getattr(U, control_type))
    hits = uia.ElementFromHandle(hwnd).FindAll(U.TreeScope_Descendants, condition)
    return [hits.GetElement(i) for i in range(hits.Length)], U


def session_in(hwnd):
    """The session a Claude window is showing, as {"url", "title"}, or None."""
    try:
        return _read_session(hwnd)
    except COMError:  # the page changed or closed while we read it
        return None


def _read_session(hwnd):
    documents, U = _find_all(hwnd, "UIA_DocumentControlTypeId")
    for d in documents:
        url = str(d.GetCurrentPropertyValue(U.UIA_ValueValuePropertyId) or "").split("?")[0].split("#")[0]
        if url.startswith("https://claude.ai/"):
            title = re.sub(r"\s+[-\u2013\u2014]\s+Claude( Code)?$", "", d.CurrentName or "").strip()
            return {"url": url, "title": title or "Claude"}
    return None


def current_session(timeout=1.5):
    """The session showing in the Claude window you used last, or None."""
    def look():
        return next(filter(None, map(session_in, claude_windows())), None)
    return _wait_for(look, timeout) if claude_windows() else None


def can_reopen(session):
    """Whether this is a saved session, rather than a blank new one or a settings page."""
    return bool(session and re.fullmatch(r"https://claude\.ai/(epitaxy|chat)/[\w-]{8,}", session["url"]))


def window_showing(url):
    for hwnd in claude_windows():
        session = session_in(hwnd)
        if session and session["url"] == url:
            return hwnd
    return None


def message_box(hwnd):
    boxes = [b for b in _find_all(hwnd, "UIA_EditControlTypeId")[0]
             if "ProseMirror" in (b.CurrentClassName or "")]
    # With a split view or an open side chat there can be several; keep the focused one.
    return next((b for b in boxes if b.CurrentHasKeyboardFocus), boxes[0] if boxes else None)


def _wait_for(check, timeout):
    end = time.monotonic() + timeout
    while True:
        result = check()
        if result or time.monotonic() > end:
            return result
        time.sleep(0.1)


def focus_claude(session=None):
    """Put the cursor in Claude's message box, opening the given session if needed.

    Returns None, or what went wrong.
    """
    windows = claude_windows()
    if not windows and not can_reopen(session):
        return "The Claude app isn't open."
    if session:
        hwnd = window_showing(session["url"])
        if not hwnd:
            if not can_reopen(session):
                return "Claude is showing something else now."
            os.startfile("claude://" + session["url"].removeprefix("https://"))
            hwnd = _wait_for(lambda: window_showing(session["url"]), 15 if not windows else 8)
            if not hwnd:
                return "Couldn't open that session."
            time.sleep(0.4)  # the old message box can linger for a moment
    else:
        hwnd = windows[0]
    if not bring_forward(hwnd):
        return "Windows wouldn't switch to Claude."

    end = time.monotonic() + 6
    while time.monotonic() < end:
        try:
            box = message_box(hwnd)
            if box is not None:
                if not box.CurrentHasKeyboardFocus:
                    box.SetFocus()
                time.sleep(0.12)
                # Look it up again: while a page loads, the box can be swapped for a new one.
                box = message_box(hwnd)
                if box is not None and box.CurrentHasKeyboardFocus:
                    if session and (session_in(hwnd) or {}).get("url") != session["url"]:
                        return "Claude switched to another session."
                    return None
        except COMError:  # the box vanished while we looked at it
            pass
        time.sleep(0.1)
    return "Couldn't click into Claude's message box."


# Where Claude's own "start something new" links lead.
NEW_PAGES = {
    "code": ("claude://code/new", "https://claude.ai/epitaxy"),
    "chat": ("claude://claude.ai/new", "https://claude.ai/new"),
}
NEW_IN = "New session in "


def _project_buttons(hwnd):
    buttons, U = _find_all(hwnd, "UIA_ButtonControlTypeId")
    found = {}
    for b in buttons:
        try:
            name = b.CurrentName or ""
        except COMError:
            continue
        if name.startswith(NEW_IN):
            found.setdefault(name, b)
    return found, U


def projects():
    """Names of the projects and environments in Claude's sidebar, as on its "New session in" buttons."""
    for hwnd in claude_windows():
        found, _ = _project_buttons(hwnd)
        if found:
            return [name[len(NEW_IN):] for name in found if name != NEW_IN + "No folder"]
    return []


def open_new(target):
    """Open a new, empty session with the cursor in its box. Returns None, or what went wrong."""
    if target["where"] == "project":
        if not claude_windows():
            return "The Claude app isn't open."
        for hwnd in claude_windows():
            found, U = _project_buttons(hwnd)
            button = found.get(NEW_IN + target["project"])
            if button is not None:
                break
        else:
            return "That project isn't in Claude's sidebar."
        if not bring_forward(hwnd):
            return "Windows wouldn't switch to Claude."
        button.GetCurrentPattern(U.UIA_InvokePatternId).QueryInterface(U.IUIAutomationInvokePattern).Invoke()
        page = NEW_PAGES["code"][1]
    else:
        link, page = NEW_PAGES[target["where"]]
        press(0xE8)  # lets the window that opens come to the front
        os.startfile(link)
    shown = _wait_for(lambda: next((h for h in claude_windows()
                                    if (session_in(h) or {}).get("url") == page), None), 15)
    if not shown:
        return "Claude didn't open a new session."
    time.sleep(0.5)  # the previous page's box or project can linger for a moment
    return focus_claude({"url": page, "title": ""})
