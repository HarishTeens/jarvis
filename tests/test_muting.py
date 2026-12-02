import asyncio
import time

import numpy as np
import pytest

from jarvis.workspace import language, muting, voice
from jarvis.workspace.hub import HubError
from jarvis.workspace.orchestrator import TOOLS
from jarvis.workspace.speech import Speech
from test_orchestrator import setup
from test_overtaken import FakeSpeech


@pytest.mark.parametrize(
    "text",
    ["Jarvis, mute yourself.", "Hey Jervis mute yourself please", "Mute yourself, Jarvis",
     "Jarvis go on mute", "Travis, stop listening.",
     "Jarvis mute itself.", "Jarvis, mute your self"],
)  # fmt: skip
def test_the_request_to_mute_is_heard(text):
    assert muting.asks_to_mute(text)


@pytest.mark.parametrize(
    "text",
    ["mute yourself", "Jarvis", "Tell the session that Jarvis mute yourself should mute",
     "Jarvis, mute the notifications of the scraper", "Jarvis, unmute yourself"],
)  # fmt: skip
def test_other_words_do_not_mute(text):
    assert not muting.asks_to_mute(text)


def test_unmuting_is_found_in_other_talk_only_while_muted():
    for text in ("Jarvis, unmute yourself.", "Jarvis on mute yourself", "unmute Jarvis"):
        assert muting.asks_to_unmute(text, muted=True), text
    long = "and then I told him. Okay Jarvis, unmute yourself, right"
    assert muting.asks_to_unmute(long, muted=True)
    assert not muting.asks_to_unmute(long, muted=False)
    assert muting.asks_to_unmute("Jarvis, unmute yourself", muted=False)
    for text in ("unmute yourself", "Jarvis, what is the time", "Jarvis mute yourself"):
        assert not muting.asks_to_unmute(text, muted=True), text


async def test_while_muted_nothing_but_the_unmute_reaches_jarvis(tmp_path):
    hub, _driver, agent, brain, _tab = await setup(tmp_path)
    events = []

    async def listen(event):
        events.append(event)

    hub.listen(listen)
    agent.voice = spoken = FakeSpeech()
    for said in ("Jarvis, mute yourself", "delete the scraper session", "Jarvis mute yourself"):
        await voice.deliver(agent, None, None, voice.Timing(), said, 0.0)
        await agent.drain()
    assert agent.muted and spoken.deaf and brain.messages == []
    assert [line["who"] for line in agent.log] == ["status"]
    assert "delete" not in str(events) and [t for t, _ in spoken.lines] == ["Mic muted."]
    await voice.deliver(agent, None, None, voice.Timing(), "Jarvis, unmute yourself", 0.0)
    assert not agent.muted and not spoken.deaf and spoken.lines[-1][0] == "Mic on."
    assert [e["muted"] for e in events if e["type"] == "agent_muted"] == [True, False]
    brain.steps = []
    await voice.deliver(agent, None, None, voice.Timing(), "run the tests", 0.0)
    await agent.drain()
    assert "run the tests" in brain.messages[-1]
    assert [name for name in TOOLS if "mute" in name] == ["mute"]  # none unmutes


async def test_muting_the_mic_leaves_the_voice_speaking_and_uninterrupted():
    said, interruptible = [], []

    async def speak(text):
        said.append(text)
        speech.voice_started()
        speech.voice_stopped()

    speech = Speech(speak, speak)
    speech.interruptible = interruptible.append
    for muted in (True, False, True, False, True):  # as often as asked
        speech.mic(muted)
    assert interruptible == [False, True, False, True, False]
    began, epoch = time.monotonic(), speech.epoch
    assert speech.say("the build finished, say Jarvis unmute")
    speech.operator_started()  # someone talks near the muted mic
    assert speech.epoch == epoch
    await asyncio.sleep(0.05)
    assert said == ["the build finished, say Jarvis unmute"]
    assert speech.just_said("unmute", began + 0.01)
    assert not speech.just_said("unmute", began + 30)
    speech.close()


async def test_mute_and_unmute_work_again_and_again(tmp_path):
    _hub, _driver, agent, brain, _tab = await setup(tmp_path)
    agent.voice = FakeSpeech()
    for _ in range(4):
        for said, muted in (("Jarvis, mute yourself", True), ("Jarvis, unmute yourself", False)):
            await voice.deliver(agent, None, None, voice.Timing(), said, 0.0)
            await agent.drain()
            assert agent.muted is muted
    assert brain.messages == []


def tone(seconds):
    return (0.3 * np.sin(np.arange(int(seconds * 16000)) / 5)).astype(np.float32)


def judge(english, likeliest, asked):
    def judged(sound):
        asked.append(likeliest)
        return english, likeliest

    return judged


def test_only_speech_both_looks_take_for_another_language_is_left_out():
    asked = []
    other, yes = judge(0.01, "hi", asked), judge(0.9, "en", asked)
    assert language.other(tone(2), other, judge(0.01, "hi", asked)) == "hi"
    assert language.other(tone(2), None, other) == "hi"
    asked.clear()
    assert language.other(tone(2), yes, other) == "" and asked == ["en"]  # no second look
    assert language.other(tone(2), other, yes) == ""
    assert language.other(tone(2), None, judge(0.6, "hi", asked)) == ""  # not sure enough
    assert language.other(tone(2), None, judge(0.3, "en", asked)) == ""  # likeliest is English
    assert language.other(tone(2), None, judge(0.3, "ta", asked)) == "ta"
    asked.clear()
    assert language.other(tone(0.8), other, other) == "" and asked == []  # a short "stop"

    def broken(sound):
        raise RuntimeError("no model")

    assert language.other(tone(2), None, broken) == ""


async def test_the_agent_can_mute_for_other_words_but_only_when_the_operator_asks(tmp_path):
    _hub, _driver, agent, brain, _tab = await setup(tmp_path)
    agent.voice = spoken = FakeSpeech()
    with pytest.raises(HubError, match="only when the operator asks"):
        await agent.mute()
    brain.steps = [agent.mute]
    await agent.hear("could you be quiet for a bit")
    await agent.drain()
    assert agent.muted and spoken.deaf and [t for t, _ in spoken.lines] == ["Mic muted."]
    assert [line["who"] for line in agent.log] == ["operator", "status"]


async def test_each_message_says_whether_jarvis_is_muted_now(tmp_path):
    _hub, _driver, agent, brain, _tab = await setup(tmp_path)
    await agent.hear("hello")
    await agent.drain()
    assert "<voice>" not in brain.messages[-1]  # never muted: nothing to say
    brain.steps = [agent.mute]
    await agent.hear("be quiet for a bit")
    await agent.drain()
    await agent.set_muted(False)  # by the fixed rule or the button: no turn of the model
    await agent.hear("what is the latest download")
    await agent.drain()
    assert "<voice>Their mic is on" in brain.messages[-1]
    await agent.set_muted(True)
    await agent.hear("typed while muted")
    await agent.drain()
    assert "<voice>Their mic is muted" in brain.messages[-1]
