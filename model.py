"""Downloads the speech model the first time, and checks every file.

It can be stopped and continued. Run this file on its own to download the model
from a terminal.
"""
import hashlib
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

FOLDER = Path.home() / ".micai-orchestrator" / "whisper"
SOURCE = ("https://huggingface.co/onnx-community/whisper-large-v3-turbo/resolve/"
          "360ebcde2559d60bb474678be3c1de9ef347d01a/")
FILES = {  # name: (size in bytes, SHA-256)
    "config.json": (1332, "35cd83669f75bc2867f3b3a4461850392d5e308cd6ea951c3700539883c28df1"),
    "generation_config.json": (3897, "16f95291d2f47c944d3c2b19390bba7965666555c1ea2a0bdc850d1fab45612f"),
    "preprocessor_config.json": (340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
    "vocab.json": (1036558, "e2aa043ef015641d363d8288e7c241c85e36a5c761fb303598e0710233344387"),
    "added_tokens.json": (34648, "3c51f66c4c21f9e126970078f11ae77a78c74aee8df606ee9daba86e467108e0"),
    "onnx/decoder_model_merged_fp16.onnx": (
        344227339, "fdf10afca73a0c7bf87286cfb96cf7028a9edbc9bb02512509a526f95b126c9d"),
    "onnx/encoder_model_fp16.onnx": (
        1274342603, "fdadc70836e6b028fd5e580417c312208dad073d2d01e509e2d127c1373399d8"),
}
TOTAL = sum(size for size, _ in FILES.values())
CHUNK = 1 << 20


class Stopped(Exception):
    pass


def ready():
    """Whether every file is there. Contents were checked when they were downloaded."""
    return all((FOLDER / name).is_file() and (FOLDER / name).stat().st_size == size
               for name, (size, _) in FILES.items())


def download(progress=lambda done, total: None, stop=None):
    """Fetch what's missing. progress(bytes so far, bytes in all) is called as it goes."""
    stop = stop or threading.Event()
    done = 0
    for name, (size, digest) in FILES.items():
        target = FOLDER / name
        if not (target.is_file() and target.stat().st_size == size):
            _fetch(name, target, size, digest, lambda n, base=done: progress(base + n, TOTAL), stop)
        done += size
        progress(done, TOTAL)


def _fetch(name, target, size, digest, progress, stop):
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0
    check = hashlib.sha256()
    if have:
        with part.open("rb") as f:
            while block := f.read(CHUNK):
                check.update(block)
    if have < size:
        request = urllib.request.Request(SOURCE + name, headers={"Range": f"bytes={have}-"} if have else {})
        with urllib.request.urlopen(request, timeout=30) as reply, part.open("ab" if have else "wb") as f:
            if have and reply.status != 206:  # the server started again from the beginning
                f.truncate(0)
                have, check = 0, hashlib.sha256()
            while block := reply.read(CHUNK):
                if stop.is_set():
                    raise Stopped
                f.write(block)
                check.update(block)
                have += len(block)
                progress(have)
    if have < size:
        raise OSError("The download was cut short.")
    if have != size or check.hexdigest() != digest:
        part.unlink()
        raise OSError(f"{name} arrived damaged. Please try again.")
    part.replace(target)


if __name__ == "__main__":
    if ready():
        print("The speech model is already here.")
    else:
        print(f"Downloading the speech model ({TOTAL / 1e9:.1f} GB).")
        shown = [-1]

        def show(done, total):
            percent = done * 100 // total
            if percent >= shown[0] + 5:
                shown[0] = percent
                print(f"  {percent}%", flush=True)
        try:
            download(show)
        except (OSError, urllib.error.URLError) as exc:
            sys.exit(f"The download didn't finish: {exc} Run this again to continue.")
        print("The speech model is ready.")
