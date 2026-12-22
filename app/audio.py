"""Microphone capture.

Opening a microphone takes about 0.2 s, which is enough to lose the first sound
("check" turns into "shake"). So the connection is prepared in advance and left
off: nothing is captured until a shortcut is pressed, and then it starts within
about 15 ms. Bluetooth microphones are the exception. Preparing one could switch
the headset to call quality, so those are only opened when needed.
"""
import logging
import threading
import time
import winreg

import numpy as np
import sounddevice as sd

RATE = 16000
CAPTURE_RATE = 48000
MAX_SECONDS = 600
DEVICES = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture"
log = logging.getLogger("keytalkie")


def _wasapi():
    for i, api in enumerate(sd.query_hostapis()):
        if "WASAPI" in api["name"]:
            return i, api
    raise RuntimeError("Windows audio isn't available.")


def microphones():
    index, _ = _wasapi()
    return [d["name"] for d in sd.query_devices() if d["hostapi"] == index and d["max_input_channels"]]


def _active_devices():
    """{id: (name, is_bluetooth)} for connected microphones, read from the registry."""
    found = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DEVICES) as root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            guid = winreg.EnumKey(root, i)
            try:
                with winreg.OpenKey(root, guid) as k:
                    if winreg.QueryValueEx(k, "DeviceState")[0] != 1:
                        continue
                with winreg.OpenKey(root, guid + r"\Properties") as p:
                    def prop(name):
                        try:
                            return str(winreg.QueryValueEx(p, name)[0])
                        except OSError:
                            return ""
                    name = f"{prop('{a45c254e-df1c-4efd-8020-67d146a850e0},2')} ({prop('{b3f8fa53-0004-438e-9003-51a46e139bfc},6')})"
                    bus = prop("{a45c254e-df1c-4efd-8020-67d146a850e0},24").upper()
                    found[guid.lower()] = (name, bus.startswith("BTH"))
            except OSError:
                continue
    return found


def _default_id():
    """Id of Windows' default microphone. The calling thread must have initialised COM."""
    import comtypes
    from ctypes import POINTER, c_int, c_wchar_p

    class IMMDevice(comtypes.IUnknown):
        _iid_ = comtypes.GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "Activate"),
                     comtypes.COMMETHOD([], comtypes.HRESULT, "OpenPropertyStore"),
                     comtypes.COMMETHOD([], comtypes.HRESULT, "GetId", (["out"], POINTER(c_wchar_p), "id"))]

    class IMMDeviceEnumerator(comtypes.IUnknown):
        _iid_ = comtypes.GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "EnumAudioEndpoints"),
                     comtypes.COMMETHOD([], comtypes.HRESULT, "GetDefaultAudioEndpoint",
                                        (["in"], c_int, "flow"), (["in"], c_int, "role"),
                                        (["out"], POINTER(POINTER(IMMDevice)), "device"))]

    enumerator = comtypes.CoCreateInstance(
        comtypes.GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IMMDeviceEnumerator, comtypes.CLSCTX_ALL)
    return enumerator.GetDefaultAudioEndpoint(1, 0).GetId().split(".")[-1].lower()


