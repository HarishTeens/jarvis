import asyncio
import json

import numpy as np
from loguru import logger
from pipecat.frames.frames import TranscriptionFrame

from jarvis.workspace import speaker


def tone(seconds, quiet=0.5):
    """Sound with silence before and after it."""
    loud = 0.3 * np.sin(np.arange(int(seconds * speaker.RATE)) / 5)
    silence = np.zeros(int(quiet * speaker.RATE))
    return np.concatenate([silence, loud, silence]).astype(np.float32)


def clip(sound):
    return (sound * 32767).astype(np.int16).tobytes()


def matcher(match):
    other = np.sqrt(1 - match**2)
    return speaker.Matcher(np.array([1.0, 0.0]), lambda sound: np.array([match, other]))


def logged(act):
    lines = []
    sink = logger.add(lines.append, format="{message}")
    try:
        act()
    finally:
        logger.remove(sink)
    return "".join(lines)


def test_the_quiet_around_the_speech_is_not_scored():
    assert abs(len(speaker.speech(tone(1.0))) / speaker.RATE - 1.0) < 0.05
    assert len(speaker.speech(np.zeros(speaker.RATE, np.float32))) == 0


def test_the_log_has_the_match_and_the_lengths():
    high = logged(lambda: matcher(0.9).score(1, clip(tone(2.0)), speaker.RATE))
    assert "1: 0.90, at or above the test cut-off 0.69, 2.0s of speech in a 3.0s clip" in high
    low = logged(lambda: matcher(0.4).score(2, clip(tone(1.0)), speaker.RATE))
    assert "2: 0.40, below" in low and "log only" in low
    short = logged(lambda: matcher(0.9).score(3, clip(tone(0.1)), speaker.RATE))
    assert "too short to score" in short


async def test_every_clip_is_transcribed_whatever_the_match_and_without_waiting():
    release = asyncio.Event()

    class Service:
        sample_rate = speaker.RATE

        async def run_stt(self, audio):
            yield TranscriptionFrame("run the tests", "u", "t")

    held = matcher(0.1)  # a voice that matches badly

    async def slow(number, audio, rate):
        await release.wait()

    held._log = slow
    service = speaker.watched(Service(), held)
    frames = [frame async for frame in service.run_stt(clip(tone(1.0)))]
    assert [frame.text for frame in frames] == ["run the tests"]
    assert len(held._tasks) == 1  # the score still runs
    release.set()
    await asyncio.gather(*held._tasks)


async def test_a_failing_score_disturbs_nothing():
    def broken(sound):
        raise RuntimeError("secret detail")

    held = speaker.Matcher(np.array([1.0, 0.0]), broken)
    lines = []
    sink = logger.add(lines.append, format="{message}")
    try:
        held.note(clip(tone(1.0)), speaker.RATE)
        await asyncio.gather(*held._tasks)
    finally:
        logger.remove(sink)
    assert "failed: RuntimeError" in "".join(lines) and "secret" not in "".join(lines)


def test_the_test_is_off_with_no_profile_or_a_broken_one(tmp_path):
    assert speaker.load(tmp_path) is None
    (tmp_path / speaker.PROFILE).write_text(json.dumps({"voice": [1.0, 0.0]}))
    assert speaker.load(tmp_path) is None  # no model
    (tmp_path / speaker.PROFILE).write_text("{")
    assert speaker.load(tmp_path) is None
