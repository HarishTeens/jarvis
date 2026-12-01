"""The operator's notes, as the agent can read them and hand them to a session. The notes
live in the browser's storage. An open Jarvis page sends them here, where they are held in
memory only, and forgotten when the page goes. A note is written to a file only when the
operator asks to send it to a session: in a folder of this run that only they can read,
which is removed when Jarvis stops."""

from __future__ import annotations

import re
import shutil
import tempfile
import uuid
from collections.abc import Hashable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .hub import HubError

NOTES = 500
NOTE_CHARS = 100_000
ALL_CHARS = 3_000_000
KEEP_FILES = 100  # of one run; the oldest go first


@dataclass(frozen=True)
class Note:
    id: str
    title: str
    text: str  # Markdown
    session: str  # the id of its session; empty: a general note
    session_title: str
    updated: float  # milliseconds, as the browser keeps it

    @property
    def name(self) -> str:
        return self.title.strip() or "Untitled"


def parse(sent: Any) -> list[Note]:
    """What a page sent, with anything that does not fit left out."""
    found: list[Note] = []
    room = ALL_CHARS
    for each in sent if isinstance(sent, list) else []:
        try:
            note = Note(
                id=str(each["id"])[:64],
                title=str(each["title"])[:300],
                text=str(each["text"])[:NOTE_CHARS],
                session=str(each.get("session") or "")[:64],
                session_title=str(each.get("session_title") or "")[:300],
                updated=float(each.get("updated") or 0),
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        room -= len(note.text) + len(note.title)
        if room < 0 or len(found) >= NOTES:
            break
        found.append(note)
    return found


class Notes:
    def __init__(self) -> None:
        self._pages: dict[Hashable, list[Note]] = {}  # each open page: its notes
        self._folder: Path | None = None
        self._files: list[Path] = []

    def keep(self, page: Hashable, sent: Any) -> None:
        self._pages[page] = parse(sent)

    def drop(self, page: Hashable) -> None:
        self._pages.pop(page, None)

    def all(self) -> list[Note]:
        """The notes of the open pages, the latest changed first."""
        if not self._pages:
            raise HubError(
                "No notes are in reach: they are in the browser. Ask the operator to open or "
                "reload the Jarvis page."
            )
        newest: dict[str, Note] = {}
        for notes in self._pages.values():
            for note in notes:
                if note.id not in newest or note.updated > newest[note.id].updated:
                    newest[note.id] = note
        return sorted(newest.values(), key=lambda n: n.updated, reverse=True)

    def get(self, note_id: str) -> Note:
        found = next((n for n in self.all() if n.id == note_id), None)
        if found is None:
            raise HubError("There is no note with that id. Use one from list_notes.")
        return found

    def write(self, note: Note) -> Path:
        """The note in a new temporary file, whole, for a session to read."""
        try:
            if self._folder is None or not self._folder.is_dir():
                self._folder = Path(tempfile.mkdtemp(prefix="jarvis-notes-"))  # mode 700
            slug = re.sub(r"[^a-z0-9]+", "-", note.name.lower()).strip("-")[:40] or "note"
            path = self._folder / f"{slug}-{uuid.uuid4().hex[:8]}.md"
            path.touch(mode=0o600, exist_ok=False)
            path.write_text(f"# {note.name}\n\n{note.text}\n", encoding="utf-8")
        except OSError as error:
            raise HubError(f"The note could not be written: {type(error).__name__}.") from None
        self._files.append(path)
        while len(self._files) > KEEP_FILES:
            self._files.pop(0).unlink(missing_ok=True)
        return path

    def close(self) -> None:
        if self._folder is not None:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._folder = None
        self._files = []
