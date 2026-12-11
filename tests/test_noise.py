import asyncio
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from jarvis.workspace import noise

RATE = noise.RATE
SHIPPED = noise.SHIPPED


@pytest.fixture(autouse=True)
def nothing_shipped(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(noise, "SHIPPED", tmp_path_factory.mktemp("shipped"))


def tone(hz: float, seconds: float = 1.0, level: float = 0.3) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    return (level * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))


@pytest.mark.parametrize("key", ["none", "highpass", "gate"])
def test_a_stream_gives_back_as_many_samples_as_it_is_given_at_any_chunking(key):
    sound = np.random.default_rng(1).normal(0, 0.05, RATE).astype(np.float32)
    stream = noise.make(key)
    sizes = np.random.default_rng(2).integers(1, 700, 200)
    got, at = 0, 0
    for size in sizes:
        chunk = sound[at : at + size]
        at += size
        got += len(stream.process(chunk))
        assert got == at or at > len(sound)


def test_the_high_pass_takes_out_a_rumble_and_leaves_speech_pitch():
    stream = noise.make("highpass")
    low = stream.process(tone(40))
    stream.reset()
    high = stream.process(tone(500))
    assert rms(low[4000:]) < 0.1 * rms(tone(40))
    assert rms(high[4000:]) > 0.9 * rms(tone(500))


def test_the_gate_turns_a_steady_hum_down_and_lets_a_louder_voice_through():
    hum = np.random.default_rng(3).normal(0, 0.02, RATE * 4).astype(np.float32)
    stream = noise.make("gate")
    out = stream.process(hum)
    assert rms(out[-RATE:]) < 0.5 * rms(hum[-RATE:])
    voiced = np.concatenate([hum, hum[:RATE] + tone(300, 1.0, 0.3)])
    out = noise.make("gate").process(voiced)
    assert rms(out[-RATE // 2 :]) > 0.5 * rms(voiced[-RATE // 2 :])


def test_a_room_profile_must_fit_and_a_filter_that_needs_one_says_so():
    with pytest.raises(ValueError):
        noise.Gate(np.ones(10))
    with pytest.raises(ValueError, match="room profile"):
        noise.make("learned")
    with pytest.raises(ValueError, match="too short"):
        noise.profile_of(np.zeros(100))
    profile = noise.profile_of(np.random.default_rng(4).normal(0, 0.02, RATE * 2))
    assert profile.shape == (257,)
    assert isinstance(noise.make("learned", profile), noise.Gate)


def test_an_unknown_filter_cannot_be_made():
    with pytest.raises(ValueError):
        noise.make("nonsense")


def test_settings_survive_a_save_and_bad_files_give_the_defaults(tmp_path: Path):
    assert noise.Settings.load(tmp_path) == noise.Settings()
    noise.Settings("highpass", 0.8, 0.5).save(tmp_path)
    got = noise.Settings.load(tmp_path)
    assert (got.filter, got.confidence, got.min_volume) == ("highpass", 0.8, 0.5)
    (tmp_path / noise.FILE).write_text(
        json.dumps({"filter": "x", "confidence": 9, "min_volume": -3})
    )
    got = noise.Settings.load(tmp_path)
    assert (got.filter, got.confidence, got.min_volume) == ("none", 0.95, 0.0)
    (tmp_path / noise.FILE).write_text("{not json")
    assert noise.Settings.load(tmp_path) == noise.Settings()


def test_the_voice_has_no_filter_unless_one_is_saved_and_can_run(tmp_path: Path):
    assert noise.live(tmp_path) is None
    noise.Settings("learned").save(tmp_path)  # needs a profile that is not there
    assert noise.live(tmp_path) is None
    noise.Settings("highpass").save(tmp_path)
    assert isinstance(noise.live(tmp_path), noise.LiveFilter)


def test_a_computer_with_nothing_saved_uses_what_the_repository_holds(tmp_path, monkeypatch):
    monkeypatch.setattr(noise, "SHIPPED", SHIPPED)
    assert noise.Settings.load(tmp_path).filter == "learned"
    assert noise.saved_profile(tmp_path) is not None
    assert isinstance(noise.live(tmp_path), noise.LiveFilter)
    noise.Settings("none").save(tmp_path)  # its own choice counts first
    assert noise.live(tmp_path) is None


def test_the_live_filter_works_on_bytes_and_leaves_the_sound_when_it_fails():
    class Broken:
        def process(self, chunk):
            raise RuntimeError

        def reset(self):
            pass

    audio = (tone(300, 0.1) * 32767).astype(np.int16).tobytes()
    live = noise.LiveFilter(noise.make("highpass"))
    assert len(asyncio.run(live.filter(audio))) == len(audio)
    assert asyncio.run(noise.LiveFilter(Broken()).filter(audio)) == audio
    other = noise.LiveFilter(noise.make("highpass"))
    asyncio.run(other.start(48_000))
    assert asyncio.run(other.filter(audio)) == audio  # not 16 kHz: left alone


def load_lab():
    path = Path(__file__).parent.parent / "scripts" / "noise_lab.py"
    spec = importlib.util.spec_from_file_location("noise_lab", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_lab_runs_every_filter_on_one_sound_and_saves_a_choice(tmp_path: Path):
    lab = load_lab().Lab(tmp_path)
    pcm = (np.random.default_rng(5).normal(0, 0.02, 4096) * 32767).astype(np.int16).tobytes()
    for _ in range(20):
        lab.feed(pcm)
    by = {f["key"]: f for f in lab.state()["filters"]}
    assert by["learned"]["error"]  # no profile yet
    assert not by["gate"]["listening"] and by["gate"]["level"] < by["none"]["level"]
    lab.record_room(True)
    for _ in range(5):
        lab.feed(pcm)
    assert lab.record_room(False) == ""
    assert lab.state()["profile"] and (tmp_path / noise.PROFILE).exists()
    lab.set_vad(0.9, 0.7)
    assert lab.use("gate") == "" and lab.use("nonsense")
    assert noise.Settings.load(tmp_path).filter == "gate"
    assert noise.Settings.load(tmp_path).confidence == 0.9


def test_the_lab_cuts_each_stretch_of_speech_into_a_clip_and_shows_its_words(tmp_path: Path):
    module = load_lab()
    clips: list[int] = []

    def words(sound):
        clips.append(len(sound))
        return "Thank you." if len(clips) == 1 else "run the tests"

    lab = module.Lab(tmp_path, words)
    lane = lab.lanes["none"]
    quiet, speech, vad = bytes(3200), b"\x01\x00" * 1600, module.VADState
    for _ in range(20):
        assert lane.collect(quiet, vad.QUIET) == b""
    assert lane.collect(speech, vad.SPEAKING) == b""
    assert lane.collect(speech, vad.STOPPING) == b""
    clip = lane.collect(quiet, vad.QUIET)
    assert len(clip) == module.PRE_ROLL + 2 * len(speech) + len(module.PADDING)
    lines = [{}, {}]
    for line in lines:
        lab.transcriber.add(clip, line)
    lab.transcriber.wanted.join()
    assert lines[0] == {"text": "Thank you.", "note": "Jarvis would ignore this"}
    assert lines[1] == {"text": "run the tests", "note": ""}
