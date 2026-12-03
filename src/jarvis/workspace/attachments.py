"""Files the operator attaches to a message for a session. Each is saved on this computer, in
a folder only this user account can open, and the message tells the session where it is.
They stay for a month, so that a session opened again can still read them."""

from __future__ import annotations

import base64
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from loguru import logger

from .hub import HubError

MOST = 10  # files in one message
BYTES = 10_000_000  # of all of them; a request of the page has 16 MB
KEPT_SECONDS = 30 * 86400.0
NOTE = "Attached files, saved on this computer. Read them as the request needs:"


def parse(sent: Any) -> list[tuple[str, bytes]]:
    """What a page sent, as (name, content). Raises when any of it cannot go."""
    if not sent:
        return []
    if not isinstance(sent, list) or len(sent) > MOST:
        raise HubError(f"Not sent: at most {MOST} files with one message.")
    found, total = [], 0
    for each in sent:
        try:
            data = str(each["data"])
            if total + len(data) * 3 // 4 > BYTES + 2:
                raise HubError(f"Not sent: the files are over {BYTES // 1_000_000} MB.")
            content = base64.b64decode(data, validate=True)
            name = safe(str(each["name"]))
        except (KeyError, TypeError, ValueError):
            raise HubError("Not sent: a file was not understood.") from None
        total += len(content)
        found.append((name, content))
    return found


def safe(name: str) -> str:
    """A file name that stays in its folder and cannot add a line to the message."""
    name = re.sub(r"[^\w .()+-]", "_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    stem, dot, end = name.rpartition(".")
    if len(name) > 100:
        name = f"{stem[:80]}{dot}{end[:15]}" if dot else name[:100]
    return name or "file"


def save(folder: Path, files: list[tuple[str, bytes]]) -> list[Path]:
    """The files of one message, in a folder of their own."""
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(folder, 0o700)
        place = folder / uuid.uuid4().hex[:12]
        place.mkdir(mode=0o700)
        saved = []
        for name, content in files:
            path, stem, number = place / name, Path(name), 1
            while path.exists():  # two of one name
                number += 1
                path = place / f"{stem.stem}-{number}{stem.suffix}"
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(handle, "wb") as file:
                file.write(content)
            saved.append(path)
    except OSError as error:
        raise HubError(f"Not sent: the files were not saved: {type(error).__name__}.") from None
    return saved


def message(text: str, paths: list[Path]) -> str:
    listed = "\n".join(str(path) for path in paths)
    return f"{text.rstrip()}\n\n{NOTE}\n{listed}".lstrip()


def prune(folder: Path) -> None:
    """Removes what was attached more than a month ago."""
    try:
        for place in folder.iterdir() if folder.is_dir() else []:
            if place.is_dir() and time.time() - place.stat().st_mtime > KEPT_SECONDS:
                shutil.rmtree(place)
    except OSError as error:
        logger.warning("workspace: old attachments were not removed: {}", type(error).__name__)
