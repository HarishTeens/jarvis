import asyncio

from voice_relay.workspace.speech import Speech
from voice_relay.workspace.voice import service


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


async def test_the_agents_own_words_are_an_echo_but_short_answers_are_not():
    speech, _ = make()
    speech.say("The tests failed. Should I ask it to push the fix anyway?")
    await settle()
    assert speech.is_echo("should I ask it to push the fix anyway")
    assert not speech.is_echo("push the fix")
    assert not speech.is_echo("no, run the linter first and show me the output")
    speech.close()


def test_only_engines_on_this_computer_are_used():
    cloud = {
        "VOICE_RELAY_STT": "deepgram",
        "VOICE_RELAY_STT_MODEL": "nova",
        "VOICE_RELAY_TTS": "openai",
    }
    assert (service("stt", cloud).provider, service("stt", cloud).model) == ("whisper", "")
    assert (service("tts", cloud).provider, service("tts", cloud).voice) == ("kokoro", "af_heart")
    mine = {"VOICE_RELAY_TTS": "kokoro", "VOICE_RELAY_TTS_VOICE": "bm_daniel"}
    assert service("tts", mine).voice == "bm_daniel"
