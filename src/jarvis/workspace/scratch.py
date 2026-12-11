"""The scratchpad: what the agent shows beside the chats when speech will not do. Items are
updated in place, with their earlier versions kept, and saved on this computer. The content
is untrusted: the GUI sanitises Markdown and draws everything else in a closed frame."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from loguru import logger

from .hub import Hub, HubError

KINDS = ("markdown", "mermaid", "html", "svg")
CONTENT_CHARS = 100_000
TABLE = "table"  # a CSV file, which only the server makes: it is not a kind the agent can ask for
TABLE_CHARS = 600_000
KEPT_TABLES = 5  # they are large, and all items go to the browser together
KEPT_ITEMS = 30  # the ones changed longest ago go first
KEPT_VERSIONS = 10  # of each item


class Scratch:
    def __init__(self, hub: Hub, path: Path | None = None) -> None:
        self._hub, self._path = hub, path
        self.items: list[dict[str, Any]] = self._load()  # the latest changed last
        self._next = max((int(item["id"][1:]) for item in self.items), default=0)

    def source(self, item: str) -> str:
        """The file a table item shows; empty when the item is no such table."""
        found = next((each for each in self.items if each["id"] == item), None)
        latest = found["versions"][-1] if found else {}
        return str(latest.get("source", "")) if latest.get("kind") == TABLE else ""

    def owned(self, session_id: str) -> list[dict[str, Any]]:
        """The items a session made, as {id, title, kind}."""
        return [
            {
                "id": item["id"],
                "title": item["versions"][-1]["title"],
                "kind": item["versions"][-1]["kind"],
            }
            for item in self.items
            if item["versions"][-1].get("owner") == session_id
        ]

    async def replace_table(self, item: str, content: str) -> None:
        """A table as it is after a save. Its old content is not kept."""
        found = next((each for each in self.items if each["id"] == item), None)
        if found is None:
            return
        latest = found["versions"][-1] | {"content": content, "at": time.time()}
        found["versions"] = [latest]
        self._save()
        await self._hub.broadcast(
            {"type": "scratch", "items": self.items, "current": item, "show": False}
        )

    async def show(
        self,
        kind: str,
        content: str,
        *,
        title: str = "",
        item: str = "",
        front: bool = False,
        source: str = "",
        owner: str = "",
    ) -> str:
        """Adds an item, or gives an item new content. With front, the GUI opens it."""
        if kind not in KINDS and kind != TABLE:
            raise HubError(f"kind: expected one of {', '.join(KINDS)}, got {kind!r}.")
        if not content.strip():
            raise HubError("content: expected something to show.")
        limit = TABLE_CHARS if kind == TABLE else CONTENT_CHARS
        if len(content) > limit:
            raise HubError(f"content: expected at most {limit} characters.")
        if item:
            found = next((each for each in self.items if each["id"] == item), None)
            if found is None:
                raise HubError(f"item: no scratchpad item {item!r}. Leave it empty for a new one.")
            self.items.remove(found)
        else:
            self._next += 1
            found = {"id": f"s{self._next}", "versions": []}
        title = title.strip()[:80] or (found["versions"][-1]["title"] if item else "Note")
        found["versions"].append(
            {"kind": kind, "content": content, "title": title, "at": time.time()}
            | ({"source": source} if source else {})
            | ({"owner": owner} if owner else {})  # the session that made it
        )
        del found["versions"][:-KEPT_VERSIONS]
        self.items.append(found)
        del self.items[:-KEPT_ITEMS]
        tables = [i for i in self.items if i["versions"][-1]["kind"] == TABLE]
        for old in tables[:-KEPT_TABLES]:
            self.items.remove(old)
        self._save()
        await self._hub.broadcast(
            {"type": "scratch", "items": self.items, "current": found["id"], "show": front}
        )
        return str(found["id"])

    def _load(self) -> list[dict[str, Any]]:
        if self._path is None:
            return []
        try:
            items = json.loads(self._path.read_text(encoding="utf-8"))
            return [i for i in items if i["versions"] and i["id"].startswith("s")]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            logger.warning("workspace: the scratchpad was not read: {}", type(error).__name__)
            return []

    def _save(self) -> None:
        if self._path is None:
            return
        part = self._path.with_suffix(".part")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            part.touch(mode=0o600)  # it can hold the work of any session
            part.write_text(json.dumps(self.items), encoding="utf-8")
            part.replace(self._path)
        except OSError as error:
            logger.warning("workspace: the scratchpad was not saved: {}", type(error).__name__)
