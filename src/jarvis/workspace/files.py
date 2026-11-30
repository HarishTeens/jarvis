"""CSV files for the scratchpad. The agent finds a file by its name and asks for it to be
shown. The server reads it and draws the table: its cells never reach the agent, so a file
cannot tell the agent what to do, and its data stays on this computer.

Only .csv and .tsv files under a few folders are reached: Downloads, Desktop, Documents
and the folders of the open sessions. Hidden files and folders are left out."""

from __future__ import annotations

import csv
import html
import io
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .hub import HubError
from .scratch import CONTENT_CHARS

USUAL = ("Downloads", "Desktop", "Documents")
KINDS = (".csv", ".tsv")
SKIPPED = {"node_modules", "__pycache__", "venv", "Library"}
DEPTH = 6  # folders below a root
LOOKED_AT = 50_000  # entries in one search, so a huge folder cannot hold it up
FOUND = 20
BYTES = 20_000_000
ROWS = 500
COLUMNS = 50
CELL_CHARS = 300


def roots(folders: Iterable[str] = ()) -> list[Path]:
    """The folders that can be searched. The home folder, or one above it, is never one:
    a session that runs there must not open all of it."""
    home = Path.home().resolve()
    found: list[Path] = []
    for each in [*(home / name for name in USUAL), *map(Path, folders)]:
        path = each.expanduser().resolve()
        if path.is_dir() and path != home and path not in home.parents and path not in found:
            found.append(path)
    return found


def short(path: Path) -> str:
    home = Path.home().resolve()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def allowed(path: Path, within: list[Path]) -> bool:
    """True for a real path, with no links left in it, that may be read."""
    if path.suffix.lower() not in KINDS:
        return False
    return any(
        path.is_relative_to(root)
        and not any(
            part.startswith(".") or part in SKIPPED for part in path.relative_to(root).parts
        )
        for root in within
    )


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
    html: str
    rows: int  # under the header, in the file
    shown: int
    columns: int
    cut: bool  # columns or long cells were left out


def table(wanted: str, within: list[Path]) -> Table:
    """A file as an HTML table, its first line as the header. Every cell is escaped."""
    try:
        path = Path(wanted).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise HubError("There is no file at that path. Use a path from find_files.") from None
    if not path.is_file() or not allowed(path, within):
        raise HubError(
            "Only .csv and .tsv files in Downloads, Desktop, Documents or an open session's "
            "folder can be shown."
        )
    try:
        if path.stat().st_size > BYTES:
            raise HubError(f"That file is larger than {BYTES // 1_000_000} MB.")
        data = path.read_bytes()
    except PermissionError:
        raise HubError(
            "This computer does not let the app read that file. On a Mac, allow the terminal "
            "that runs Jarvis in System Settings, Privacy & Security, Files and Folders."
        ) from None
    except OSError as error:
        raise HubError(f"The file was not read: {type(error).__name__}.") from None
    if b"\0" in data and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise HubError("That file is not text.")
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = data.decode(encoding, errors="replace")
    delimiter = "\t" if path.suffix.lower() == ".tsv" else _delimiter(text)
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
    return _draw(path.name, header, kept, count, width)


def _delimiter(text: str) -> str:
    """The sign that splits the first line, outside quotes, into the most columns."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    return max(",;\t|", key=lambda sign: len(next(csv.reader([first], delimiter=sign), [])))


def _draw(name: str, header: list[str], rows: list[list[str]], count: int, width: int) -> Table:
    columns = min(width, COLUMNS)
    cut = width > COLUMNS

    def cells(line: list[str], tag: str) -> str:
        nonlocal cut
        drawn = []
        for i in range(columns):
            value = line[i] if i < len(line) else ""
            if len(value) > CELL_CHARS:
                value, cut = f"{value[:CELL_CHARS]}…", True
            drawn.append(f"<{tag}>{html.escape(value)}</{tag}>")
        return f"<tr>{''.join(drawn)}</tr>"

    start = (
        "<style>table{border-collapse:collapse;font-size:13px}th,td{border:1px solid #ccc;"
        "padding:4px 8px;text-align:left;vertical-align:top;white-space:pre-wrap}"
        "th{background:#eee;position:sticky;top:0}</style>"
    )
    head = f"<table><thead>{cells(header, 'th')}</thead><tbody>"
    # as many rows as the scratchpad takes, with room left for the line that counts them
    room = CONTENT_CHARS - len(start) - len(head) - 600
    body: list[str] = []
    for line in rows:
        drawn = cells(line, "td")
        if room < len(drawn):
            break
        room -= len(drawn)
        body.append(drawn)
    if room < 0:
        raise HubError("The first line of that file is too long to show.")
    note = f"{count} rows, {width} columns."
    if len(body) < count:
        note = f"The first {len(body)} of {count} rows, {width} columns."
    if cut:
        note += f" At most {COLUMNS} columns and {CELL_CHARS} characters in a cell are shown."
    page = f"{start}<p>{html.escape(note)}</p>{head}{''.join(body)}</tbody></table>"
    return Table(name, page, count, len(body), width, cut)
