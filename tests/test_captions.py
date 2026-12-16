import asyncio

import numpy as np
import pytest
from pipecat.frames.frames import (
    TranscriptionFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)

from jarvis.workspace import captions
from jarvis.workspace.speech import CHECKING, DOING, Speech, acknowledgment, words


class FakeService:
    """The part of a speech service that a caption uses."""

    def __init__(self) -> None:
        self._audio_buffer = bytearray()
        self.seen: list[object] = []

    async def process_frame(self, frame, direction):
        self.seen.append(frame)

    async def run_stt(self, audio):
        yield TranscriptionFrame(text="run the tests", user_id="", timestamp="")


def started():
    return VADUserStartedSpeakingFrame(start_secs=0.2)


def stopped():
    return VADUserStoppedSpeakingFrame(stop_secs=0.8)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(captions, "INTERVAL", 0.02)
    monkeypatch.setattr(captions, "HOLD", 0.2)


def seconds(n: float) -> bytearray:
    return bytearray(np.full(int(captions.RATE * n), 500, np.int16).tobytes())


def test_a_caption_grows_while_speech_is_heard_and_goes_when_the_turn_ends():
    async def go():
        shown: list[str] = []

        async def show(text: str) -> None:
            shown.append(text)

        heard = iter(["run", "run the", "run the tests"])
        service = FakeService()
        live = captions.Captions(show, lambda sound: next(heard, "run the tests"))
        live.tap(service)
        service._audio_buffer = seconds(1.0)
        await service.process_frame(started(), None)
        await asyncio.sleep(0.2)
        assert shown[:3] == ["run", "run the", "run the tests"]
        await service.process_frame(stopped(), None)
        frames = [f async for f in service.run_stt(b"")]  # the real transcript arrives
        assert frames and shown[-1] == "run the tests"
        await live.reset()
        assert shown[-1] == ""

    asyncio.run(go())


def test_nothing_is_read_while_not_allowed_or_before_there_is_sound():
    async def go():
        reads: list[int] = []
        allowed = [False]

        def words_of(sound):
            reads.append(len(sound))
            return "hello"

        async def show(text: str) -> None:
            pass

        service = FakeService()
        live = captions.Captions(show, words_of, lambda: allowed[0])
        live.tap(service)
        await service.process_frame(started(), None)
        service._audio_buffer = seconds(1.0)
        await asyncio.sleep(0.1)
        assert not reads  # Jarvis talks, or the mic is muted
        allowed[0] = True
        service._audio_buffer = seconds(0.1)
        await asyncio.sleep(0.1)
        assert not reads  # too little sound
        service._audio_buffer = seconds(captions.LONGEST + 1)
        await asyncio.sleep(0.1)
        assert not reads  # too long to read in time
        service._audio_buffer = seconds(1.0)
        await asyncio.sleep(0.1)
        assert reads
        await live.close()

    asyncio.run(go())


def test_a_caption_that_never_became_a_message_goes_by_itself():
    async def go():
        shown: list[str] = []

        async def show(text: str) -> None:
            shown.append(text)

        service = FakeService()
        live = captions.Captions(show, lambda sound: "hm")
        live.tap(service)
        service._audio_buffer = seconds(1.0)
        await service.process_frame(started(), None)
        await asyncio.sleep(0.1)
        await service.process_frame(stopped(), None)
        assert shown[-1] == "hm"
        await asyncio.sleep(0.4)
        assert shown[-1] == ""

    asyncio.run(go())


def test_a_failing_reader_or_screen_never_disturbs_the_voice():
    async def go():
        async def broken_show(text: str) -> None:
            raise RuntimeError

        def broken_words(sound):
            raise RuntimeError

        service = FakeService()
        live = captions.Captions(broken_show, broken_words)
        live.tap(service)
        service._audio_buffer = seconds(1.0)
        await service.process_frame(started(), None)
        await asyncio.sleep(0.1)
        await service.process_frame(stopped(), None)
        assert [f async for f in service.run_stt(b"")]  # the transcript still comes
        await live.close()

    asyncio.run(go())


@pytest.mark.parametrize(
    "said",
    [
        "check the status of the scraper session",
        "Jarvis, what is on my calendar today",
        "hey jarvis please run the tests again",
        "can you open the deploy session",
        "start a new session in the api folder",
        "report that I need a spoken confirmation",
        "it's interesting to know why this is slow",
        "run tests",
        "stop",
    ],
)
def test_a_request_gets_a_few_words_at_once(said):
    line = acknowledgment(said)
    assert line in CHECKING + DOING
    assert len(words(line)) <= 3  # longer would count as an echo of the voice


@pytest.mark.parametrize(
    "said", ["yes", "no, Jarvis.", "okay thank you", "la la la la la", "Jarvis", ""]
)
def test_what_is_no_request_gets_nothing(said):
    assert acknowledgment(said) == ""


def test_it_picks_the_kind_and_never_repeats_the_last_line():
    assert acknowledgment("what is the status of the build", pick=lambda o: o[0]) in CHECKING
    assert acknowledgment("run the tests in the api session", pick=lambda o: o[0]) in DOING
    for line in DOING:
        assert acknowledgment("run the tests in the api session", last=line) != line


def test_the_voice_says_it_after_a_request_and_not_when_deaf_or_switched_off():
    async def go():
        said: list[str] = []

        async def speak(text: str) -> None:
            said.append(text)

        async def focus(tab: str) -> None:
            pass

        speech = Speech(speak, focus)
        speech.acknowledge("run the tests in the api session")
        await asyncio.sleep(0.05)
        assert len(said) == 1
        speech.acknowledge("yes")  # an answer
        speech.deaf = True
        speech.acknowledge("run the tests again please")
        speech.deaf = False
        speech.acknowledges = False
        speech.acknowledge("run the tests again please")
        await asyncio.sleep(0.05)
        assert len(said) == 1
        assert not speech.sounding()
        speech.close()

    asyncio.run(go())
