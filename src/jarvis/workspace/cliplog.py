"""An audio log of what the voice heard, to find out why a line was wrong or late. It is off
until the operator turns it on in the GUI.

While on, each clip that goes to speech recognition is saved as the sound itself and a record
of it: when it was recorded, when Whisper got it and finished, when its text appeared, what
Whisper wrote, the text that was shown, the scores, and why it was ignored if it was. The
operator can add a correction or say whose sound it was. Nothing learns from this and nothing
is blocked by it. No tool of the orchestrator reads it.

The microphone hears whoever is near, so the log can hold other people's words. It stays in
one folder that only this user account can open, old clips are removed after a set number of
days, and the whole folder has a size limit."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import secrets
import threading
import time
import wave
from collections import deque
from collections.abc import AsyncGenerator, Callable
from functools import partial, wraps
from pathlib import Path
from typing import Any

import numpy as np
from loguru import logger
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    TranscriptionFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.services.stt_service import STTService

DAYS = (1, 7, 30, 90)  # how long a clip can be kept
DEFAULT_DAYS = 7
MOST_BYTES = 500 * 1024 * 1024  # about 4 hours of sound; the oldest clips go first
LABELS = ("", "noise", "someone_else", "me")
LONGEST_TEXT = 4000
PRUNE_SECONDS = 600.0
STALE_SECONDS = 120.0  # a text that is in no message by now never will be
NAME = re.compile(r"clip-\d{13}-[0-9a-f]{6}")

NO_WORDS = "Whisper heard no words"
LEFT_OUT = "left out: probably no speech"
FAILED = "speech recognition failed"
NEVER_SENT = "never became a message"
SESSION_ENDED = "the voice session ended before this became a message"
UNFINISHED = "the voice session ended before Whisper finished"


class ClipError(Exception):
    pass


def _private(path: Path, data: bytes) -> None:
    """Writes a whole file that only this user account can read."""
    temporary = path.with_name(path.name + ".part")
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "wb") as file:
        file.write(data)
    os.replace(temporary, path)


def _wav(pcm: bytes, rate: int) -> bytes:
    held = io.BytesIO()
    with wave.open(held, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(pcm)
    return held.getvalue()


def level(pcm: bytes) -> float:
    """How loud a clip of 16-bit sound is, in decibels below the loudest possible."""
    sound = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float64) / 32768
    loud = float(np.sqrt(np.mean(sound**2))) if sound.size else 0.0
    return round(20 * np.log10(max(loud, 1e-6)), 1)


def _locked(method: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(method)
    def locked(self: Any, *args: Any) -> Any:
        with self._lock:
            return method(self, *args)

    return locked


class ClipLog:
    """The folder of clips. The folder is made when the log is first turned on."""

    def __init__(
        self, folder: Path, *, most_bytes: int = MOST_BYTES, clock: Callable[[], float] = time.time
    ) -> None:
        self.folder, self.clock = folder, clock
        self._most = most_bytes
        self.on, self.days = False, DEFAULT_DAYS
        self._bytes = 0
        self._pruned = 0.0
        # the voice writes on the event loop while a request of the GUI runs in a thread
        self._lock = threading.RLock()
        try:
            held = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
            self.on = held.get("on") is True
            if held.get("days") in DAYS:
                self.days = held["days"]
        except (OSError, ValueError, AttributeError):
            pass  # never turned on, or unreadable: off
        self.prune()

    # -- settings

    def status(self) -> dict[str, Any]:
        return {"on": self.on, "days": self.days, "most_bytes": self._most}

    @_locked
    def set(self, on: bool, days: int) -> None:
        if days not in DAYS:
            raise ClipError(f"Clips can be kept for {', '.join(map(str, DAYS))} days.")
        try:
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(self.folder, 0o700)
            held = json.dumps({"on": on, "days": days})
            _private(self.folder / "settings.json", held.encode())
        except OSError as error:
            raise ClipError(f"The setting was not saved: {error.strerror}") from None
        self.on, self.days = on, days
        self.prune()

    # -- clips

    def _record(self, name: str) -> Path:
        if not NAME.fullmatch(name):
            raise ClipError("That is not a clip.")
        return self.folder / f"{name}.json"

    def _read(self, path: Path) -> dict[str, Any] | None:
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return held if isinstance(held, dict) else None

    def _records(self) -> list[Path]:
        """The record files, newest first: a clip's name starts with the time."""
        return sorted(
            (p for p in self.folder.glob("clip-*.json") if NAME.fullmatch(p.stem)), reverse=True
        )

    @_locked
    def add(self, pcm: bytes, rate: int, fields: dict[str, Any]) -> str:
        now = self.clock()
        name = f"clip-{int(now * 1000):013d}-{secrets.token_hex(3)}"
        sound = _wav(pcm, rate)
        record = {"id": name, "label": "", "corrected": None} | fields
        _private(self.folder / f"{name}.wav", sound)
        _private(self._record(name), json.dumps(record).encode())
        self._bytes += len(sound)
        if self._bytes > self._most or now - self._pruned > PRUNE_SECONDS:
            self.prune()
        return name

    @_locked
    def update(self, name: str, fields: dict[str, Any]) -> bool:
        """False when the clip is gone: a deleted clip never comes back."""
        path = self._record(name)
        record = self._read(path)
        if record is None:
            return False
        _private(path, json.dumps(record | fields).encode())
        return True

    @_locked
    def list(self, limit: int) -> tuple[list[dict[str, Any]], int, int]:
        """The newest clips, how many there are in all, and the bytes they use."""
        self.prune()
        paths = self._records()
        clips = [held for path in paths[: max(limit, 0)] if (held := self._read(path))]
        return clips, len(paths), self._bytes

    def label(self, name: str, label: str) -> None:
        if label not in LABELS:
            raise ClipError("A clip can be marked as noise, someone else or me.")
        if not self.update(name, {"label": label}):
            raise ClipError("That clip is no longer there.")

    def fix(self, name: str, text: str | None) -> None:
        """What was really said, for the log only. None takes the correction back."""
        if text is not None:
            text = text.strip()[:LONGEST_TEXT] or None
        if not self.update(name, {"corrected": text}):
            raise ClipError("That clip is no longer there.")

    def audio(self, name: str) -> bytes:
        try:
            return self._record(name).with_suffix(".wav").read_bytes()
        except OSError:
            raise ClipError("The sound of that clip is no longer there.") from None

    @_locked
    def delete(self, name: str) -> None:
        path = self._record(name)
        try:
            path.with_suffix(".wav").unlink(missing_ok=True)
            path.unlink(missing_ok=True)
        except OSError as error:
            raise ClipError(f"The clip was not deleted: {error.strerror}") from None
        self.prune()

    @_locked
    def delete_all(self) -> None:
        try:
            for path in self.folder.glob("clip-*"):
                path.unlink(missing_ok=True)
        except OSError as error:
            raise ClipError(f"Not every clip was deleted: {error.strerror}") from None
        self._bytes = 0

    @_locked
    def prune(self) -> None:
        """Removes clips that are too old, then the oldest while the folder is too big. It
        runs also while the log is off."""
        now = self.clock()
        self._pruned, total = now, 0
        if not self.folder.is_dir():
            self._bytes = 0
            return
        try:
            found: dict[str, list[Path]] = {}
            for path in self.folder.glob("clip-*"):
                found.setdefault(path.name.split(".")[0], []).append(path)
            full = False
            for name in sorted(found, reverse=True):
                if not NAME.fullmatch(name):
                    continue
                size = sum(p.stat().st_size for p in found[name] if p.suffix == ".wav")
                old = now - int(name.split("-")[1]) / 1000 > self.days * 86400
                full = full or total + size > self._most
                if old or full:
                    for path in found[name]:
                        path.unlink(missing_ok=True)
                else:
                    total += size
        except OSError as error:
            logger.warning("voice: old clips were not all removed: {}", type(error).__name__)
        self._bytes = total


