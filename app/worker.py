"""Speech-to-text helper process: Whisper large-v3-turbo on the graphics card.

The app starts this when you press the shortcut and closes it after a quiet
spell, which is what gives the memory back to Windows.

stdin : one JSON line {"bytes": n, "languages": ["en", "pt"]}, then n bytes of
        16 kHz mono float32 audio. It chooses between the languages given.
stdout: a first {"ready": true} line, then one line per request, such as
        {"parts": [["Hello.", "en"]]}
"""
import faulthandler
import json
import os
import re
import sys

import languages
import model

RATE = 16000
MAX_CHUNK_S = 28  # Whisper hears at most 30 seconds at a time
MIN_CHUNK_S = 15
MODEL = model.FOLDER
PHANTOMS = {"you", "thank you", "thanks for watching", "thank you for watching", "bye", "obrigado",
            "obrigada", "tchau", "legendas pela comunidade amara org", "gracias", "merci", "danke",
            "vielen dank", "grazie", "ご視聴ありがとうございました", "謝謝觀看", "谢谢观看"}
# These need about 9 tokens for each second of speech; some other scripts need far more.
COMPACT = {"en", "pt", "es", "fr", "de", "it", "nl"}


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
        self.np = np
        try:
            self.load(on_graphics_card=True)
        except Exception as exc:  # no suitable graphics card, or it is out of memory
            print("Using the processor instead:", exc, file=sys.stderr)
            self.load(on_graphics_card=False)

    def load(self, on_graphics_card):
        import onnx_asr
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        providers = ["CPUExecutionProvider"]
        if on_graphics_card:
            opts.enable_mem_pattern = False  # required by DirectML
            providers.insert(0, ("DmlExecutionProvider", {}))
        else:
            # The fuller optimisations fail on this model when it runs on the processor.
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        self.on_graphics_card = on_graphics_card
        self.model = onnx_asr.load_model(  # must be kept: DirectML crashes once it is released
            "onnx-community/whisper-large-v3-turbo", MODEL, quantization="fp16", sess_options=opts,
            providers=providers,
            # Turning sound into a spectrogram crashes on the graphics card, and is quick anyway.
            preprocessor_config={"sess_options": ort.SessionOptions(), "providers": ["CPUExecutionProvider"]})
        self.asr = self.model.asr
        tokens = self.asr._tokens
        self.language_ids = {code: tokens[f"<|{code}|>"] for code in languages.NAMES if f"<|{code}|>" in tokens}
        self.last_language = None
        self.transcribe(self.np.zeros(RATE, self.np.float32), ["en"], warm_up=True)

    def choose_language(self, scores, seconds, spoken):
        """Only ever pick between the languages you speak."""
        score = {code: float(scores[self.language_ids[code]]) for code in spoken}
        best = max(score, key=score.get)
        # A word or two can be a close call, so then stay with the language used last.
        last = self.last_language
        if seconds < 1.5 and last in score and score[best] - score[last] < 3:
            return last
        self.last_language = best
        return best

    def transcribe(self, audio, spoken, warm_up=False):
        """(text, language) for up to 30 seconds of audio, in one of the languages spoken."""
        np, asr = self.np, self.asr
        seconds = len(audio) / RATE
        heard = asr._encode(audio[None, :], np.array([len(audio)], np.int64))
        spoken = [code for code in spoken if code in self.language_ids] or ["en"]
        language = spoken[0]
        if len(spoken) > 1:
            start = np.array([[asr._bos_token_id]], np.int64)
            logits, _ = asr._decode(start, asr._create_state(), heard)
            language = self.choose_language(logits[0, -1], seconds, spoken)
        tokens = asr._transcribe_input.copy()
        tokens[:, 1] = self.language_ids[language]
        prompt = tokens.shape[1]
        # Nobody speaks faster than this; it stops a runaway repetition.
        rate = 9 if language in COMPACT else 30
        limit = 8 if warm_up else min(448, 24 + int(seconds * rate))
        state, confidence = asr._create_state(), []
        while tokens.shape[1] < limit:
            logits, state = asr._decode(tokens, state, heard)
            row = logits[0, -1].astype(np.float64)
            best = int(row.argmax())
            confidence.append(-float(np.log(np.exp(row - row[best]).sum())))
            if best == asr._eos_token_id:
                break
            tokens = np.hstack((tokens, [[best]]))
            extra = runaway(tokens[0, prompt:].tolist())
            if extra:
                tokens = tokens[:, :-extra]
                break
        text = str(asr._decode_tokens(tokens[0, prompt:]).text).strip()
        return "" if invented(text, sum(confidence) / max(1, len(confidence))) else text, language


def runaway(tokens):
    """Whisper can get stuck repeating itself. How many tokens to drop, keeping one copy."""
    for length in range(1, 13):
        times = 8 if length == 1 else 5
        if len(tokens) >= length * times and tokens[-length * times:] == tokens[-length:] * times:
            return length * (times - 1)
    return 0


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
    if "--check" in sys.argv:  # used when building: is everything it needs included?
        import numpy, onnx_asr, onnxruntime  # noqa: F401, E401
        from onnx_asr.preprocessors import preprocessor  # noqa: F401
        print("speech helper ok", onnxruntime.__version__, onnxruntime.get_available_providers())
        return
    faulthandler.enable()  # says where it was if it crashes; the app logs that if it was still loading
    out = sys.stdout
    sys.stdout = sys.stderr  # keep library prints out of the protocol
    import numpy as np

    def send(message):
        out.write(json.dumps(message) + "\n")
        out.flush()

    try:
        whisper = Whisper()
    except Exception as exc:
        send({"ready": False, "error": f"{type(exc).__name__}: {exc}"})
        return
    send({"ready": True, "graphics_card": whisper.on_graphics_card})
    margin = np.zeros(RATE // 5, np.float32)  # words right at the edge of a clip get misheard
    while True:
        head = sys.stdin.buffer.readline()
        if not head:
            return
        request = json.loads(head)
        raw = read_exact(sys.stdin.buffer, request["bytes"])
        if raw is None:
            return
        try:
            audio = np.frombuffer(raw, dtype=np.float32)
            send({"parts": [whisper.transcribe(np.concatenate([margin, p, margin]), request["languages"])
                            for p in split_audio(audio)]})
        except Exception as exc:
            send({"error": f"{type(exc).__name__}: {exc}"})


if __name__ == "__main__":
    main()
