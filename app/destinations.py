"""Where a dictation's words can go."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Destination:
    kind: str          # "cursor", "showing" (the chat an app is showing), "chat" (a chosen one) or "new"
    app: str = None    # which chat app, by its key; none for the cursor
    title: str = ""
    url: str = None    # which chat, for "chat"
    where: str = None  # for "new": "code", "chat" or "project"
    project: str = None

    def same_place(self, other):
        """Whether words would go to the same place, whatever its title is now."""
        return self._place() == other._place()

    def _place(self):
        return self.kind, self.app, self.url, self.where, self.project


CURSOR = Destination("cursor")
