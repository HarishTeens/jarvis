"""What the voice says and when: one line at a time, never over the operator, dropped when
they talk over it. A line's tab comes forward as the line starts."""

from __future__ import annotations

import asyncio
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable

START_SECONDS = 8.0  # a line that has not started by now will not
END_SECONDS = 90.0
ECHO_SECONDS = 20.0
ECHO_WORDS = 4  # shorter answers, such as "yes, retry it", often repeat the question
ECHO_SHARE = 0.8


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


class Speech:
    def __init__(
        self,
        speak: Callable[[str], Awaitable[None]],
        focus: Callable[[str], Awaitable[None]],
    ) -> None:
        self.epoch = 0  # grows when the operator talks over the voice
        self._speak, self._focus = speak, focus
        self._queue: deque[tuple[str, str, bool]] = deque()
        self._quiet = asyncio.Event()  # the operator is not talking
        self._quiet.set()
        self._started, self._ended = asyncio.Event(), asyncio.Event()
        self._playing = False
        self.answering = False  # the line that plays answers the operator
        self._said: deque[tuple[float, str]] = deque(maxlen=12)
        self._task: asyncio.Task[None] | None = None

    def say(self, text: str, tab: str = "", epoch: int | None = None, reply: bool = False) -> bool:
        """Queues a line. A line of an answer the operator talked over is dropped."""
        if epoch is not None and epoch != self.epoch:
            return False
        self._queue.append((text, tab, reply))
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())
        return True

    def operator_started(self) -> None:
        if self._playing or self._queue:
            self.epoch += 1
            self._queue.clear()
            self._started.set()
            self._ended.set()
        self._quiet.clear()

    def operator_stopped(self) -> None:
        self._quiet.set()

    def voice_started(self) -> None:
        self._started.set()

    def voice_stopped(self) -> None:
        self._ended.set()

    def is_echo(self, heard: str) -> bool:
        """True when the transcript repeats what the voice just said: the microphone heard
        the speaker. Such words must never count as the operator's."""
        got = words(heard)
        if len(got) < ECHO_WORDS:
            return False
        since = time.monotonic() - ECHO_SECONDS
        said = {word for at, line in self._said if at >= since for word in words(line)}
        return sum(word in said for word in got) / len(got) >= ECHO_SHARE

    async def _run(self) -> None:
        while self._queue:
            await self._quiet.wait()
            if not self._queue:
                break
            text, tab, reply = self._queue.popleft()
            epoch = self.epoch
            if tab:
                await self._focus(tab)
            if epoch != self.epoch:
                continue
            self._started.clear()
            self._ended.clear()
            self._playing, self.answering = True, reply
            self._said.append((time.monotonic(), text))
            try:
                await self._speak(text)
                await asyncio.wait_for(self._started.wait(), START_SECONDS)
                await asyncio.wait_for(self._ended.wait(), END_SECONDS)
                self._said.append((time.monotonic(), text))  # echo can arrive after the end
            except TimeoutError:
                pass
            finally:
                self._playing = False

    def close(self) -> None:
        self._queue.clear()
        if self._task is not None:
            self._task.cancel()
