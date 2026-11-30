"""Jarvis was voice-relay. Its first start copies the settings, boards, chat and recordings
of voice-relay to the new config folder. The old folder is not changed: it is the backup,
and an installed voice-relay keeps using it."""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path

DONE = ".copied-from-voice-relay"
OLD_PREFIX, NEW_PREFIX = "VOICE_RELAY_", "JARVIS_"
OLD_MARKER, NEW_MARKER = "<!-- voice-relay: ", "<!-- jarvis: "


def migrate(env: Mapping[str, str] = os.environ, home: Path | None = None) -> bool:
    """Copies once, and only to the default folder. What the new folder has already stays.
    Gives True when it copied. Raises OSError when the copy fails, so that Jarvis never
    starts with half of the settings; the next start tries again."""
    config = (home or Path.home()) / ".config"
    old, new = config / "voice-relay", config / "jarvis"
    if env.get("JARVIS_HOME") or not old.is_dir() or (new / DONE).exists():
        return False
    new.mkdir(parents=True, exist_ok=True, mode=0o700)
    _copy(old, new)
    (new / DONE).touch()
    print(f"jarvis: copied your voice-relay settings and data to {new}")
    return True


def _copy(old: Path, new: Path) -> None:
    for source in old.iterdir():
        target = new / source.name
        if source.is_dir():
            if not target.exists():
                target.mkdir(mode=source.stat().st_mode & 0o777)
            _copy(source, target)
        elif source.suffix != ".log" and not target.exists():
            part = target.with_name(target.name + ".part")
            shutil.copy2(source, part)  # keeps the mode, so that keys stay private
            if source.name == ".env":
                _rewrite(part, rf"(?m)^(\s*(?:export\s+)?){OLD_PREFIX}", rf"\g<1>{NEW_PREFIX}")
            elif source.name == "prompt.md":
                _rewrite(part, f"^{re.escape(OLD_MARKER)}", NEW_MARKER)
            part.replace(target)


def _rewrite(path: Path, pattern: str, replacement: str) -> None:
    path.write_text(re.sub(pattern, replacement, path.read_text(encoding="utf-8")), "utf-8")
