"""The workspace's speech recognition. On Apple silicon with mlx-whisper installed it runs
Whisper large-v3-turbo on the GPU, else the Whisper of the settings. Either gets a list of
the project's words, which calibration showed to cut the mistakes."""

from __future__ import annotations

import asyncio
import importlib.util
import platform
import sys
import threading
import time
from collections.abc import AsyncGenerator, Callable, Mapping
from typing import Any

import numpy as np
from loguru import logger
from pipecat.frames.frames import ErrorFrame, Frame, TranscriptionFrame
from pipecat.services.stt_service import STTService
from pipecat.utils.time import time_now_iso8601

from .. import services, settings
from ..calibration import MLX_TURBO, RATE, VOCABULARY, words
from . import language, loudness

NO_SPEECH = 0.6  # a part this likely to hold no speech is left out
ECHO_WORDS = 5  # shorter phrases of the list, such as "pull request, auto mode", can be meant
ECHO_START = 4
ECHO_SHARE = 0.9
_gpu = threading.Lock()  # one transcription at a time on the GPU
_cpu: dict[str, Any] = {}  # the CPU model, loaded for teaching a word


def from_the_list(heard: str, hint: str = VOCABULARY) -> bool:
    """True when the transcript gives back the word list: it starts as a run of the list does
    and is nearly all its words. Whisper can do that for noise, also with words left out,
    and such words must never count as the operator's."""
    got = words(heard)
    if len(got) < ECHO_WORDS:
        return False
    listed = words(hint)
    start = f" {' '.join(got[:ECHO_START])} " in f" {' '.join(listed)} "
    return start and sum(word in listed for word in got) / len(got) >= ECHO_SHARE


def lone_thanks(heard: str) -> bool:
    """True when the transcript is only "thank you". Whisper makes that up from a cough or
    other noise, and the operator does not say it alone."""
    return words(heard) == ["thank", "you"]


def use_mlx(env: Mapping[str, str]) -> bool:
    """True when the GPU model can run now. JARVIS_WORKSPACE_STT=cpu turns it off."""
    if env.get("JARVIS_WORKSPACE_STT") == "cpu":
        return False
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return False
    try:
        if importlib.util.find_spec("mlx_whisper") is None:
            return False
        from huggingface_hub import snapshot_download

        snapshot_download(MLX_TURBO, local_files_only=True)  # never downloads here
    except Exception:  # no engine or no model, in whatever way either reports it
        return False
    return True


def transcribe(
    sound: np.ndarray,
    scores: bool = True,
    hint: str = VOCABULARY,
    detail: dict[str, Any] | None = None,
) -> str:
    """Blocks. The sound is mono floats at 16 kHz. `detail` receives all that Whisper wrote
    and the scores of each part, for the audio log."""
    import mlx_whisper

    sound = loudness.boost(sound)  # a quiet voice is heard wrong more often
    with _gpu:
        found = mlx_whisper.transcribe(
            sound,
            path_or_hf_repo=MLX_TURBO,
            language="en",
            initial_prompt=hint,
            temperature=0.0,
        )
    parts = []
    for segment in found["segments"]:
        kept = segment["no_speech_prob"] < NO_SPEECH
        if kept:
            parts.append(segment["text"].strip())
        if scores:  # numbers only, to tune the filters against noise taken for words
            logger.info(
                "voice: Whisper scores for {:.1f}-{:.1f}s of the clip: no speech {:.2f}, "
                "average log probability {:.2f}, {}",
                segment["start"],
                segment["end"],
                segment["no_speech_prob"],
                segment["avg_logprob"],
                "kept" if kept else "left out",
            )
    if detail is not None:
        detail["raw"] = " ".join(s["text"].strip() for s in found["segments"]).strip()
        detail["segments"] = [
            {
                "start": round(float(s["start"]), 2),
                "end": round(float(s["end"]), 2),
                "text": s["text"].strip(),
                "no_speech": round(float(s["no_speech_prob"]), 3),
                "logprob": round(float(s["avg_logprob"]), 3),
                "repetition": round(float(s.get("compression_ratio", 0.0)), 2),
                "kept": bool(s["no_speech_prob"] < NO_SPEECH),
            }
            for s in found["segments"]
        ]
    if scores and not found["segments"]:
        logger.info("voice: Whisper found no part with words, so there are no scores")
    return " ".join(parts).strip()


