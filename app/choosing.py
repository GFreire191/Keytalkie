"""Choosing the keys for a shortcut.

begin() with a shortcut's id, or with the Destination of a new one. Then give captured() every
combination pressed: it either saves the keys, or says what is wrong with them and keeps waiting.
A new shortcut is only saved once it has keys. All of this happens on the window's thread.
"""
import apps
import keys
from destinations import Destination


def short(text, limit):
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def title_of(shortcut):
    to = shortcut.destination
    if to.kind == "cursor":
        return "Type where my cursor is"
    if to.kind == "showing":
        app = apps.get(to.app)
        return f"Type into the {app.name} {app.noun} showing"
    return to.title


class KeyChooser:
    def __init__(self, settings, listen):
        """listen(True) sends every key press here, hidden from other apps, until listen(False)."""
        self.settings, self.listen = settings, listen
        self.choosing = None  # a shortcut's id, a new one's Destination, or None

    def begin(self, what):
        if isinstance(what, Destination):
            have = self.settings.going_to(what)  # never two shortcuts to the same place
            what = have.id if have else what
        self.choosing = what
        self.listen(True)

    def cancel(self):
        if self.choosing is not None:
            self.choosing = None
            self.listen(False)

    def captured(self, combo):
        """Returns what is wrong with these keys, or None if they were saved."""
        if self.choosing is None:  # pressed just before it was cancelled
            return None
        problem = keys.problem_with(combo)
        if problem:
            return problem
        taken = next((s for s in self.settings.shortcuts if s.id != self.choosing and set(s.keys) == set(combo)), None)
        if taken:
            return f"“{short(title_of(taken), 50)}” already uses {keys.describe(combo)}."
        what = self.choosing
        self.cancel()
        if isinstance(what, Destination):
            self.settings.add(what, sorted(combo))
        else:
            self.settings.give_keys(what, sorted(combo))
        return None
