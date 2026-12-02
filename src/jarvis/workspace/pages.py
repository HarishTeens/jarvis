"""What only an open Jarvis page can tell or do: which session tab is in front of the
operator, and adding a to-do, since to-dos are kept in the browser's storage."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from .hub import HubError

Page = Callable[[dict[str, Any]], Awaitable[None]]
VIEWS = ("chat", "canvas", "notes")
ANSWER_SECONDS = 5.0
NO_PAGE = "No Jarvis page is in reach. Ask the operator to open or reload the Jarvis page."


class Pages:
    def __init__(self) -> None:
        # each page that said what it shows: (tab id, view); the latest to say so is last
        self._shown: dict[Page, tuple[str, str]] = {}
        self._waiting: dict[str, tuple[Page, asyncio.Future[bool]]] = {}

    def viewing(self, page: Page, tab: Any, view: Any) -> None:
        self._shown.pop(page, None)  # it goes to the end
        self._shown[page] = (str(tab or "")[:64], view if view in VIEWS else "chat")

    def drop(self, page: Page) -> None:
        self._shown.pop(page, None)
        for asked, answer in self._waiting.values():
            if asked == page and not answer.done():
                answer.set_result(False)

    def front(self) -> tuple[str, str] | None:
        """The tab id (empty when no tab is open) and the view of the page used last."""
        return next(reversed(self._shown.values()), None)

    async def add_todo(self, todo: dict[str, Any]) -> None:
        """Has one page add the to-do, and waits for it to say that it did. One page only:
        two browsers would otherwise each keep their own."""
        page = next(reversed(self._shown), None)
        if page is None:
            raise HubError(NO_PAGE)
        request = uuid.uuid4().hex
        answer: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._waiting[request] = (page, answer)
        try:
            await page({"type": "todo_add", "request": request} | todo)
            saved = await asyncio.wait_for(answer, ANSWER_SECONDS)
        except Exception:
            raise HubError("The page did not answer, so the to-do may not be saved.") from None
        finally:
            del self._waiting[request]
        if not saved:
            raise HubError("The browser did not save the to-do.")

    def answered(self, page: Page, request: Any, saved: Any) -> None:
        asked, answer = self._waiting.get(str(request), (None, None))
        if answer is not None and asked == page and not answer.done():
            answer.set_result(saved is True)