def to_16k(stereo):
    """Take the clearest channel and convert it, filtering so high sounds don't fold back as noise.

    Some microphone inputs carry only noise on their second channel, so channels are never mixed.
    """
    if not len(stereo):
        return np.zeros(0, np.float32)
    mono = stereo[:, int(np.argmax((stereo ** 2).mean(axis=0)))]
    taps = 193
    t = np.arange(taps) - (taps - 1) / 2
    cutoff = 0.5 / 3 * 0.94
    kernel = (2 * cutoff * np.sinc(2 * cutoff * t) * np.kaiser(taps, 9)).astype(np.float32)
    padded = np.concatenate([np.zeros(taps // 2, np.float32), mono, np.zeros(taps // 2, np.float32)])
    step = CAPTURE_RATE * 20
    parts = [np.convolve(padded[i:i + step + taps - 1], kernel, mode="valid")[::3]
             for i in range(0, len(mono), step)]
    return np.concatenate(parts).astype(np.float32)


class Recorder:
    def __init__(self):
        self.level = 0.0
        self.mic = None         # the microphone to use; None for Windows' default. Set it at any time
        self._opened_for = None  # the one the stream was opened for, which can be an earlier choice
        self.started = threading.Event()
        self._lock = threading.RLock()
        self._stream = None
        self._recording = False
        self._prepared = False
        self._signature = None
        self._blocks = []
        self._frames = 0
        self._loudest = 0.0
        self.last_loud_frame = 0
        self._last_loud_time = 0.0

    # --- keeping a connection ready ----------------------------------------
    def watch(self):
        """Background loop: prepare the microphone again whenever devices change."""
        import comtypes
        comtypes.CoInitializeEx(0)
        while True:
            try:
                with self._lock:
                    if not self._recording:
                        devices = _active_devices()
                        default = _default_id() if devices else None
                        signature = (self.mic, default, tuple(sorted(devices)))
                        if signature != self._signature:
                            self._signature = signature
                            self._close()
                            self._prepared = False
                            if self.mic:  # Bluetooth ones go by another name here, so "not found" counts as one
                                bluetooth = (self.mic, False) not in devices.values()
                            else:
                                bluetooth = devices.get(default, ("", True))[1]
                            if not bluetooth:
                                self._open()
                                self._prepared = True
                                log.info("microphone ready")
                            else:
                                log.info("microphone will open when needed")
            except Exception:
                log.exception("preparing the microphone")
            time.sleep(2)

    def _open(self):
        sd._terminate()  # makes PortAudio notice devices that came or went
        sd._initialize()
        index, api = _wasapi()
        device = next((i for i, d in enumerate(sd.query_devices())
                       if self.mic and d["hostapi"] == index and d["name"] == self.mic and d["max_input_channels"]),
                      api["default_input_device"])
        if device < 0:
            raise RuntimeError("No microphone found.")
        self._opened_for = self.mic
        self._stream = sd.InputStream(
            samplerate=CAPTURE_RATE, channels=min(2, sd.query_devices(device)["max_input_channels"]),
            dtype="float32", device=device, callback=self._on_audio,
            extra_settings=sd.WasapiSettings(auto_convert=True))

    def _close(self):
        stream, self._stream = self._stream, None
        if stream:
            try:
                stream.close()
            except sd.PortAudioError:
                log.exception("closing the microphone")

    # --- recording ----------------------------------------------------------
    def start(self, mic=None):
        with self._lock:
            self.mic = mic
            if self._opened_for != mic:
                self._close()
            self._blocks, self._frames, self.level = [], 0, 0.0
            self._loudest = 0.0
            self.last_loud_frame = 0
            self._last_loud_time = time.monotonic()
            self.started.clear()
            self._recording = True
            try:
                if self._stream:
                    try:
                        self._stream.start()
                        if self.started.wait(0.4):
                            return
                    except sd.PortAudioError:
                        pass
                    log.info("the prepared microphone had gone, opening it again")
                    self._close()
                self._open()
                self._stream.start()
            except Exception:
                self._recording = False
                self._signature = None
                self._close()
                raise

    def _on_audio(self, data, frames, _time, _status):
        if not self._recording:
            return
        if self._frames < MAX_SECONDS * CAPTURE_RATE:
            self._blocks.append(data.copy())
            self._frames += frames
            self.level = float(np.sqrt((data ** 2).mean(axis=0).max()))
            self._loudest = max(self._loudest, self.level)
            if self.level > max(self._loudest * 0.04, 0.0015):
                self.last_loud_frame = self._frames
                self._last_loud_time = time.monotonic()
        self.started.set()

    def quiet_for(self):
        """Seconds since speech was last heard."""
        return time.monotonic() - self._last_loud_time

    def wait_for_quiet(self, pause=0.15, longest=0.7):
        """Let the last word finish, as people let go slightly early. No wait if already quiet."""
        end = time.monotonic() + longest
        while self.quiet_for() < pause and time.monotonic() < end:
            time.sleep(0.01)

    def snapshot(self, from_frame=0):
        """(frame reached, 16 kHz audio from from_frame up to it) without stopping."""
        blocks = list(self._blocks)
        return sum(map(len, blocks)), cut(blocks, from_frame)

    def stop(self):
        """Stop, and return the recorded blocks."""
        with self._lock:
            was, self._recording = self._recording, False
            if not was:
                return []
            if self._stream:
                try:
                    self._stream.stop()
                except sd.PortAudioError:
                    self._close()
            if not self._prepared:
                self._close()  # lets a Bluetooth headset return to full quality
            elif not self._stream:
                self._signature = None  # have watch() prepare it again
            blocks, self._blocks = self._blocks, []
            self.level = 0.0
            return blocks


def cut(blocks, from_frame=0):
    """16 kHz audio from a list of recorded blocks, starting at from_frame."""
    kept, position = [], 0
    for block in blocks:
        position += len(block)
        if position > from_frame:
            kept.append(block[-(position - from_frame):] if position - len(block) < from_frame else block)
    return to_16k(np.concatenate(kept)) if kept else np.zeros(0, np.float32)


def has_speech(audio):
    """False for silence, such as a muted microphone."""
    size = RATE // 20
    n = len(audio) // size
    if n == 0:
        return False
    loud = np.sqrt((audio[:n * size].reshape(n, size) ** 2).mean(axis=1))
    return int((loud > 0.002).sum()) >= 2
