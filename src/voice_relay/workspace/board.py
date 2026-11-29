"""The shared canvas: Excalidraw boards that the operator and the orchestrator both edit.

The server keeps each scene, who made each element and what the operator changed. A browser
applies the orchestrator's edits, since only Excalidraw itself lays out text and arrows.
Elements merge one by one by Excalidraw's version, so edits at the same time survive."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .hub import Hub, HubError

DEFAULT = "main"
APPLY_SECONDS = 15.0
OPEN_SECONDS = 15.0  # for the GUI to load the canvas
LISTED = 150
OPERATIONS = ("add", "update", "delete", "mermaid")

Element = dict[str, Any]
Reply = Callable[[dict[str, Any]], Awaitable[None]]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or DEFAULT


def newer(new: Element, old: Element) -> bool:
    """Excalidraw's rule: the higher version wins, and on a tie the lower nonce."""
    if new.get("version", 0) != old.get("version", 0):
        return new.get("version", 0) > old.get("version", 0)
    return new.get("versionNonce", 0) < old.get("versionNonce", 0)


@dataclass
class Board:
    elements: dict[str, Element] = field(default_factory=dict)
    agent: set[str] = field(default_factory=set)  # ids the orchestrator made
    changed: dict[str, int] = field(default_factory=dict)  # id: seq of the operator's change
    seq: int = 0
    read: int = 0  # the seq at the orchestrator's last look

    def merge(self, elements: list[Element], *, by_agent: bool) -> list[Element]:
        accepted = []
        for element in elements:
            uid = element.get("id") if isinstance(element, dict) else None
            if not isinstance(uid, str):
                continue
            old = self.elements.get(uid)
            if old is not None and not newer(element, old):
                continue
            if old is None and by_agent:
                self.agent.add(uid)
            if not by_agent:
                self.seq += 1
                self.changed[uid] = self.seq
            self.elements[uid] = element
            accepted.append(element)
        return accepted

    def live(self) -> list[Element]:
        return [e for e in self.elements.values() if not e.get("isDeleted")]

    def describe(self, selected: list[str]) -> str:
        """The scene as short lines, and what the operator changed since the last look."""
        labels = {e["containerId"]: e.get("text", "") for e in self.live() if e.get("containerId")}

        def line(e: Element) -> str:
            uid = e["id"]
            parts = [uid, str(e.get("type"))]
            text = labels.get(uid) or e.get("text")
            if text:
                parts.append(json.dumps(text[:200]))
            parts.append(
                f"at {round(e.get('x', 0))},{round(e.get('y', 0))} "
                f"size {round(e.get('width', 0))}x{round(e.get('height', 0))}"
            )
            for end, name in (("startBinding", "from"), ("endBinding", "to")):
                if e.get(end):
                    parts.append(f"{name} {e[end].get('elementId')}")
            parts.append("by agent" if uid in self.agent else "by operator")
            if uid in selected:
                parts.append("SELECTED")
            return " ".join(parts)

        shown = [e for e in self.live() if not e.get("containerId")]
        shown.sort(key=lambda e: (e["id"] not in selected, e["id"] not in self.changed))
        lines = [line(e) for e in shown[:LISTED]] or ["(empty board)"]
        if len(shown) > LISTED:
            lines.append(f"({len(shown) - LISTED} more elements not listed)")
        since = [uid for uid, seq in self.changed.items() if seq > self.read]
        gone = [uid for uid in since if self.elements[uid].get("isDeleted")]
        edited = [uid for uid in since if uid not in gone]
        lines.append(
            f"Changed by the operator since your last look: {', '.join(edited[:60]) or 'nothing'}."
            f" Deleted: {', '.join(gone[:60]) or 'nothing'}."
        )
        self.read = self.seq
        return "\n".join(lines)


