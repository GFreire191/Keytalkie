"""Stands in for worker.py: the same messages, but no model.

python fake_worker.py FOLDER [plan...]   One word of the plan is used per start:
    ok            answer with the seconds of sound received
    slow          the same, after a second and a half
    crash         close while writing
    error         answer with an error
    hang          never answer
    no-model      fail to load
    crash-load    close while loading, saying why
    hang-load     never finish loading
    no-card       load, but without a graphics card
Starts beyond the plan are ok. FOLDER collects one file per start.
"""
import json
import sys
import time
import uuid
from pathlib import Path

folder, plan = Path(sys.argv[1]), sys.argv[2:]
start = len(list(folder.iterdir()))
(folder / uuid.uuid4().hex).touch()
does = plan[start] if start < len(plan) else "ok"


def send(message):
    print(json.dumps(message), flush=True)


if does == "no-model":
    send({"ready": False, "error": "no model"})
    sys.exit()
if does == "crash-load":
    sys.exit("out of memory")
if does == "hang-load":
    time.sleep(60)
send({"ready": True, "graphics_card": does != "no-card"})
while head := sys.stdin.buffer.readline():
    request = json.loads(head)
    sound = sys.stdin.buffer.read(request["bytes"])
    if does == "crash":
        sys.exit("something about the sound")
    if does == "hang":
        time.sleep(60)
    if does == "slow":
        time.sleep(1.5)
    send({"error": "out of memory"} if does == "error" else
         {"parts": [[f"{len(sound) // 4 / 16000:.0f}s", request["languages"][0]]]})
