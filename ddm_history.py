"""Undo and redo for the whole database (user, 2026-12-11): one shared history, whatever window made the change.

Each step is the database as it stood after a change, kept compressed (a big database is about 1.4 MB of JSON,
a few hundred KB compressed). ``DDMGUI.validate_all`` runs after every edit, so it records the steps; undo
puts the database back as it was one step earlier and every open window redraws from it.
"""
import zlib

# How many steps back undo can go.
HISTORY_LIMIT = 100


class History:
    """Database states, oldest first, with a position: undo moves back one, redo forward one."""

    def __init__(self, limit=HISTORY_LIMIT):
        self.limit = limit
        self._undo = []  # earlier states, compressed
        self._redo = []  # states undone, most recently undone last
        self._current = None  # the state now, compressed
        self._listeners = []

    def reset(self, state):
        """Start again from ``state`` (a new or loaded database): nothing to undo or redo."""
        self._undo, self._redo = [], []
        self._current = _pack(state)
        self._notify()

    def record(self, state):
        """The database is now ``state``. A change from the last step becomes a step to undo."""
        packed = _pack(state)
        if self._current is None:
            self._current = packed
            self._notify()
            return False
        if packed == self._current:
            return False
        self._undo.append(self._current)
        del self._undo[:-self.limit]
        self._redo = []
        self._current = packed
        self._notify()
        return True

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        """The state one step back, now current; ``None`` with nothing to undo."""
        if not self._undo:
            return None
        self._redo.append(self._current)
        self._current = self._undo.pop()
        self._notify()
        return _unpack(self._current)

    def redo(self):
        """The state one step forward again, now current; ``None`` with nothing to redo."""
        if not self._redo:
            return None
        self._undo.append(self._current)
        self._current = self._redo.pop()
        self._notify()
        return _unpack(self._current)

    def listen(self, callback):
        """Call ``callback()`` whenever what can be undone or redone changes."""
        self._listeners.append(callback)

    def forget(self, callback):
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify(self):
        for callback in list(self._listeners):
            callback()


class DraftHistory:
    """Undo and redo inside one window's unsaved draft (the section window), as plain snapshots."""

    def __init__(self, limit=HISTORY_LIMIT):
        self.limit = limit
        self._undo, self._redo = [], []

    def record(self, before):
        """``before`` is the draft just before a change."""
        if self._undo and self._undo[-1] == before:
            return
        self._undo.append(before)
        del self._undo[:-self.limit]
        self._redo = []

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self, now):
        if not self._undo:
            return None
        self._redo.append(now)
        return self._undo.pop()

    def redo(self, now):
        if not self._redo:
            return None
        self._undo.append(now)
        return self._redo.pop()


def _pack(state):
    return zlib.compress(state.encode("utf-8"), 1)


def _unpack(packed):
    return zlib.decompress(packed).decode("utf-8")