def hear(sound: np.ndarray, service: settings.Service, env: Mapping[str, str], hint: str) -> str:
    """One clip as the voice would hear it, with a given hint. Blocks. For teaching words."""
    if service.provider != "whisper":
        raise ValueError(f"Words are taught with Whisper, and the voice uses {service.provider}.")
    if use_mlx(env):
        return transcribe(sound, scores=False, hint=hint)
    from faster_whisper import WhisperModel

    name = service.model or "small"
    with _gpu:
        if name not in _cpu:
            _cpu[name] = WhisperModel(name, device="cpu", compute_type="int8")
        parts, _ = _cpu[name].transcribe(sound, language="en", initial_prompt=hint)
        return " ".join(part.text.strip() for part in parts).strip()


def timed(service: STTService) -> STTService:
    """Logs how long each transcription takes."""
    run = service.run_stt

    async def run_stt(audio: bytes) -> AsyncGenerator[Frame | None, None]:
        started = time.monotonic()
        async for frame in run(audio):
            if isinstance(frame, TranscriptionFrame | ErrorFrame):
                logger.info(
                    "voice: transcription took {:.2f}s for {:.1f}s of audio",
                    time.monotonic() - started,
                    len(audio) / 2 / service.sample_rate if service.sample_rate else 0,
                )
            yield frame

    service.run_stt = run_stt  # type: ignore[method-assign]
    return service


def create(
    service: settings.Service,
    env: Mapping[str, str],
    hint: Callable[[], str] = lambda: VOCABULARY,
) -> STTService:
    """The speech service of a voice session. Blocks while a model loads."""
    if service.provider != "whisper":
        return timed(services.stt(service))
    if not use_mlx(env):
        logger.info("voice: speech recognition is Whisper on the CPU")
        built = services.stt(service)
        run = built.run_stt

        async def hinted(audio: bytes) -> AsyncGenerator[Frame | None, None]:
            built._settings.initial_prompt = hint()  # a word taught now counts at once
            async for frame in run(audio):
                yield frame

        built.run_stt = hinted  # type: ignore[method-assign]
        return timed(built)
    from pipecat.services.whisper.stt import WhisperSTTServiceMLX

    try:
        full: language.Judge | None = language.judge(MLX_TURBO)
    except Exception as error:
        logger.warning("voice: no language check: {}", type(error).__name__)
        full = None
    try:
        quick: language.Judge | None = language.judge(language.TINY)
    except Exception:  # not on this computer: the large model looks at every clip
        quick = None

    def foreign(sound: np.ndarray) -> str:
        with _gpu:
            return language.other(sound, quick, full) if full else ""

    class OnGPU(WhisperSTTServiceMLX):
        """Pipecat's MLX service takes no word list, so the transcription is our own."""

        async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
            sound = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768
            detail: dict[str, Any] = {}
            try:
                if spoken := await asyncio.to_thread(foreign, sound):
                    logger.info("voice: left out speech that is not English ({})", spoken)
                    self.last_detail = {"raw": "", "segments": None, "language": spoken}
                    return
                text = await asyncio.to_thread(transcribe, sound, True, hint(), detail)
            except Exception as error:
                yield ErrorFrame(error=f"Speech recognition failed: {type(error).__name__}")
                return
            self.last_detail = detail
            if text:
                yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), None)

    logger.info("voice: speech recognition is {} on the GPU", MLX_TURBO)
    # loads the model before the operator speaks
    transcribe(np.zeros(RATE, np.float32), scores=False)
    options: dict[str, Any] = {"model": MLX_TURBO}
    return timed(OnGPU(settings=OnGPU.Settings(**options)))
