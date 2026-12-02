"""A test of telling the operator's voice from others. It only logs: for each clip that is
transcribed, how closely the voice matches the operator's profile, and how long the clip is.
It drops nothing, delays nothing and keeps no sound or words; the audio log, when the
operator turns it on, also records the score.

It is off until scripts/voice_match.py has made a profile. The profile and the model stay in
one folder on this computer."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Callable, Iterable
from pathlib import Path

import numpy as np
from loguru import logger
from pipecat.frames.frames import Frame
from pipecat.services.stt_service import STTService

RATE = 16_000
FRAME = 320  # 20 ms
SHORTEST_SECONDS = 0.3  # less speech than this gives no usable score
CUT_OFF = 0.69  # from the first test, on recordings. Nothing acts on it.
MODEL = "model.onnx"
PROFILE = "profile.json"

Embed = Callable[[np.ndarray], np.ndarray]


def speech(sound: np.ndarray) -> np.ndarray:
    """The sound without the quiet before and after the speech; empty when all is quiet."""
    if len(sound) < FRAME:
        return sound[:0]
    frames = sound[: len(sound) // FRAME * FRAME].reshape(-1, FRAME)
    loud = np.sqrt(np.mean(frames**2, axis=1))
    on = np.flatnonzero(loud > max(0.008, 0.08 * loud.max()))
    return sound[on[0] * FRAME : (on[-1] + 1) * FRAME] if len(on) else sound[:0]


def unit(vector: np.ndarray) -> np.ndarray:
    return vector / np.linalg.norm(vector)


def embedder(model: Path) -> Embed:
    """Blocks while the model loads. Needs the voicematch packages."""
    import sherpa_onnx

    config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=1)
    extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)

    def embed(sound: np.ndarray) -> np.ndarray:
        stream = extractor.create_stream()
        stream.accept_waveform(RATE, sound)
        stream.input_finished()
        return unit(np.array(extractor.compute(stream)))

    return embed


def profile(sounds: Iterable[np.ndarray], embed: Embed) -> np.ndarray:
    """One voice from several recordings of it, mono floats at 16 kHz."""
    return unit(np.mean([embed(speech(sound)) for sound in sounds], axis=0))


class Matcher:
    def __init__(self, voice: np.ndarray, embed: Embed) -> None:
        self._voice, self._embed = voice, embed
        self._tasks: set[asyncio.Task[None]] = set()
        self._count = 0

    def note(self, audio: bytes, rate: int) -> asyncio.Task[float | None]:
        """Scores a clip of 16-bit sound beside its transcription, which does not wait."""
        self._count += 1
        task = asyncio.create_task(self._log(self._count, audio, rate))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _log(self, number: int, audio: bytes, rate: int) -> float | None:
        try:
            return await asyncio.to_thread(self.score, number, audio, rate)
        except Exception as error:  # a test must never disturb the voice
            logger.warning("voice: speaker match {} failed: {}", number, type(error).__name__)
            return None

    def score(self, number: int, audio: bytes, rate: int) -> float | None:
        if rate != RATE:
            raise ValueError(f"rate: expected {RATE}, got {rate}")
        sound = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768
        said = speech(sound)
        lengths = f"{len(said) / RATE:.1f}s of speech in a {len(sound) / RATE:.1f}s clip"
        if len(said) < SHORTEST_SECONDS * RATE:
            logger.info("voice: speaker match {}: too short to score, {}", number, lengths)
            return None
        match = float(self._embed(said) @ self._voice)
        side = "at or above" if match >= CUT_OFF else "below"
        logger.info(
            "voice: speaker match {}: {:.2f}, {} the test cut-off {:.2f}, {} (log only)",
            number,
            match,
            side,
            CUT_OFF,
            lengths,
        )
        return match


def load(folder: Path) -> Matcher | None:
    """None when there is no profile, or the test cannot run. Blocks while the model loads."""
    if not (folder / PROFILE).exists():
        return None
    try:
        held = json.loads((folder / PROFILE).read_text(encoding="utf-8"))
        voice = unit(np.array(held["voice"], dtype=np.float64))
        matcher = Matcher(voice, embedder(folder / MODEL))
    except Exception as error:
        logger.warning("voice: the speaker match test is off: {}", type(error).__name__)
        return None
    logger.info("voice: speaker match test is on, log only: it blocks nothing")
    return matcher


def watched(service: STTService, matcher: Matcher) -> STTService:
    """The same speech service, with each clip it transcribes also scored."""
    run = service.run_stt

    async def run_stt(audio: bytes) -> AsyncGenerator[Frame | None, None]:
        service.last_match = matcher.note(audio, service.sample_rate)  # type: ignore[attr-defined]
        async for frame in run(audio):
            yield frame

    service.run_stt = run_stt  # type: ignore[method-assign]
    return service
