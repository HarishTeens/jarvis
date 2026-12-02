"""Tells speech in another language from English, so that it is left alone. Whisper is told
to write English, and would otherwise turn other languages into English words.

A tiny Whisper looks first, in a hundredth of a second. Only a clip that it does not take
for English goes to the large model, which was right on all the operator's recordings but
takes about half a second. Very short speech is not judged: neither model is reliable on
it, and a "stop" must always get through.

Anything that goes wrong lets the clip through."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from loguru import logger

from . import speaker

TINY = "mlx-community/whisper-tiny"
SHORTEST_SECONDS = 1.6  # of speech; below this the language is a guess
CLEARLY = 0.5  # the tiny model is this sure of English: no second look
LEAST = 0.5  # the large model likes another language, and gives English less than this

# sound -> (how likely English, the likeliest language)
Judge = Callable[[np.ndarray], tuple[float, str]]


def other(sound: np.ndarray, quick: Judge | None, full: Judge) -> str:
    """The language of speech that is not English; empty when it is, or may be."""
    try:
        if len(speaker.speech(sound)) < SHORTEST_SECONDS * speaker.RATE:
            return ""
        if quick is not None and quick(sound)[0] >= CLEARLY:
            return ""
        english, likeliest = full(sound)
    except Exception as error:  # a failed check must not lose what was said
        logger.warning("voice: the language check failed: {}", type(error).__name__)
        return ""
    return likeliest if english < LEAST and likeliest != "en" else ""


def judge(repo: str) -> Judge:
    """A model on the Mac GPU as a judge. Blocks while it loads. Never downloads."""
    import mlx.core as mx
    from huggingface_hub import snapshot_download
    from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
    from mlx_whisper.transcribe import ModelHolder

    path = snapshot_download(repo, local_files_only=True)
    if repo == TINY:
        from mlx_whisper.load_models import load_model

        model = load_model(path, dtype=mx.float16)
        held = lambda: model  # noqa: E731
    else:  # the one that transcribes, so that it is in memory once
        held = lambda: ModelHolder.get_model(repo, mx.float16)  # noqa: E731

    def judged(sound: np.ndarray) -> tuple[float, str]:
        model = held()
        mel = log_mel_spectrogram(sound, n_mels=model.dims.n_mels, padding=N_SAMPLES)
        _, odds = model.detect_language(pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16))
        return float(odds.get("en", 0.0)), max(odds, key=odds.get)

    if repo == TINY:
        # MLX computes some of a model's arrays only when first used, and ties them to the
        # thread that made them. Used here, they work from any thread afterwards.
        judged(np.zeros(speaker.RATE, np.float32))
    return judged
