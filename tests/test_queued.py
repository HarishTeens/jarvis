import pytest
from claude_agent_sdk import UserMessage
from claude_agent_sdk.types import ToolResultBlock

from jarvis.workspace import driver as drivers
from jarvis.workspace.hub import HubError
from test_workspace import finish, make


async def working(tmp_path):
    """A session at work on its first message, and a second one sent meanwhile."""
    hub, driver = make(tmp_path)
    events = []

    async def listen(event):
        events.append(event)

    hub.listen(listen)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "run the tests")
    await hub.send(tab.id, "and the linter")
    connection = driver.connections[0]
    return hub, tab, connection, events


def deliveries(events):
    return [(e["message_id"], e["delivery"]) for e in events if e["type"] == "delivery"]


async def test_only_a_message_sent_during_a_turn_is_queued(tmp_path):
    _hub, tab, connection, _events = await working(tmp_path)
    assert [m.get("delivery") for m in tab.messages] == [None, "queued"]
    assert connection.ids == [m["id"] for m in tab.messages]


async def test_a_picked_up_message_moves_to_where_claude_read_it(tmp_path):
    _hub, tab, connection, events = await working(tmp_path)
    first, second = connection.ids
    reply = {"type": "assistant", "id": "a1", "blocks": [{"type": "text", "text": "running"}]}
    await connection.on_event(reply)
    await connection.on_event({"type": "picked_up", "id": first})  # never was queued
    await connection.on_event({"type": "picked_up", "id": "of a tool result"})
    assert deliveries(events) == [] and [m["id"] for m in tab.messages] == [first, second, "a1"]
    await connection.on_event({"type": "picked_up", "id": second})
    await connection.on_event({"type": "picked_up", "id": second})
    assert deliveries(events) == [(second, "read")]
    assert [m["id"] for m in tab.messages] == [first, "a1", second]
    assert tab.messages[-1]["delivery"] == "read"


async def test_send_now_stops_the_turn_only_for_a_message_that_still_waits(tmp_path):
    hub, tab, connection, _events = await working(tmp_path)
    first, second = connection.ids
    await hub.send_now(tab.id, first)
    await hub.send_now(tab.id, "no such message")
    assert connection.interrupts == 0
    await hub.send_now(tab.id, second)
    assert connection.interrupts == 1
    # what follows is not told that the operator stopped the work, as after Stop
    assert not tab.interrupted
    await connection.on_event({"type": "turn_start"})
    await connection.on_event({"type": "picked_up", "id": second})
    await hub.send_now(tab.id, second)
    assert connection.interrupts == 1


async def test_a_queued_message_waits_past_the_end_of_a_turn(tmp_path):
    _hub, tab, connection, events = await working(tmp_path)
    await finish(connection)
    assert tab.messages[-1]["delivery"] == "queued" and deliveries(events) == []


async def test_a_session_that_ends_says_what_it_never_read(tmp_path):
    _hub, tab, connection, events = await working(tmp_path)
    await connection.on_event({"type": "closed", "error": "gone"})
    assert deliveries(events) == [(connection.ids[1], "dropped")]
    assert tab.messages[-1]["delivery"] == "dropped"


def test_the_echo_of_a_message_is_its_pick_up():
    assert drivers.events(UserMessage(content="hi", uuid="u1")) == [
        {"type": "picked_up", "id": "u1"}
    ]
    assert drivers.events(UserMessage(content="hi")) == []
    assert (
        drivers.events(UserMessage(content="of a subagent", uuid="u", parent_tool_use_id="t")) == []
    )
    result = UserMessage(content=[ToolResultBlock(tool_use_id="t1", content="ok")])
    assert [e["type"] for e in drivers.events(result)] == ["tool_result"]


async def test_a_queued_message_can_be_discarded(tmp_path):
    hub, tab, connection, events = await working(tmp_path)
    first, second = connection.ids
    await hub.discard(tab.id, first)  # read already: nothing to take back
    await hub.discard(tab.id, "")
    assert connection.cancelled == []
    await hub.discard(tab.id, second)
    assert connection.cancelled == [second] and [m["id"] for m in tab.messages] == [first]
    assert events[-1] == {"type": "discarded", "id": tab.id, "message_id": second}


async def test_a_message_claude_has_taken_stays(tmp_path):
    hub, tab, connection, _events = await working(tmp_path)
    second = connection.ids[1]
    connection.can_cancel = False
    with pytest.raises(HubError, match="Too late"):
        await hub.discard(tab.id, second)
    assert tab.messages[-1]["delivery"] == "queued"

    async def read_meanwhile(message_id):
        await connection.on_event({"type": "picked_up", "id": message_id})
        return True

    connection.cancel = read_meanwhile
    with pytest.raises(HubError, match="Too late"):
        await hub.discard(tab.id, second)
    assert [m["id"] for m in tab.messages][-1] == second