class Recorder:
    """The clips of one voice session, from the cut of the sound to the message it ends in.
    Nothing here may disturb the voice, so a failure to log is only a warning."""

    def __init__(self, log: ClipLog, changed: Callable[[], None] = lambda: None) -> None:
        self._log, self._changed = log, changed
        self._cut: deque[tuple[float, float, bool]] = deque()  # of clips not yet transcribed
        self._running: set[str] = set()
        self._waiting: list[tuple[str, str, float]] = []  # id, heard, when Whisper finished
        self._scores: set[asyncio.Future[Any]] = set()

    def _safely(self, action: Callable[[], Any]) -> Any:
        try:
            return action()
        except Exception as error:
            logger.warning("voice: the audio log failed: {}", type(error).__name__)
            return None

    def _update(self, name: str, fields: dict[str, Any]) -> None:
        if self._safely(lambda: self._log.update(name, fields)):
            self._safely(self._changed)

    def tap(self, service: STTService) -> STTService:
        """The same speech service, with each clip logged while the log is on."""
        process, run = service.process_frame, service.run_stt

        async def process_frame(frame: Frame, direction: Any) -> None:
            if isinstance(frame, VADUserStoppedSpeakingFrame):
                # clips are transcribed in the order they are cut, one at a time
                self._cut.append((self._log.clock(), frame.stop_secs, self._log.on))
            await process(frame, direction)

        async def run_stt(audio: bytes) -> AsyncGenerator[Frame | None, None]:
            received = self._log.clock()
            ended, quiet, was_on = (
                self._cut.popleft() if self._cut else (received, 0.0, self._log.on)
            )
            name = None
            if was_on and self._log.on:
                name = self._safely(lambda: self._start(service, audio, ended, quiet, received))
            if name is None:
                async for frame in run(audio):
                    yield frame
                return
            self._running.add(name)
            self._safely(self._changed)
            service.last_detail = service.last_match = None  # type: ignore[attr-defined]
            texts: list[str] = []
            failed = False
            frames = run(audio)
            done = False
            try:
                async for frame in frames:
                    if isinstance(frame, TranscriptionFrame):
                        texts.append(frame.text)
                        self._safely(partial(self._finish, service, name, list(texts), failed))
                    elif isinstance(frame, ErrorFrame):
                        failed = True
                    yield frame
                done = True
            except Exception:
                failed = done = True
                raise
            finally:
                if done and not texts:
                    self._safely(lambda: self._finish(service, name, texts, failed))
                self._safely(lambda: self._score(service, name))

        service.process_frame = process_frame  # type: ignore[method-assign]
        service.run_stt = run_stt  # type: ignore[method-assign]
        return service

    def _start(
        self, service: STTService, audio: bytes, ended: float, quiet: float, received: float
    ) -> str:
        rate = service.sample_rate
        pcm = audio
        if audio[:4] == b"RIFF":  # an engine that takes WAV files
            with wave.open(io.BytesIO(audio)) as file:
                pcm = file.readframes(file.getnframes())
        seconds = len(pcm) / 2 / rate
        added = getattr(service, "_trailing_silence_secs", 0.0)  # silence pipecat appends
        self._expire()
        return self._log.add(
            pcm,
            rate,
            {
                "began": ended - max(seconds - added, 0.0),
                "ended": ended,
                "quiet": quiet,  # the silence at the end that made the cut
                "received": received,
                "finished": None,
                "shown": None,
                "seconds": round(seconds, 2),
                "raw": None,
                "heard": None,
                "final": None,
                "shared": 0,
                "ignored": None,  # None until it is known
                "reason": "",
                "level": level(pcm),
                "segments": None,
                "match": None,
            },
        )

    def _finish(self, service: STTService, name: str, texts: list[str], failed: bool) -> None:
        now = self._log.clock()
        heard = " ".join(text.strip() for text in texts).strip()
        detail = getattr(service, "last_detail", None) or {}
        raw = detail.get("raw", heard)
        fields: dict[str, Any] = {
            "finished": now,
            "heard": heard,
            "raw": raw,
            "segments": detail.get("segments"),
        }
        if heard:
            held = [i for i, each in enumerate(self._waiting) if each[0] == name]
            if held:  # a second part of the same clip
                self._waiting[held[0]] = (name, heard, now)
            elif name in self._running:
                self._waiting.append((name, heard, now))
        else:
            reason = FAILED if failed else LEFT_OUT if raw else NO_WORDS
            if spoken := detail.get("language"):  # Whisper was not asked to write it
                reason = f"not English ({spoken})"
            fields |= {"ignored": True, "reason": reason}
        self._running.discard(name)
        self._update(name, fields)

    def _score(self, service: STTService, name: str) -> None:
        """Adds the speaker match test's score, when that test is on."""
        task = getattr(service, "last_match", None)
        service.last_match = None  # type: ignore[attr-defined]
        if task is None:
            return

        def scored(done: asyncio.Future[Any]) -> None:
            self._scores.discard(done)
            if not done.cancelled() and done.exception() is None and done.result() is not None:
                self._update(name, {"match": round(done.result(), 3)})

        self._scores.add(task)
        task.add_done_callback(scored)

    def take(self, message: str) -> list[str]:
        """The clips whose texts make up a message, which then await what became of it."""
        left = " ".join(message.split())
        taken, waiting, at = [], [], 0
        for name, heard, when in self._waiting:
            words = " ".join(heard.split())
            found = left.find(words, at)
            if found < 0:
                waiting.append((name, heard, when))
            else:
                taken.append(name)
                at = found + len(words)
        self._waiting = waiting
        self._safely(self._expire)
        return taken

    def dropped(self, names: list[str], reason: str) -> None:
        for name in names:
            self._update(name, {"ignored": True, "reason": reason, "shared": len(names)})

    def shown(self, names: list[str], final: str) -> None:
        now = self._log.clock()
        for name in names:
            fields = {"ignored": False, "final": final, "shown": now, "shared": len(names)}
            self._update(name, fields)

    def _expire(self) -> None:
        limit = self._log.clock() - STALE_SECONDS
        stale = [name for name, _, when in self._waiting if when < limit]
        self._waiting = [each for each in self._waiting if each[2] >= limit]
        for name in stale:
            self._update(name, {"ignored": True, "reason": NEVER_SENT})

    def close(self) -> None:
        for name, _, _ in self._waiting:
            self._update(name, {"ignored": True, "reason": SESSION_ENDED})
        for name in self._running:
            self._update(name, {"ignored": True, "reason": UNFINISHED})
        self._waiting, self._running = [], set()
        self._cut.clear()
