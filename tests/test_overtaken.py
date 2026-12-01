import asyncio

from jarvis.workspace.speech import Speech
from test_orchestrator import FakeSpeech, finish_with, setup


async def two_lines(agent, brain, first_turn, second_turn, second="and don't push"):
    """The operator sends a second message while the turn for the first still thinks."""
    thinking, more_said = asyncio.Event(), asyncio.Event()
    results = []

    async def slow():
        thinking.set()
        await more_said.wait()
        results.append(await first_turn())

    async def next_():
        results.append(await second_turn())

    brain.steps = [slow, next_]
    await agent.hear("run the tests in the scraper")
    await thinking.wait()
    await agent.hear(second)
    more_said.set()
    await agent.drain()
    return results


async def test_the_reply_to_an_older_message_is_not_said(tmp_path):
    _hub, _driver, agent, brain, tab = await setup(tmp_path)
    agent.voice = FakeSpeech()
    results = await two_lines(
        agent,
        brain,
        lambda: agent.say("Old answer.", tab.id),
        lambda: agent.say("New answer."),
    )
    assert "Not said" in results[0] and results[1] == "Said."
    assert [text for text, _ in agent.voice.lines] == ["New answer."]
    assert [x["text"] for x in agent.log if x["who"] == "agent"] == ["New answer."]
    assert agent.voice.taken == 2  # the voice is told of each message
    assert "heard no answer" in brain.messages[1] and "u1" in brain.messages[1]
    assert "heard no answer" not in brain.messages[0]


async def test_a_plain_text_reply_to_an_older_message_is_not_said(tmp_path):
    _hub, _driver, agent, brain, _tab = await setup(tmp_path)
    agent.voice = FakeSpeech()
    brain.final = "Old plain answer."

    async def nothing():
        brain.final = ""
        return await agent.say("New.")

    async def quiet():
        return "x"

    await two_lines(agent, brain, quiet, nothing)
    assert [text for text, _ in agent.voice.lines] == ["New."]


async def test_half_a_request_is_not_sent_and_the_whole_one_is(tmp_path):
    _hub, driver, agent, brain, tab = await setup(tmp_path)

    async def first():
        try:
            return await agent.send(tab.id, ["u1"], "Run the tests.")
        except Exception as error:
            return str(error)

    results = await two_lines(
        agent,
        brain,
        first,
        lambda: agent.send(tab.id, ["u1", "u2"], "Run the tests. Do not push."),
    )
    assert "Not sent" in results[0] and results[1].startswith("Sent")
    assert len(driver.connections[0].sent) == 1
    assert driver.connections[0].sent[0].startswith("Run the tests. Do not push.")


async def test_nothing_is_closed_or_deleted_by_an_overtaken_turn_but_stop_still_works(tmp_path):
    hub, _driver, agent, brain, tab = await setup(tmp_path)
    await hub.send(tab.id, "work")

    async def first():
        refused = []
        for act in (lambda: agent.close_tab(tab.id), lambda: agent.delete_session(tab.id)):
            try:
                await act()
            except Exception as error:
                refused.append(str(error))
        stopped = await agent.interrupt(tab.id)  # a stop never waits
        return refused, stopped

    async def second():
        return "x"

    results = await two_lines(agent, brain, first, second, "wait")
    refused, stopped = results[0]
    assert len(refused) == 2 and "Not closed" in refused[0] and "Not deleted" in refused[1]
    assert stopped.startswith("Stopped") and tab.id in hub.tabs


async def test_news_overtaken_by_a_message_stays_on_screen_and_is_not_spoken(tmp_path):
    hub, driver, agent, brain, tab = await setup(tmp_path)
    agent.voice = FakeSpeech()
    await agent.hear("hello")
    await agent.drain()
    await hub.send(tab.id, "work")
    thinking, more = asyncio.Event(), asyncio.Event()

    async def report():
        thinking.set()
        await more.wait()
        await agent.say("Tests failed.", tab.id)

    brain.steps = [report]
    await finish_with(driver, "2 tests fail.")
    await thinking.wait()
    await agent.hear("what time is it")
    more.set()
    await agent.drain()
    assert agent.voice.lines == [] and "Tests failed." in [x["text"] for x in agent.log]
    assert "heard no answer" not in brain.messages[-1]  # it was no answer to them


async def test_a_new_message_stops_what_plays():
    done = []

    async def speak(text):
        done.append(("say", text))

    async def focus(tab):
        pass

    speech = Speech(speak, focus)

    async def cut():
        done.append(("cut", ""))

    speech.cut = cut
    epoch = speech.epoch
    await speech.took_message()  # nothing plays: nothing to cut
    assert done == []
    speech.say("first line")
    speech.say("second line")
    for _ in range(5):
        await asyncio.sleep(0)
    speech.voice_started()
    await speech.took_message()
    for _ in range(5):
        await asyncio.sleep(0)
    assert done == [("say", "first line"), ("cut", "")]
    assert not speech.say("late line of the old turn", epoch=epoch)
    speech.close()
