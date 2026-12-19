"""The folder in your user folder that holds the settings, the log and the speech model."""
from pathlib import Path

NEW = Path.home() / ".keytalkie"
OLD = Path.home() / ".micai-orchestrator"  # the app's name in version 1.0.0


def adopt():
    """Carry on with the folder from version 1.0.0, so nothing is lost or downloaded again."""
    if OLD.is_dir() and not NEW.exists():
        try:
            OLD.rename(NEW)
        except OSError:  # something has it open; keep using it, and try again next time
            pass


def folder():
    return OLD if OLD.is_dir() and not NEW.exists() else NEW
