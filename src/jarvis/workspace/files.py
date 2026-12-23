"""CSV files for the scratchpad. The agent finds a file by its name and asks for it to be
shown. The server reads it and hands the table to the GUI: its cells never reach the agent,
so a file cannot tell the agent what to do, and its data stays on this computer.

Only .csv and .tsv files are reached, anywhere on this computer. Hidden files and folders
and libraries are left out. A search starts in Downloads, Desktop, Documents and the folders
of the open sessions, then goes through the rest of the home folder."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from . import csvedit
from .hub import HubError
from .scratch import TABLE_CHARS

USUAL = ("Downloads", "Desktop", "Documents")
KINDS = (".csv", ".tsv")
SKIPPED = {"node_modules", "__pycache__", "venv", "Library"}
DEPTH = 6  # folders below a root
LOOKED_AT = 50_000  # entries in one search, so a huge folder cannot hold it up
FOUND = 20
BYTES = 20_000_000
ROWS = 5000
EDITS = 5000  # in one save
EDIT_CHARS = 50_000  # of one new value
COLUMNS = 50
CELL_CHARS = 300


def roots(folders: Iterable[str] = ()) -> list[Path]:
    """The folders that are searched: the usual ones and the open sessions' first, then the
    rest of the home folder."""
    home = Path.home().resolve()
    found: list[Path] = []
    for each in [*(home / name for name in USUAL), *map(Path, folders), home]:
        path = each.expanduser().resolve()
        if path.is_dir() and path != Path(path.anchor) and path not in found:
            found.append(path)
    return [r for r in found if r not in home.parents]


def short(path: Path) -> str:
    home = Path.home().resolve()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def allowed(path: Path, within: list[Path] | None = None) -> bool:
    """True for a real path, with no links left in it, that may be read: a .csv or .tsv
    file anywhere on this computer, unless it is in a hidden folder, a library or the like."""
    if path.suffix.lower() not in KINDS:
        return False
    return not any(part.startswith(".") or part in SKIPPED for part in path.parts[1:])


def find(query: str, within: list[Path]) -> list[tuple[Path, float, int]]:
    """Files whose path has every word of the query, the latest changed first, each with
    the time it changed and its size."""
    words = query.lower().split()
    found: dict[Path, tuple[float, int]] = {}
    looked = 0
    for root in within:
        for folder, folders, names in os.walk(root):  # links to folders are not followed
            depth = len(Path(folder).relative_to(root).parts)
            folders[:] = sorted(
                f for f in folders if depth < DEPTH and not f.startswith(".") and f not in SKIPPED
            )
            looked += len(folders) + len(names)
            for name in names:
                if not name.lower().endswith(KINDS):
                    continue
                path = Path(folder, name)
                if not all(word in short(path).lower() for word in words):
                    continue
                try:
                    real = path.resolve(strict=True)
                    held = real.stat()
                except OSError:
                    continue
                if allowed(real, within):
                    found[real] = (held.st_mtime, held.st_size)
            if looked > LOOKED_AT:
                break
    latest = sorted(found.items(), key=lambda each: each[1][0], reverse=True)[:FOUND]
    return [(path, changed, size) for path, (changed, size) in latest]


@dataclass(frozen=True)
class Table:
    name: str
    content: str  # the columns and rows, as JSON
    rows: int  # under the header, in the file
    shown: int
    columns: int
    cut: bool  # columns or long cells were left out
    path: str = ""  # of the file, for a save


def _load(wanted: str, within: list[Path]) -> tuple[Path, bytes]:
    try:
        path = Path(wanted).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise HubError("There is no file at that path. Use a path from find_files.") from None
    if not path.is_file() or not allowed(path, within):
        raise HubError("Only .csv and .tsv files outside hidden folders can be shown.")
    try:
        if path.stat().st_size > BYTES:
            raise HubError(f"That file is larger than {BYTES // 1_000_000} MB.")
        return path, path.read_bytes()
    except PermissionError:
        raise HubError(
            "This computer does not let the app read that file. On a Mac, allow the terminal "
            "that runs Jarvis in System Settings, Privacy & Security, Files and Folders."
        ) from None
    except OSError as error:
        raise HubError(f"The file was not read: {type(error).__name__}.") from None


def _text(data: bytes) -> str:
    if b"\0" in data and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise HubError("That file is not text.")
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    return data.decode(encoding, errors="replace")


def _sign(path: Path, text: str) -> str:
    return "\t" if path.suffix.lower() == ".tsv" else _delimiter(text)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def table(wanted: str, within: list[Path]) -> Table:
    """A file as a table for the GUI, its first line as the header. The GUI draws each
    cell as plain text."""
    path, data = _load(wanted, within)
    return _table(path, data)


def _table(path: Path, data: bytes) -> Table:
    text = _text(data)
    delimiter = _sign(path, text)
    try:
        lines = (line for line in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
        header = next((line for line in lines if line), None)
        if header is None:
            raise HubError("That file is empty.")
        kept: list[list[str]] = []
        count, width = 0, len(header)
        for line in lines:
            if not line:
                continue
            count += 1
            width = max(width, len(line))
            if len(kept) < ROWS:
                kept.append(line)
    except csv.Error:
        raise HubError("That file could not be read as CSV.") from None
    return _pack(path, header, kept, count, width, digest(data), _locked(path, data, delimiter))


def _locked(path: Path, data: bytes, delimiter: str) -> str:
    """Why the file cannot be edited; empty when it can."""
    try:
        text, _, _ = csvedit.decode(data)
    except ValueError:
        return "its text is not UTF-8 or UTF-16, so saving could damage it"
    try:
        csvedit.records(text, delimiter)
    except ValueError:
        return "its form is unusual, so saving could damage it"
    return "" if os.access(path, os.W_OK) else "the file is read-only"


def _unchanged(wanted: str, seen: str, within: list[Path]) -> tuple[Path, bytes]:
    """The file as it was shown. Raises when it changed since."""
    path, data = _load(wanted, within)
    if str(path) != wanted or digest(data) != seen:
        raise HubError(
            "The file changed since it was shown, so nothing was saved. Show it again, then "
            "make your changes there."
        )
    return path, data


def cell(wanted: str, seen: str, row: int, column: int, within: list[Path]) -> str:
    """The whole text of a cell that the table shows cut."""
    path, data = _unchanged(wanted, seen, within)
    text = _text(data)
    rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=_sign(path, text)) if r]
    if not (0 <= row < len(rows) - 1) or column < 0:
        raise HubError("The file does not have that cell.")
    line = rows[row + 1]
    return line[column] if column < len(line) else ""


def save(wanted: str, seen: str, edits: list[list[object]], within: list[Path]) -> Table:
    """Writes changed cells into the file, over it, with no backup. Each edit is the row
    under the header from 0, the column and the new text. Gives the table as saved."""
    changes: dict[tuple[int, int], str] = {}
    for each in edits:
        match each:
            case [int(row), int(column), str(value)] if len(value) <= EDIT_CHARS:
                if "\0" in value or not (0 <= row < ROWS and 0 <= column < COLUMNS):
                    raise HubError("A change cannot be saved.")
                changes[row, column] = value
            case _:
                raise HubError("A change cannot be saved.")
    if not changes or len(changes) > EDITS:
        raise HubError(f"A save takes 1 to {EDITS} changed cells.")
    path, data = _unchanged(wanted, seen, within)
    if reason := _locked(path, data, _sign(path, _text(data))):
        raise HubError(f"This file cannot be edited: {reason}.")
    text, mark, encoding = csvedit.decode(data)
    delimiter = _sign(path, text)
    try:
        new = mark + csvedit.changed(text, delimiter, changes).encode(encoding)
    except UnicodeError:
        raise HubError("A new value has a character that cannot be saved.") from None
    except ValueError:
        raise HubError("The change could not be written safely. Nothing was saved.") from None
    if len(new) > BYTES:
        raise HubError(f"The file would be larger than {BYTES // 1_000_000} MB.")
    # the separator is found from the first line: it must be found the same way next time
    if _sign(path, _text(new)) != delimiter:
        raise HubError("The change would make the separator unclear. Nothing was saved.")
    saved = _table(path, new)  # before the write: a table that cannot be shown is not saved
    try:
        csvedit.write(path, new, data)
    except PermissionError:
        raise HubError("The file or its folder does not allow writing.") from None
    except OSError as error:
        raise HubError(f"Not saved: {type(error).__name__}.") from None
    return saved


def _delimiter(text: str) -> str:
    """The sign that splits the first line, outside quotes, into the most columns."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    return max(",;\t|", key=lambda sign: len(next(csv.reader([first], delimiter=sign), [])))


