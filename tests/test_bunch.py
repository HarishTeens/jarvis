import pytest

from jarvis.workspace import bunch
from jarvis.workspace.hub import HubError
from test_orchestrator import setup
from test_overtaken import FakeSpeech


def test_the_phrases():
    for text in ("Jarvis, I have a bunch of things.", "Hey Jervis, bunch of things mode"):
        assert bunch.starts(text), text
    for text in ("a bunch of things", "Jarvis, a bunch of things are broken in the scraper"):
        assert not bunch.starts(text), text
    assert bunch.ends("That's all.") == "" and bunch.ends("Okay, I\u2019m done") == ""
    assert bunch.ends("Jarvis, that's it.") == "" and bunch.ends("go ahead Jarvis") == ""
    assert bunch.ends("and run the tests, Jarvis go ahead") == "and run the tests"
    for text in ("that's it", "go ahead and push", "tell them that's all we have", "done"):
        assert bunch.ends(text) is None, text
    assert bunch.cancels("Jarvis, scrap that") and not bunch.cancels("never mind")


async def test_nothing_is_answered_or_done_until_that_is_all(tmp_path):
    _hub, driver, agent, brain, tab = await setup(tmp_path)
    agent.voice = spoken = FakeSpeech()
    await agent.hear("Jarvis, I have a bunch of things")
    things = [f"thing number {n}" for n in range(1, 10)]
    for each in things:
        await agent.hear(each)
    agent._events.append("a session finished")
    agent._wake()
    await agent.drain()
    assert brain.messages == [] and agent.bunch == 9
    assert [t for t, _ in spoken.lines] == ["Go ahead, I'm collecting."]

    async def send_the_first():
        await agent.send(tab.id, ["u1", "u10"], "Thing number one and the tenth.")

    brain.steps = [send_the_first]
    await agent.hear("and a tenth, Jarvis that's all")
    await agent.drain()
    message = brain.messages[0]
    assert "as a bunch of things" in message and "a session finished" not in message
    assert all(each in message for each in [*things, "and a tenth"])
    assert ">and a tenth</operator>" in message  # without the words that ended it
    assert brain.refused == [] and driver.connections[0].sent  # the oldest can still be sent
    assert "a session finished" in brain.messages[1]  # the news, after
    assert agent.bunch is None
    await agent.hear("and now?")
    await agent.drain()
    assert "bunch of things" not in brain.messages[-1]


async def test_a_bunch_can_be_dropped(tmp_path):
    _hub, _driver, agent, brain, _tab = await setup(tmp_path)
    await agent.start_bunch()
    await agent.hear("delete everything")
    await agent.hear("Jarvis, scrap that")
    await agent.drain()
    assert brain.messages == [] and agent.bunch is None
    await agent.hear("hello")
    await agent.drain()
    assert "delete everything" not in brain.messages[0]
    await agent.start_bunch()
    await agent.finish_bunch()
    assert agent.log[-1]["text"] == "Nothing held." and len(brain.messages) == 1


async def test_the_agent_can_start_it_and_keeps_what_began_it(tmp_path):
    _hub, _driver, agent, brain, _tab = await setup(tmp_path)
    with pytest.raises(HubError, match="only when the operator asks"):
        await agent.collect()
    brain.steps = [agent.collect]
    await agent.hear("hear me out first, one, rename the tab")
    await agent.drain()
    assert len(brain.messages) == 1 and agent.bunch == 1
    await agent.hear("two, run the tests")
    await agent.hear("that's all")
    await agent.drain()
    assert "rename the tab" in brain.messages[1] and "run the tests" in brain.messages[1]