class Boards:
    def __init__(self, hub: Hub, folder: Path) -> None:
        self.current = DEFAULT
        self.selected: list[str] = []
        self._hub, self._folder = hub, folder
        self._boards: dict[str, Board] = {}
        self._browsers: list[Reply] = []  # those that show a canvas, the latest last
        self._ready = asyncio.Event()
        self._waiting: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._editing = asyncio.Lock()

    # storage

    def board(self, name: str) -> Board:
        if name not in self._boards:
            try:
                saved = json.loads((self._folder / f"{name}.json").read_text(encoding="utf-8"))
                self._boards[name] = Board(
                    elements={e["id"]: e for e in saved["elements"]}, agent=set(saved["agent"])
                )
            except FileNotFoundError:
                self._boards[name] = Board()
        return self._boards[name]

    def _save(self, name: str) -> None:
        board = self.board(name)
        self._folder.mkdir(parents=True, exist_ok=True)
        data = {"elements": list(board.elements.values()), "agent": sorted(board.agent)}
        partial = self._folder / f"{name}.part"
        partial.write_text(json.dumps(data), encoding="utf-8")
        partial.replace(self._folder / f"{name}.json")

    def names(self) -> list[str]:
        saved = {path.stem for path in self._folder.glob("*.json")}
        return sorted(saved | {self.current, DEFAULT})

    def scene(self) -> dict[str, Any]:
        return {
            "type": "canvas_scene",
            "board": self.current,
            "boards": self.names(),
            "elements": list(self.board(self.current).elements.values()),
        }

    # browsers

    async def ready(self, reply: Reply) -> None:
        await reply(self.scene())
        self.drop(reply)
        self._browsers.append(reply)
        self._ready.set()

    def drop(self, reply: Reply) -> None:
        if reply in self._browsers:
            self._browsers.remove(reply)
        if not self._browsers:
            self._ready.clear()

    async def open(self, name: str) -> None:
        self.current, self.selected = slug(name), []
        if not (self._folder / f"{self.current}.json").exists():
            self._save(self.current)
        for browser in list(self._browsers):
            await browser(self.scene())

    async def change(
        self, name: str, elements: list[Element], selected: list[str], sender: Reply
    ) -> None:
        """The operator's edits and selection."""
        name = slug(name)
        if name == self.current:
            self.selected = [str(uid) for uid in selected]
        accepted = self.board(name).merge(elements, by_agent=False)
        if accepted:
            self._save(name)
            await self._share(name, accepted, skip=sender)

    async def _share(self, name: str, elements: list[Element], skip: Reply | None) -> None:
        for browser in list(self._browsers):
            if browser != skip:
                await browser({"type": "canvas_elements", "board": name, "elements": elements})

    def result(self, request_id: str, data: dict[str, Any]) -> None:
        future = self._waiting.get(request_id)
        if future is not None and not future.done():
            future.set_result(data)

    async def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        """Has one browser apply or draw. Opens the canvas first when none shows it."""
        await self._hub.broadcast({"type": "show_canvas"})
        try:
            await asyncio.wait_for(self._ready.wait(), OPEN_SECONDS)
        except TimeoutError:
            raise HubError("No browser shows the workspace, so the canvas cannot open.") from None
        request_id = str(uuid.uuid4())
        future = self._waiting[request_id] = asyncio.get_running_loop().create_future()
        try:
            await self._browsers[-1](request | {"request_id": request_id, "board": self.current})
            data = await asyncio.wait_for(future, APPLY_SECONDS)
        except TimeoutError:
            raise HubError("The canvas did not answer in time.") from None
        finally:
            self._waiting.pop(request_id, None)
        if data.get("error"):
            raise HubError(f"The canvas refused: {data['error']}")
        return data

    # the orchestrator

    def check(self, operations: list[dict[str, Any]], *, by_operator: bool) -> None:
        """Its own elements are free to change. The operator's change only in a turn that
        answers them, and only when it says they asked."""
        board = self.board(self.current)
        if not operations:
            raise HubError("operations: expected at least one.")
        for operation in operations:
            kind = operation.get("op") if isinstance(operation, dict) else None
            if kind not in OPERATIONS:
                raise HubError(f"op: expected one of {', '.join(OPERATIONS)}, got {kind!r}.")
            if kind not in ("update", "delete"):
                continue
            uid = str(operation.get("id", ""))
            element = board.elements.get(uid)
            if element is None or element.get("isDeleted"):
                raise HubError(f"id: no element {uid!r} on this board. Call read_canvas.")
            owner = element.get("containerId") or uid
            if owner not in board.agent and not (
                by_operator and operation.get("operator_asked") is True
            ):
                raise HubError(
                    f"Refused: the operator drew {uid}. Change or delete it only when they "
                    "ask, with operator_asked true."
                )

    async def edit(self, operations: list[dict[str, Any]], *, by_operator: bool) -> list[str]:
        async with self._editing:
            self.check(operations, by_operator=by_operator)
            name = self.current
            data = await self._ask({"type": "canvas_op", "operations": operations})
            accepted = self.board(name).merge(data.get("elements", []), by_agent=True)
            if accepted:
                self._save(name)
                await self._share(
                    name, accepted, skip=self._browsers[-1] if self._browsers else None
                )
            return [str(uid) for uid in data.get("created", [])]

    async def picture(self) -> str:
        """The board as a PNG in base64."""
        async with self._editing:
            data = await self._ask({"type": "canvas_picture"})
        return str(data.get("image", ""))
