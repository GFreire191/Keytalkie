"""Lists your Claude Code sessions, read from the Claude app's own files.

Only names, folders and dates are used, and nothing is ever written there. The
files aren't a documented interface, so everything else keeps working without them.
"""
import json
import os
from pathlib import Path

STORE = Path(os.environ.get("LOCALAPPDATA", "")) / "Claude-Data"
PREFIX = "https://claude.ai/epitaxy/"


def list_sessions():
    """[{"url", "title", "folder", "used"}], most recently used first, without archived ones."""
    found = {}
    for path in STORE.glob("*/claude-code-sessions/*/*/local_*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("isArchived") or not data.get("title"):
                continue
            found[data["sessionId"]] = {
                "url": PREFIX + data["sessionId"], "title": " ".join(data["title"].split()),
                "folder": data.get("originCwd") or data.get("cwd") or "", "used": data.get("lastActivityAt") or 0}
        except (OSError, ValueError, KeyError, AttributeError):
            continue
    return sorted(found.values(), key=lambda s: -s["used"])
