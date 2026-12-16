"""Live captions: the words of what the operator is saying, on the screen while they say it.

Speech recognition works on a stretch of speech only when the speech detector says it has
ended. For a caption, the sound of the stretch so far is read again every second or so, and
the text goes to the chat; the real transcript, when it comes, takes its place. A caption is
only for the eye: it never reaches Jarvis, and nothing that is said is lost or delayed by it
beyond the reading in progress."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any

import numpy as np
from loguru import logger
from pipecat.frames.frames import (
    Frame,
    TranscriptionFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.services.stt_service import STTService

RATE = 16_000
INTERVAL = 0.7  # least time between two readings
SHORTEST = 0.6  # seconds of sound before there is anything to read
LONGEST = 25.0  # a longer stretch keeps the last caption: reading it all would take too long
HOLD = 8.0  # a caption nobody turned into a message goes after this many seconds


class Captions:
    def __init__(
        self,
        show: Callable[[str], Awaitable[None]],
        words: Callable[[np.ndarray], str],
        allowed: Callable[[], bool] = lambda: True,
    ) -> None:
        """`show` gets the caption, empty to clear it. `words` blocks: sound in, text out.
        `allowed` is asked before each reading: not while Jarvis talks, nor while muted."""
        self._show, self._words, self._allowed = show, words, allowed
        self._done: list[str] = []  # the transcripts of the stretches of this turn so far
        self._text = ""
        self._reading: asyncio.Task[None] | None = None
        self._expiry: asyncio.Task[None] | None = None

    def tap(self, service: STTService) -> STTService:
        """The same speech service, with a caption made while its speech is heard."""
        process, run = service.process_frame, service.run_stt

        async def process_frame(frame: Frame, direction: Any) -> None:
            if isinstance(frame, VADUserStartedSpeakingFrame):
                self._begin(service)
            elif isinstance(frame, VADUserStoppedSpeakingFrame):
                self._end()
            await process(frame, direction)

        async def run_stt(audio: bytes) -> AsyncGenerator[Frame | None, None]:
            async for frame in run(audio):
                if isinstance(frame, TranscriptionFrame) and frame.text.strip():
                    self._done.append(frame.text.strip())
                    await self._set(" ".join(self._done))
                yield frame

        service.process_frame = process_frame  # type: ignore[method-assign]
        service.run_stt = run_stt  # type: ignore[method-assign]
        return service

    def _begin(self, service: STTService) -> None:
        if self._expiry is not None:
            self._expiry.cancel()
            self._expiry = None
        if self._reading is None or self._reading.done():
            self._reading = asyncio.create_task(self._read(service))

    def _end(self) -> None:
        if self._reading is not None:
            self._reading.cancel()
        if self._expiry is not None:
            self._expiry.cancel()
        self._expiry = asyncio.create_task(self._expire())

    async def _expire(self) -> None:
        await asyncio.sleep(HOLD)
        await self.reset()

    async def _set(self, text: str) -> None:
        if text != self._text:
            self._text = text
            try:
                await self._show(text)
            except Exception as error:  # a caption must never disturb the voice
                logger.warning("voice: a caption was not shown: {}", type(error).__name__)

    async def _read(self, service: STTService) -> None:
        took = 0.0
        try:
            while True:
                await asyncio.sleep(max(INTERVAL, took))
                if not self._allowed():
                    continue
                pcm = bytes(getattr(service, "_audio_buffer", b""))
                pcm = pcm[: len(pcm) // 2 * 2]
                if not SHORTEST * RATE * 2 <= len(pcm) <= LONGEST * RATE * 2:
                    continue
                sound = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
                started = time.monotonic()
                heard = (await asyncio.to_thread(self._words, sound)).strip()
                took = time.monotonic() - started  # reading takes at most half of the time
                await self._set(" ".join([*self._done, heard]).strip())
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning("voice: captions stopped: {}", type(error).__name__)

    async def reset(self) -> None:
        """The turn is over, as a message or as nothing: the caption goes."""
        self._done.clear()
        await self._set("")

    async def close(self) -> None:
        for task in (self._reading, self._expiry):
            if task is not None:
                task.cancel()
        await self.reset()
