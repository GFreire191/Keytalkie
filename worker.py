"""Speech-to-text helper process: Whisper large-v3-turbo on the graphics card.

The app starts this when you press the shortcut and closes it after a quiet
spell, which is what gives the memory back to Windows.

stdin : 4-byte length, 2-byte language ("en", "pt" or "??" to choose between them),
        then that many bytes of 16 kHz mono float32 audio
stdout: one JSON line per request, after a first {"ready": true} line
"""
import json
import os
import re
import struct
import sys
from pathlib import Path

RATE = 16000
MAX_CHUNK_S = 28  # Whisper hears at most 30 seconds at a time
MIN_CHUNK_S = 15
LANGUAGES = ("en", "pt")
MODEL = Path.home() / ".micai-orchestrator" / "whisper"
PHANTOMS = {"you", "thank you", "thanks for watching", "thank you for watching", "bye", "obrigado",
            "obrigada", "tchau", "legendas pela comunidade amara org"}


def split_audio(audio):
    """Cut long recordings at their quietest moments."""
    import numpy as np
    parts = []
    win = int(RATE * 0.3)
    while len(audio) > MAX_CHUNK_S * RATE:
        lo, hi = MIN_CHUNK_S * RATE, MAX_CHUNK_S * RATE
        power = np.convolve(audio[lo:hi] ** 2, np.ones(win) / win, mode="valid")[::160]
        cut = lo + int(np.argmin(power)) * 160 + win // 2
        parts.append(audio[:cut])
        audio = audio[cut:]
    parts.append(audio)
    return parts


class Whisper:
    def __init__(self):
        os.environ["HF_HUB_OFFLINE"] = "1"
        import numpy as np
        import onnx_asr
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.enable_mem_pattern = False  # required for graphics cards through DirectML
        opts.log_severity_level = 3
        model = onnx_asr.load_model(
            "onnx-community/whisper-large-v3-turbo", MODEL, quantization="fp16", sess_options=opts,
            providers=[("DmlExecutionProvider", {}), "CPUExecutionProvider"],
            # Turning sound into a spectrogram crashes on the graphics card, and is quick anyway.
            preprocessor_config={"sess_options": ort.SessionOptions(), "providers": ["CPUExecutionProvider"]})
        self.model = model  # must be kept: the graphics runtime crashes once it is released
        self.np, self.asr = np, model.asr
        tokens = self.asr._tokens
        self.language_ids = {code: tokens[f"<|{code}|>"] for code in LANGUAGES}
        self.last_language = None
        self.transcribe(np.zeros(RATE, np.float32), "en", warm_up=True)

    def choose_language(self, scores, seconds):
        """Only ever pick between the languages you speak."""
        english, portuguese = (float(scores[self.language_ids[c]]) for c in LANGUAGES)
        # A word or two can be a close call, so then stay with the language used last.
        if seconds < 1.5 and abs(english - portuguese) < 3 and self.last_language:
            return self.last_language
        self.last_language = "en" if english >= portuguese else "pt"
        return self.last_language

    def transcribe(self, audio, language=None, warm_up=False):
        np, asr = self.np, self.asr
        seconds = len(audio) / RATE
        heard = asr._encode(audio[None, :], np.array([len(audio)], np.int64))
        if language not in self.language_ids:
            start = np.array([[asr._bos_token_id]], np.int64)
            logits, _ = asr._decode(start, asr._create_state(), heard)
            language = self.choose_language(logits[0, -1], seconds)
        tokens = asr._transcribe_input.copy()
        tokens[:, 1] = self.language_ids[language]
        prompt = tokens.shape[1]
        # Nobody says more than about 9 tokens a second; this stops a runaway repetition.
        limit = 8 if warm_up else min(448, 24 + int(seconds * 9))
        state, confidence = asr._create_state(), []
        while tokens.shape[1] < limit:
            logits, state = asr._decode(tokens, state, heard)
            row = logits[0, -1].astype(np.float64)
            best = int(row.argmax())
            confidence.append(-float(np.log(np.exp(row - row[best]).sum())))
            if best == asr._eos_token_id:
                break
            tokens = np.hstack((tokens, [[best]]))
        text = str(asr._decode_tokens(tokens[0, prompt:]).text).strip()
        return "" if invented(text, sum(confidence) / max(1, len(confidence))) else text


def invented(text, confidence):
    """Whisper makes up words when it hears only noise, but it isn't sure of them."""
    plain = re.sub(r"[\W_]+", " ", text).strip().lower()
    if not plain or re.fullmatch(r"[*\[(].*[*\])]", text):
        return True
    return confidence < -1.45 or (plain in PHANTOMS and confidence < -0.55)


def read_exact(stream, n):
    data = b""
    while len(data) < n:
        piece = stream.read(n - len(data))
        if not piece:
            return None
        data += piece
    return data


def main():
    out = sys.stdout
    sys.stdout = sys.stderr  # keep library prints out of the protocol
    import numpy as np

    def send(message):
        out.write(json.dumps(message) + "\n")
        out.flush()

    try:
        model = Whisper()
    except Exception as exc:
        send({"ready": False, "error": f"{type(exc).__name__}: {exc}"})
        return
    send({"ready": True})
    margin = np.zeros(RATE // 5, np.float32)  # words right at the edge of a clip get misheard
    while True:
        head = read_exact(sys.stdin.buffer, 6)
        if head is None:
            return
        size, language = struct.unpack("<I2s", head)
        raw = read_exact(sys.stdin.buffer, size)
        if raw is None:
            return
        try:
            audio = np.frombuffer(raw, dtype=np.float32)
            texts = [model.transcribe(np.concatenate([margin, p, margin]), language.decode())
                     for p in split_audio(audio)]
            send({"text": " ".join(t for t in texts if t)})
        except Exception as exc:
            send({"error": f"{type(exc).__name__}: {exc}"})


if __name__ == "__main__":
    main()