def _pack(
    path: Path,
    header: list[str],
    rows: list[list[str]],
    count: int,
    width: int,
    seen: str,
    locked: str,
) -> Table:
    columns = min(width, COLUMNS)
    cut = width > COLUMNS

    def cells(line: list[str], long: list[int]) -> list[str]:
        nonlocal cut
        kept = []
        for i in range(columns):
            value = line[i] if i < len(line) else ""
            if len(value) > CELL_CHARS:
                value, cut = f"{value[:CELL_CHARS]}…", True
                long.append(i)
            kept.append(value)
        return kept

    head = cells(header, [])
    long: list[list[int]] = []  # [row, column] of the cells that are shown cut
    # as many rows as the scratchpad takes, with room left for what is around them
    room = TABLE_CHARS - len(json.dumps(head)) - 400
    if room < 0:
        raise HubError("The first line of that file is too long to show.")
    body: list[list[str]] = []
    for line in rows:
        marked: list[int] = []
        packed = cells(line, marked)
        size = len(json.dumps(packed)) + 2 + 12 * len(marked)
        if room < size:
            break
        long += [[len(body), column] for column in marked]
        room -= size
        body.append(packed)
    held = {"columns": head, "rows": body, "total": count, "cut": cut}
    content = json.dumps(held | {"long": long, "digest": seen, "locked": locked})
    return Table(path.name, content, count, len(body), width, cut, str(path))
