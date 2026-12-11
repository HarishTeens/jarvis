import asyncio

import pytest

from jarvis.workspace import speech as speech_module
from jarvis.workspace.speech import Speech
from jarvis.workspace.voice import service


def make():
    log = []

    async def speak(text):
        log.append(("say", text))

    async def focus(tab):
        log.append(("focus", tab))

    return Speech(speak, focus), log


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


async def play(speech):
    speech.voice_started()
    speech.voice_stopped()
    await settle()


async def test_a_tab_comes_forward_as_its_line_starts():
    speech, log = make()
    speech.say("one", "a")
    speech.say("two", "b")
    await settle()
    assert log == [("focus", "a"), ("say", "one")]
    await play(speech)
    assert log[2:] == [("focus", "b"), ("say", "two")]
    speech.close()


async def test_talking_over_drops_the_rest_and_its_tab_switches():
    speech, log = make()
    epoch = speech.epoch
    speech.say("one", "a", epoch)
    speech.say("two", "b", epoch)
    await settle()
    speech.voice_started()
    speech.operator_started()
    await settle()
    assert not speech.say("three", "c", epoch)
    speech.operator_stopped()
    await settle()
    assert [entry for entry in log if entry[0] == "focus"] == [("focus", "a")]
    assert speech.say("new answer", epoch=speech.epoch)
    speech.close()


async def test_nothing_is_said_while_the_operator_talks():
    speech, log = make()
    speech.operator_started()
    speech.say("an update")
    await settle()
    assert log == []
    speech.operator_stopped()
    await settle()
    assert log == [("say", "an update")]
    speech.close()


async def test_speaking_with_nothing_to_drop_keeps_the_coming_reply():
    speech, _ = make()
    epoch = speech.epoch
    speech.operator_started()
    speech.operator_stopped()
    assert speech.say("reply", epoch=epoch)
    speech.close()


LINE = "To test it, ask: Jarvis, can you hear me?"
ASKED = "Jarvis, can you hear me?"


@pytest.fixture
def clock(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(speech_module.time, "monotonic", lambda: now[0])
    return now


async def sounding(clock, text=LINE):
    """A line whose audio plays from 100 to 105."""
    speech, _ = make()
    speech.say(text)
    await settle()
    speech.voice_started()
    clock[0] = 105.0
    return speech


async def test_the_operator_can_repeat_the_voice_once_it_is_quiet(clock):
    speech = await sounding(clock)
    speech.voice_stopped()
    clock[0] = 109.0
    assert speech.echo(ASKED, 106.1) is None
    assert speech.echo(ASKED, 108.0) is None
    speech.close()


async def test_the_speaker_heard_during_or_just_after_the_voice_is_an_echo(clock):
    speech = await sounding(clock)
    assert speech.echo(ASKED, 102.0).after_end is None  # it still plays
    speech.voice_stopped()
    clock[0] = 130.0  # a late transcript changes nothing: the start of speech counts
    assert speech.echo(ASKED, 102.0).after_end is None  # also when it cut the voice off
    assert speech.echo(ASKED, 105.9).after_end == pytest.approx(0.9)
    assert speech.echo(ASKED, 99.9)  # the start is an estimate
    assert speech.echo(ASKED, 98.0) is None  # before the voice
    speech.close()


async def test_other_words_and_short_answers_are_not_an_echo(clock):
    speech = await sounding(clock, "The tests failed. Should I ask it to push the fix anyway?")
    assert speech.echo("should I ask it to push the fix anyway", 101.0)
    assert speech.echo("push the fix", 101.0) is None
    assert speech.echo("no, run the linter first and show me the output", 101.0) is None
    speech.close()


async def test_the_first_speech_of_a_turn_gives_its_start(clock):
    speech, _ = make()
    speech.speech_began(0.2)
    clock[0] = 104.0
    speech.speech_began(0.2)  # after a pause in the same turn
    assert speech.take_onset() == pytest.approx(99.8)
    speech.speech_began(0.2)
    assert speech.take_onset() == pytest.approx(103.8)
    speech.close()


async def test_a_merge_request_is_spelled_for_the_voice_and_not_called_mister():
    assert speech_module.pronounced("2 MRs open; merge the MR.") == "2 M R's open; merge the M R."
    assert speech_module.pronounced("The MR's tests, !42 (MR)") == "The M R's tests, !42 (M R)"
    for left in ("Mr. Smith", "Mrs Smith", "MRI scan", "HMRC", "mrs"):
        assert speech_module.pronounced(left) == left
    speech, log = make()
    speech.say("Two MRs are open.")
    await settle()
    assert log == [("say", "Two M R's are open.")]
    assert speech._line == "Two MRs are open."  # an echo is matched with the words as written
    speech.close()


def test_only_engines_on_this_computer_are_used():
    cloud = {
        "JARVIS_STT": "deepgram",
        "JARVIS_STT_MODEL": "nova",
        "JARVIS_TTS": "openai",
    }
    assert (service("stt", cloud).provider, service("stt", cloud).model) == ("whisper", "")
    assert (service("tts", cloud).provider, service("tts", cloud).voice) == ("kokoro", "af_heart")
    mine = {"JARVIS_TTS": "kokoro", "JARVIS_TTS_VOICE": "bm_daniel"}
    assert service("tts", mine).voice == "bm_daniel"


def test_commit_hashes_are_never_spoken_and_the_rest_reads_on():
    said = speech_module.pronounced
    assert said("Committed a654964 and pushed.") == "Committed and pushed."
    assert said("Pushed c7adfe3 to main, 2d407c1 before it.") == "Pushed to main, before it."
    assert said("Fixed in (4e427d7).") == "Fixed in."
    assert said("Range a654964..c7adfe3 is clean") == "Range is clean"
    assert said("sha 5b8456748f9f6d1d4a7c2b0e9a3c1f8d7e6b5a49 done") == "sha done"
    assert said("Commit A654964 landed") == "Commit landed"
    for kept in (
        "Ticket WC-2520 and 2520000 rows",  # a number is not a hash
        "She defaced it",  # a word is not one
        "badface and deadbeef",  # letters alone
        "abc123 is short",  # too short to be one
        "The MR has 12 files",
    ):
        assert said(kept) == kept.replace("The MR", "The M R")
    assert said("Done.\nSecond line a654964 ok") == "Done.\nSecond line ok"


async def test_what_the_voice_is_given_has_no_hash_but_the_screen_line_keeps_it():
    spoken = []

    async def speak(text):
        spoken.append(text)
        speech.voice_started()
        speech.voice_stopped()

    async def focus(tab):
        pass

    speech = speech_module.Speech(speak, focus)
    speech.say("Committed a654964 and pushed.")
    await asyncio.sleep(0.05)
    speech.close()
    assert spoken == ["Committed and pushed."]
