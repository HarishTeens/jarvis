import asyncio
import base64
import io
import json
import stat
import sys
import types
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pipecat.frames.frames import (
    EndFrame,
    ErrorFrame,
    InputAudioRawFrame,
    TranscriptionFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.workers.runner import WorkerRunner

from jarvis.workspace import app, cliplog, speaker, stt, voice
from jarvis.workspace.cliplog import ClipError, ClipLog, Recorder
from jarvis.workspace.orchestrator import TOOLS, Orchestrator
from jarvis.workspace.vocabulary import Vocabulary
from test_workspace import make

RATE = 16_000


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def sound(seconds, loud=0.2):
    wave_ = loud * np.sin(np.arange(int(seconds * RATE)) / 5)
    return (wave_ * 32767).astype(np.int16).tobytes()


def turned_on(tmp_path, **kwargs):
    log = ClipLog(tmp_path / "clips", **kwargs)
    log.set(True, 7)
    return log


def only(log):
    (clip,), total, _ = log.list(10)
    assert total == 1
    return clip


class Service:
    """A speech service as the recorder sees it: it cuts on a stop frame."""

    sample_rate = RATE
    _trailing_silence_secs = 0.5

    def __init__(self, clock, texts=("run the tests",), detail=None, takes=0.0, failure=None):
        self.clock, self.texts, self.detail = clock, list(texts), detail
        self.takes, self.failure = takes, failure
        self.sent = []

    async def process_frame(self, frame, direction):
        pass

    async def run_stt(self, audio):
        self.sent.append(audio)
        self.clock.now += self.takes
        self.last_detail = self.detail
        if self.failure == "raise":
            raise RuntimeError("no model")
        if self.failure:
            yield ErrorFrame(error="Speech recognition failed")
        for text in self.texts:
            yield TranscriptionFrame(text, "u", "t")


async def cut(service):
    await service.process_frame(VADUserStoppedSpeakingFrame(stop_secs=0.8), None)


async def transcribe(service, audio):
    return [frame async for frame in service.run_stt(audio)]


def test_the_log_is_off_until_turned_on_and_makes_no_folder(tmp_path):
    log = ClipLog(tmp_path / "clips")
    assert log.status() == {"on": False, "days": 7, "most_bytes": cliplog.MOST_BYTES}
    assert log.list(10) == ([], 0, 0) and not (tmp_path / "clips").exists()


async def test_while_off_clips_pass_through_and_nothing_is_saved(tmp_path):
    clock = Clock()
    log = ClipLog(tmp_path / "clips", clock=clock)
    service = Recorder(log).tap(Service(clock))
    await cut(service)
    audio = sound(1.0)
    assert [f.text for f in await transcribe(service, audio)] == ["run the tests"]
    assert service.sent == [audio] and not (tmp_path / "clips").exists()


async def test_turning_it_off_before_whisper_gets_a_clip_saves_nothing(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    service = Recorder(log).tap(Service(clock))
    await cut(service)
    log.set(False, 7)
    await transcribe(service, sound(1.0))
    # a clip cut while off is not saved either, even if the log is on when Whisper gets it
    await cut(service)
    log.set(True, 7)
    await transcribe(service, sound(1.0))
    assert log.list(10)[1] == 0


def test_the_setting_is_kept_and_only_this_account_can_read(tmp_path):
    log = turned_on(tmp_path)
    log.set(True, 30)
    name = log.add(sound(0.5), RATE, {"began": 1.0})
    again = ClipLog(tmp_path / "clips")
    assert (again.on, again.days) == (True, 30)
    assert stat.S_IMODE((tmp_path / "clips").stat().st_mode) == 0o700
    files = list((tmp_path / "clips").iterdir())
    assert {f.name for f in files} == {"settings.json", f"{name}.json", f"{name}.wav"}
    assert all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in files)
    with wave.open(io.BytesIO(again.audio(name))) as file:
        assert file.getframerate() == RATE and file.readframes(file.getnframes()) == sound(0.5)
    with pytest.raises(ClipError):
        log.set(True, 365)


def test_old_clips_go_also_while_the_log_is_off(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    old = log.add(sound(0.1), RATE, {})
    log.label(old, "me")  # a clip with a mark is not kept longer
    clock.now += 5 * 86400
    new = log.add(sound(0.1), RATE, {})
    log.set(False, 7)
    clock.now += 3 * 86400
    assert [c["id"] for c in ClipLog(tmp_path / "clips", clock=clock).list(10)[0]] == [new]
    log.set(False, 1)  # a shorter time counts at once
    assert log.list(10)[1] == 0 and not list((tmp_path / "clips").glob("clip-*"))


def test_over_the_size_limit_the_oldest_go_first(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock, most_bytes=70_000)
    names = []
    for _ in range(5):
        clock.now += 1
        names.append(log.add(sound(1.0), RATE, {}))  # about 32 kB each
    clips, total, used = log.list(10)
    assert [c["id"] for c in clips] == names[:-3:-1] and total == 2 and used <= 70_000
    assert len(list((tmp_path / "clips").glob("clip-*"))) == 4


def test_corrections_marks_and_deleting(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    first = log.add(sound(0.1), RATE, {"heard": "air pods"})
    clock.now += 1
    second = log.add(sound(0.1), RATE, {"heard": "stop"})
    log.fix(first, "  AirPods  ")
    log.label(first, "someone_else")
    kept = {c["id"]: c for c in log.list(10)[0]}[first]
    assert (kept["heard"], kept["corrected"], kept["label"]) == (
        "air pods",
        "AirPods",
        "someone_else",
    )
    log.fix(first, None)
    log.label(first, "")
    kept = {c["id"]: c for c in log.list(10)[0]}[first]
    assert (kept["corrected"], kept["label"]) == (None, "")
    with pytest.raises(ClipError):
        log.label(first, "the dog")
    log.delete(first)
    assert only(log)["id"] == second
    # a deleted clip does not come back when the voice has more to say about it
    assert log.update(first, {"final": "late"}) is False and log.list(10)[1] == 1
    with pytest.raises(ClipError):
        log.fix(first, "x")
    log.delete_all()
    assert log.list(10) == ([], 0, 0) and ClipLog(tmp_path / "clips").on


def test_a_clip_id_cannot_reach_other_files(tmp_path):
    log = turned_on(tmp_path)
    outside = tmp_path / "token.wav"
    outside.write_bytes(b"secret")
    for name in ("../token", "settings", "clip-0000000000000-abcdef/../../token"):
        for act in (log.audio, log.delete, lambda n: log.label(n, "me")):
            with pytest.raises(ClipError):
                act(name)
    assert outside.read_bytes() == b"secret"


async def test_a_clip_has_its_times_texts_and_scores(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    segments = [{"text": "Run the tests", "kept": True}, {"text": "Thank you.", "kept": False}]
    detail = {"raw": "Run the tests Thank you.", "segments": segments}
    changes = []
    recorder = Recorder(log, lambda: changes.append(1))
    service = recorder.tap(Service(clock, ("Run the tests",), detail, takes=2.0))
    cut_at = clock.now
    await cut(service)
    clock.now += 4.0  # it waits for the clip before it
    await transcribe(service, sound(3.5))  # of which 0.5 s is silence that pipecat added
    waiting = only(log)
    assert waiting["ignored"] is None and waiting["final"] is None
    clock.now += 1.0
    names = recorder.take("Run the tests")
    recorder.shown(names, "run the tests")
    clip = only(log)
    assert clip["began"] == pytest.approx(cut_at - 3.0) and clip["ended"] == cut_at
    assert (clip["quiet"], clip["seconds"]) == (0.8, 3.5)
    assert [clip[k] - cut_at for k in ("received", "finished", "shown")] == [4.0, 6.0, 7.0]
    assert (clip["raw"], clip["heard"]) == ("Run the tests Thank you.", "Run the tests")
    assert (clip["final"], clip["ignored"], clip["shared"]) == ("run the tests", False, 1)
    assert clip["segments"] == segments and -18 < clip["level"] < -16
    assert changes


@pytest.mark.parametrize(
    ("texts", "detail", "failure", "reason"),
    [
        ((), {"raw": "", "segments": []}, None, cliplog.NO_WORDS),
        ((), {"raw": "Thank you.", "segments": []}, None, cliplog.LEFT_OUT),
        ((), None, "frame", cliplog.FAILED),
        ((), None, "raise", cliplog.FAILED),
    ],
)
async def test_a_clip_with_no_words_is_logged_as_ignored(tmp_path, texts, detail, failure, reason):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    service = Recorder(log).tap(Service(clock, texts, detail, failure=failure))
    await cut(service)
    if failure == "raise":
        with pytest.raises(RuntimeError):
            await transcribe(service, sound(1.0))
    else:
        await transcribe(service, sound(1.0))
    clip = only(log)
    assert (clip["ignored"], clip["reason"], clip["final"]) == (True, reason, None)
    assert clip["raw"] == (detail or {}).get("raw", "") and clip["finished"] is not None


async def test_several_clips_can_make_one_message(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    recorder = Recorder(log)
    service = Service(clock)
    recorder.tap(service)
    for text in ("stop", "run the  tests", "stop", "and then wait"):
        service.texts = [text]
        clock.now += 1
        await cut(service)
        await transcribe(service, sound(0.5))
    first = recorder.take("stop run the tests stop")
    assert len(first) == 3
    recorder.shown(first, "stop. Run the tests. Stop")
    rest = recorder.take("and then wait")
    recorder.dropped(rest, "a lone thank you")
    clips = list(reversed(log.list(10)[0]))
    assert [c["shared"] for c in clips] == [3, 3, 3, 1]
    assert [c["ignored"] for c in clips] == [False, False, False, True]
    assert clips[3]["reason"] == "a lone thank you" and clips[3]["final"] is None


async def test_a_clip_that_becomes_no_message_is_ignored(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    recorder = Recorder(log)
    service = recorder.tap(Service(clock, ("never sent",)))
    await cut(service)
    await transcribe(service, sound(0.5))
    assert recorder.take("something else") == [] and only(log)["ignored"] is None
    clock.now += cliplog.STALE_SECONDS + 1
    recorder.take("something else")
    assert (only(log)["ignored"], only(log)["reason"]) == (True, cliplog.NEVER_SENT)


async def test_the_end_of_a_session_settles_its_clips(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    recorder = Recorder(log)
    service = Service(clock, ("heard",))
    slow = asyncio.Event()
    run = service.run_stt

    async def run_stt(audio):
        if audio == sound(0.2):
            await slow.wait()
        async for frame in run(audio):
            yield frame

    service.run_stt = run_stt
    recorder.tap(service)
    await cut(service)
    await transcribe(service, sound(0.5))
    clock.now += 1
    await cut(service)
    running = asyncio.create_task(transcribe(service, sound(0.2)))
    await asyncio.sleep(0.01)
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)
    recorder.close()
    unfinished, unsent = log.list(10)[0]
    assert (unsent["reason"], unfinished["reason"]) == (cliplog.SESSION_ENDED, cliplog.UNFINISHED)
    assert unsent["ignored"] and unfinished["ignored"]


async def test_a_second_part_of_one_clip_replaces_its_text(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    recorder = Recorder(log)
    service = recorder.tap(Service(clock, ("run the", "tests")))
    await cut(service)
    await transcribe(service, sound(0.5))
    assert only(log)["heard"] == "run the tests"
    assert len(recorder.take("run the tests")) == 1


async def test_a_failing_log_does_not_disturb_the_voice(tmp_path, monkeypatch):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)

    def full(*args):
        raise OSError("disk full")

    for broken in ("add", "update"):
        with monkeypatch.context() as patch:
            patch.setattr(log, broken, full)
            recorder = Recorder(log)
            service = recorder.tap(Service(clock))
            await cut(service)
            assert [f.text for f in await transcribe(service, sound(0.5))] == ["run the tests"]
            recorder.shown(recorder.take("run the tests"), "run the tests")
            recorder.close()


async def test_the_speaker_score_is_added_when_it_is_ready(tmp_path):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    matcher = speaker.Matcher(np.array([1.0, 0.0]), lambda _: np.array([0.8, 0.6]))
    service = speaker.watched(Service(clock), matcher)
    Recorder(log).tap(service)
    await cut(service)
    await transcribe(service, sound(1.0))
    for _ in range(100):
        if only(log)["match"] is not None:
            break
        await asyncio.sleep(0.01)
    assert only(log)["match"] == 0.8


async def test_with_pipecat_each_clip_keeps_its_own_cut_time_while_it_waits(tmp_path):
    """The real service cuts and queues the clips: the second waits for the first."""

    class Slow(SegmentedSTTService):
        def __init__(self):
            super().__init__(sample_rate=RATE)
            self.count = 0

        @property
        def wants_wav_segments(self):
            return False

        async def run_stt(self, audio):
            self.count += 1
            await asyncio.sleep(0.6 if self.count == 1 else 0.0)
            yield TranscriptionFrame(f"clip {self.count}", "u", "t")

    log = turned_on(tmp_path)
    service = Recorder(log).tap(Slow())
    worker = PipelineWorker(
        Pipeline([service]),
        enable_rtvi=False,
        params=PipelineParams(audio_in_sample_rate=RATE),
    )

    async def talk():
        await asyncio.sleep(0.2)
        for seconds in (1.0, 2.0):
            await worker.queue_frame(VADUserStartedSpeakingFrame(start_secs=0.2))
            pcm = sound(seconds)
            for at in range(0, len(pcm), 640):
                frame = InputAudioRawFrame(pcm[at : at + 640], RATE, 1)
                await worker.queue_frame(frame)
            await asyncio.sleep(0.05)
            await worker.queue_frame(VADUserStoppedSpeakingFrame(stop_secs=0.8))
            await asyncio.sleep(0.1)
        await asyncio.sleep(1.0)
        await worker.queue_frame(EndFrame())

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    talking = asyncio.create_task(talk())
    await asyncio.wait_for(runner.run(), 20)
    await talking
    second, first = log.list(10)[0]
    assert (first["heard"], second["heard"]) == ("clip 1", "clip 2")
    assert (first["seconds"], second["seconds"]) == (1.5, 2.5)
    assert first["received"] - first["ended"] < 0.1
    assert second["received"] - second["ended"] > 0.3  # it waited behind the first
    for clip, seconds in ((first, 1.0), (second, 2.0)):
        assert clip["ended"] - clip["began"] == pytest.approx(seconds, abs=0.01)


def test_whisper_gives_all_it_wrote_and_its_scores(monkeypatch):
    def part(text, no_speech):
        return {
            "start": 0.0,
            "end": 1.0,
            "text": text,
            "no_speech_prob": no_speech,
            "avg_logprob": -0.4,
            "compression_ratio": 1.2,
        }

    found = {"segments": [part(" Run it.", 0.1), part(" Thank you.", 0.9)]}
    fake = types.SimpleNamespace(transcribe=lambda *a, **k: found)
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake)
    detail = {}
    assert stt.transcribe(np.zeros(10), detail=detail) == "Run it."
    assert detail["raw"] == "Run it. Thank you."
    assert [s["kept"] for s in detail["segments"]] == [True, False]
    assert detail["segments"][1] == {
        "start": 0.0,
        "end": 1.0,
        "text": "Thank you.",
        "no_speech": 0.9,
        "logprob": -0.4,
        "repetition": 1.2,
        "kept": False,
    }


class Heard:
    muted = False
    collecting = False

    def __init__(self):
        self.vocabulary = Vocabulary(None)
        self.vocabulary.save("Zylqor", ["zil core"])
        self.said = []

    async def hear(self, text):
        self.said.append(text)


class Echoing:
    def echo(self, text, began):
        return "all of it" if text == "I sent that on." else ""

    def acknowledge(self, request):
        pass


@pytest.mark.parametrize(
    ("text", "final", "reason"),
    [
        ("open zil core", "open Zylqor", ""),
        ("thank you", None, "a lone thank you"),
        ("I sent that on.", None, "an echo of Jarvis's own voice"),
        (
            "Commands to a voice agent about coding with Claude Code",
            None,
            "a piece of the word list",
        ),
    ],
)
async def test_the_voice_logs_what_became_of_a_message(tmp_path, text, final, reason):
    clock = Clock()
    log = turned_on(tmp_path, clock=clock)
    recorder = Recorder(log)
    service = recorder.tap(Service(clock, (text,)))
    await cut(service)
    await transcribe(service, sound(0.5))
    agent = Heard()
    await voice.deliver(agent, Echoing(), recorder, voice.Timing(), text, 0.0)
    clip = only(log)
    assert agent.said == ([final] if final else [])
    assert (clip["ignored"], clip["final"], clip["reason"]) == (final is None, final, reason)
    assert (clip["shown"] is None) == (final is None) and clip["heard"] == text


async def test_without_a_log_the_message_still_arrives():
    agent = Heard()
    await voice.deliver(agent, None, None, voice.Timing(), "run the tests", 0.0)
    assert agent.said == ["run the tests"]


class Hub:
    def __init__(self):
        self.sent = []

    async def broadcast(self, event):
        self.sent.append(event)


async def asked(hub, log, kind, **fields):
    answers = []

    async def reply(event):
        answers.append(event)

    await app.clips_command(hub, log, {"type": kind, "request": "r"} | fields, reply)
    assert answers[0]["request"] == "r"
    return answers[0]


async def test_the_page_can_turn_it_on_read_correct_and_delete(tmp_path):
    hub, log = Hub(), ClipLog(tmp_path / "clips")
    listed = await asked(hub, log, "clips_list")
    assert (listed["on"], listed["clips"], listed["total"]) == (False, [], 0)
    assert (await asked(hub, log, "clips_set", on=True, days=1))["type"] == "clips_done"
    assert hub.sent == [{"type": "clips_status"} | log.status()] and log.on
    name = log.add(sound(0.2), RATE, {"heard": "x"})
    await asked(hub, log, "clips_label", id=name, label="noise")
    await asked(hub, log, "clips_fix", id=name, text="y")
    clip = (await asked(hub, log, "clips_list"))["clips"][0]
    assert (clip["label"], clip["corrected"]) == ("noise", "y")
    held = base64.b64decode((await asked(hub, log, "clips_audio", id=name))["sound"])
    assert held == log.audio(name)
    await asked(hub, log, "clips_delete", id=name)
    assert (await asked(hub, log, "clips_list"))["total"] == 0
    log.add(sound(0.2), RATE, {})
    await asked(hub, log, "clips_delete_all")
    assert log.list(10)[1] == 0


async def test_a_request_that_fails_is_always_answered(tmp_path, monkeypatch):
    log = turned_on(tmp_path)
    for kind, fields in (
        ("clips_audio", {"id": "../token"}),
        ("clips_label", {"id": "clip-0000000000000-abcdef", "label": "me"}),
        ("clips_set", {"on": True, "days": 3}),
        ("clips_set", {"on": True, "days": "soon"}),
        ("clips_fix", {}),
    ):
        answer = await asked(Hub(), log, kind, **fields)
        assert answer["type"] == "clips_error" and answer["error"], kind

    def full(*args):
        raise OSError("disk full")

    monkeypatch.setattr(log, "label", full)
    answer = await asked(Hub(), log, "clips_label", id="x", label="me")
    assert answer["type"] == "clips_error"


@pytest.mark.parametrize("has_log", [True, False])
def test_the_page_learns_whether_there_is_a_log(tmp_path, has_log):
    hub, _ = make(tmp_path)

    async def brain(agent):
        raise RuntimeError("unused")

    agent = Orchestrator(hub, brain, trash=tmp_path / "trash")
    log = ClipLog(tmp_path / "clips") if has_log else None
    server = app.create(hub, agent, token="t", port=7861, clips=log)
    client = TestClient(server, base_url="http://127.0.0.1:7861")
    with client.websocket_connect("/ws", headers={"host": "127.0.0.1:7861"}) as socket:
        socket.send_json({"token": "t"})
        assert socket.receive_json()["type"] == "snapshot"
        socket.send_json({"type": "clips_list", "request": "r"})
        if has_log:
            assert socket.receive_json() == {"type": "clips_status"} | log.status()
        assert socket.receive_json() == {"type": "screen_wanted"}
        if has_log:
            assert json.dumps(socket.receive_json()).startswith('{"type": "clips_listed"')
        else:
            assert socket.receive_json()["type"] == "error"


def test_the_orchestrator_has_no_way_to_the_clips():
    assert TOOLS and not [name for name in TOOLS if "clip" in name]
