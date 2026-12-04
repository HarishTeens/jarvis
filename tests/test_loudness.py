import sys
import types

import numpy as np

from jarvis.workspace import loudness, stt


def tone(amplitude, seconds=1.0):
    return (amplitude * np.sin(np.arange(int(seconds * 16000)) / 5)).astype(np.float32)


def level(sound):
    loud = sound[np.abs(sound) > 0.05 * np.abs(sound).max()]
    return float(np.sqrt(np.mean(loud.astype(np.float64) ** 2)))


def test_a_quiet_clip_is_turned_up_to_the_target():
    quiet = tone(0.05)
    assert abs(level(loudness.boost(quiet)) - loudness.TARGET) < 0.002
    assert loudness.boost(quiet).dtype == np.float32


def test_a_loud_clip_is_left_as_it_is_and_nothing_is_turned_down():
    for sound in (tone(0.5), tone(1.0)):
        assert np.array_equal(loudness.boost(sound), sound)


def test_the_gain_has_limits():
    faint = tone(0.006)
    assert np.isclose(np.abs(loudness.boost(faint)).max() / 0.006, loudness.MOST, rtol=0.01)
    peaked = tone(0.02)
    peaked[100] = 0.8  # one click: it must not be pushed past the top
    assert np.abs(loudness.boost(peaked)).max() <= loudness.PEAK + 1e-6


def test_silence_and_nothing_stay():
    for sound in (np.zeros(16000, np.float32), np.zeros(0, np.float32), tone(0.002)):
        assert np.array_equal(loudness.boost(sound), sound)


def test_whisper_gets_the_louder_sound(monkeypatch):
    got = []

    def transcribe(sound, **options):
        got.append(sound)
        return {"segments": []}

    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=transcribe))
    quiet = tone(0.05)
    stt.transcribe(quiet, scores=False)
    assert level(got[0]) > 1.5 * level(quiet) and np.abs(quiet).max() < 0.051  # a copy
