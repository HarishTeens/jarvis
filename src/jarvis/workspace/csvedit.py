"""Changes cells of a CSV file and leaves every other byte as it was. Only the text of an
edited cell is replaced: quoting, line ends, blank lines, a byte order mark and whatever
the screen does not show stay. A change is checked by reading the result again before it
is written, so a file whose form is not understood is never touched."""

from __future__ import annotations

import codecs
import csv
import io
import os
import re
import stat
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .hub import HubError

MARKS = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
NEWLINE = re.compile(r"\r\n|\r|\n")


@dataclass
class Record:
    """One line of the table: where each cell stands in the text, and where the line ends."""

    cells: list[tuple[int, int]] = field(default_factory=list)
    values: list[str] = field(default_factory=list)
    end: int = 0


def decode(data: bytes) -> tuple[str, bytes, str]:
    """The text, the byte order mark before it and the encoding. Raises ValueError when the
    bytes could not be written back as they are."""
    mark, encoding = next(((m, e) for m, e in MARKS if data.startswith(m)), (b"", "utf-8"))
    body = data[len(mark) :]
    text = body.decode(encoding)  # strict: a guessed letter would overwrite the real bytes
    if text.encode(encoding) != body:
        raise ValueError("the text does not encode back to the same bytes")
    return text, mark, encoding


def records(text: str, delimiter: str) -> list[Record]:
    """The lines that have cells, read as the csv module reads them. Blank lines are left
    out. Raises ValueError when the two readings differ."""
    # a cell: perhaps a quoted part, then whatever stands before the next sign or line end
    cell = re.compile(rf'(?:"([^"]*(?:""[^"]*)*)"?)?([^{re.escape(delimiter)}\r\n]*)')
    found: list[Record] = []
    at = 0
    while at < len(text):
        if line_end := NEWLINE.match(text, at):
            at = line_end.end()
            continue
        record = Record()
        while True:
            match = cell.match(text, at)
            assert match is not None  # every part of it may be empty
            quoted, rest = match.groups()
            record.cells.append(match.span())
            record.values.append((quoted or "").replace('""', '"') + rest)
            at = match.end()
            if not text.startswith(delimiter, at):
                break
            at += len(delimiter)
        record.end = at
        if line_end := NEWLINE.match(text, at):
            at = line_end.end()
        found.append(record)
    if [r.values for r in found] != _read(text, delimiter):
        raise ValueError("the form of the file is not understood")
    return found


def _read(text: str, delimiter: str) -> list[list[str]]:
    try:
        return [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if r]
    except csv.Error as error:
        raise ValueError(str(error)) from None


def _written(value: str, delimiter: str, quoted: bool, alone: bool) -> str:
    """A value as a cell. A cell that was quoted stays quoted. An empty cell alone on its
    line is quoted too, or the line would read as blank."""
    if quoted or any(s in value for s in (delimiter, '"', "\r", "\n")) or (alone and not value):
        doubled = value.replace('"', '""')
        return f'"{doubled}"'
    return value


def changed(text: str, delimiter: str, edits: dict[tuple[int, int], str]) -> str:
    """The text with cells changed. A cell is named by its row under the header, from 0,
    and its column. A cell past the end of a short line is added to that line."""
    found = records(text, delimiter)
    by_row: dict[int, dict[int, str]] = {}
    for (row, column), value in edits.items():
        by_row.setdefault(row, {})[column] = value
    width = max(len(r.values) for r in found) if found else 0
    expected = [list(r.values) for r in found]
    pieces: list[tuple[int, int, str]] = []
    for row, cells in by_row.items():
        if not (0 <= row < len(found) - 1) or not all(0 <= c < width for c in cells):
            raise HubError("A change names a cell that the file does not have.")
        record, values = found[row + 1], expected[row + 1]
        short = len(record.values)
        values.extend([""] * (max(cells) + 1 - short))
        for column, value in cells.items():
            values[column] = value
        alone = len(values) == 1
        for column, value in cells.items():
            if column < short:
                start, end = record.cells[column]
                quoted = text.startswith('"', start)
                pieces.append((start, end, _written(value, delimiter, quoted, alone)))
        if len(values) > short:
            added = [_written(v, delimiter, False, False) for v in values[short:]]
            pieces.append((record.end, record.end, delimiter + delimiter.join(added)))
    # from the end, so the places before stay right; at one place, what is added goes last
    for start, end, piece in sorted(pieces, reverse=True):
        text = text[:start] + piece + text[end:]
    if _read(text, delimiter) != expected:
        raise HubError("The change could not be written without changing other cells.")
    return text


def write(path: Path, data: bytes, before: bytes) -> None:
    """Puts `data` in the place of the file in one step, so it is never half written, and
    keeps its permissions. No backup is kept. Nothing is written when the file no longer
    holds `before`."""
    held = path.stat()
    if not os.access(path, os.W_OK):
        raise PermissionError(str(path))
    handle, name = tempfile.mkstemp(prefix=".jarvis-", suffix=".part", dir=path.parent)
    part = Path(name)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        part.chmod(stat.S_IMODE(held.st_mode))
        if path.read_bytes() != before:
            raise HubError("The file changed while it was being saved. Nothing was written.")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
