"""How much the agent hears about each worker, and the short progress digests of those it
hears in full. The filtering is here, in code: what a level leaves out never wakes the agent.
Approvals, questions and failures are not filtered at all."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from loguru import logger

LEVELS = ("all", "finishes", "quiet")
EVERY = "all"  # the session id that stands for every session
DIGEST_SECONDS = 30.0
KEPT_STEPS = 8  # of each session, the newest
STEP_CHARS = 300


class Notify:
    def __init__(
        self,
        send: Callable[[dict[str, list[str]]], None],
        path: Path | None = None,  # where the levels are kept between runs
        seconds: float = DIGEST_SECONDS,
    ) -> None:
        self._send, self._path, self._seconds = send, path, seconds
        self._default, self._levels = "all", {}
        self._steps: dict[str, list[str]] = {}  # session id: progress not yet sent
        self._timer: asyncio.Task[None] | None = None
        if path is not None:
            self._load(path)

    def level(self, session_id: str) -> str:
        return self._levels.get(session_id, self._default)

    def set(self, session_id: str, level: str) -> None:
        if level not in LEVELS:
            raise ValueError(f"level: expected one of {', '.join(LEVELS)}, got {level!r}.")
        if session_id == EVERY:
            self._default, self._levels = level, {}
        else:
            self._levels[session_id] = level
        for waiting in list(self._steps):
            if self.level(waiting) != "all":
                del self._steps[waiting]
        self._save()

    def progress(self, session_id: str, blocks: list[dict[str, Any]]) -> None:
        """A message of a turn that still runs. At most one digest goes out each period, and
        none while nothing happens."""
        if self.level(session_id) != "all":
            return
        text = " ".join(b["text"] for b in blocks if b["type"] == "text").strip()
        tools = ", ".join(b["name"] for b in blocks if b["type"] == "tool")
        step = " ".join(part for part in (text[:STEP_CHARS], tools and f"[tools: {tools}]") if part)
        if not step:
            return
        steps = self._steps.setdefault(session_id, [])
        steps.append(step)
        del steps[:-KEPT_STEPS]
        if self._timer is None or self._timer.done():
            self._timer = asyncio.create_task(self._later())

    def drop(self, session_id: str) -> None:
        """The turn ended: its final answer says more than its steps."""
        self._steps.pop(session_id, None)

    async def _later(self) -> None:
        await asyncio.sleep(self._seconds)
        self._timer = None
        steps, self._steps = self._steps, {}
        if steps:
            self._send(steps)

    def close(self) -> None:
        if self._timer is not None:
            self._timer.cancel()

    def _load(self, path: Path) -> None:
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved["default"] in LEVELS:
                self._default = saved["default"]
            self._levels = {k: v for k, v in saved["sessions"].items() if v in LEVELS}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            logger.warning("workspace: notify levels were not read: {}", type(error).__name__)

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            data = {"default": self._default, "sessions": self._levels}
            self._path.write_text(json.dumps(data), encoding="utf-8")
        except OSError as error:
            logger.warning("workspace: notify levels were not saved: {}", type(error).__name__)
