import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from jarvis.workspace import app, history
from jarvis.workspace.hub import AFTER_STOP, Hub, HubError
from jarvis.workspace.orchestrator import Orchestrator


class FakeConnection:
    def __init__(self, on_event, ask):
        self.on_event, self.ask = on_event, ask
        self.sent, self.closed = [], False
        self.model_changes = []
        self.ids, self.interrupts = [], 0
        self.backgrounded, self.can_background = [], True
        self.cancelled, self.can_cancel = [], True

    async def set_model(self, model):
        self.model_changes.append(model)

    async def cancel(self, message_id):
        self.cancelled.append(message_id)
        return self.can_cancel

    async def background(self, tool_id):
        self.backgrounded.append(tool_id)
        return self.can_background

    async def send(self, text, message_id, images=()):
        self.sent.append(text)
        self.images = list(images)
        self.ids.append(message_id)

    async def interrupt(self):
        self.interrupts += 1
        await self.on_event({"type": "turn_end", "interrupted": True, "error": ""})

    async def close(self):
        self.closed = True


class FakeDriver:
    def __init__(self):
        self.opened, self.connections, self.running = [], [], set()

    async def open(self, opening, on_event, ask):
        self.opened.append(opening)
        self.connections.append(FakeConnection(on_event, ask))
        return self.connections[-1]

    async def elsewhere(self):
        return self.running

    async def models(self):
        def model(value, name, resolved, auto=True):
            keys = ("value", "displayName", "resolvedModel", "supportsAutoMode")
            return dict(zip(keys, (value, name, resolved, auto), strict=True))

        return [
            model("opus", "Opus 5.5", "claude-opus-5-5"),
            model("sonnet", "Sonnet 5.5", "claude-sonnet-5-5"),
            model("claude-haiku-4-5", "Haiku 4.5", "claude-haiku-4-5", None),
        ]


def make(tmp_path, **kwargs):
    driver = FakeDriver()
    kwargs.setdefault("trusted", lambda folder: True)
    return Hub(driver, own=tmp_path / "own.json", **kwargs), driver


async def finish(connection):
    await connection.on_event({"type": "turn_end", "interrupted": False, "error": ""})


async def test_new_session_starts_on_the_first_send(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    assert driver.opened == []
    await hub.send(tab.id, "run the tests")
    assert driver.opened[0].resume is None and driver.opened[0].session_id == tab.id
    assert driver.connections[0].sent == ["run the tests"]
    assert tab.state() == "working" and tab.id in hub.own()


async def test_untrusted_folder_is_refused(tmp_path):
    hub, driver = make(tmp_path, trusted=lambda folder: False)
    with pytest.raises(HubError, match="does not trust"):
        await hub.new(str(tmp_path))
    assert driver.opened == []


async def test_session_running_elsewhere_is_not_resumed(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    tab.fresh = False
    driver.running = {tab.id}
    with pytest.raises(HubError, match="another process"):
        await hub.send(tab.id, "hello")
    assert tab.readonly and driver.opened == [] and tab.messages == []


async def test_fork_copies_under_a_new_id(tmp_path):
    hub, driver = make(tmp_path)
    source = await hub.new(str(tmp_path))
    copy = await hub.fork(source.id)
    opening = driver.opened[0]
    assert (
        opening.fork and opening.resume == source.id and opening.session_id == copy.id != source.id
    )


async def test_message_after_a_stop_says_to_check_the_state(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "migrate")
    await hub.interrupt(tab.id)
    await hub.send(tab.id, "try again")
    await finish(driver.connections[0])
    await hub.send(tab.id, "thanks")
    assert driver.connections[0].sent[1:] == [AFTER_STOP + "try again", "thanks"]
    assert tab.messages[1]["blocks"][0]["text"] == AFTER_STOP + "try again"  # shown as sent


async def test_approval_waits_for_a_click(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "push")
    asked = asyncio.create_task(driver.connections[0].ask("Bash", {"command": "git push"}))
    await asyncio.sleep(0)
    assert tab.state() == "needs_you" and not asked.done()
    await hub.decide(tab.id, next(iter(tab.asks)), allow=True)
    assert (await asked)["allow"] is True


async def test_question_answers_go_back_with_the_input(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "ask me")
    data = {"questions": [{"question": "Tea?"}]}
    asked = asyncio.create_task(driver.connections[0].ask("AskUserQuestion", data))
    await asyncio.sleep(0)
    await hub.decide(tab.id, next(iter(tab.asks)), allow=True, answers={"Tea?": "Yes"})
    assert (await asked)["input"] == data | {"answers": {"Tea?": "Yes"}}


async def test_stop_refuses_what_waits(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "push")
    asked = asyncio.create_task(driver.connections[0].ask("Bash", {}))
    await asyncio.sleep(0)
    await hub.stop_all()
    assert (await asked)["allow"] is False and tab.state() == "idle"


async def test_worker_limit_closes_the_oldest_idle_one(tmp_path):
    hub, driver = make(tmp_path, max_workers=2)
    tabs = [await hub.new(str(tmp_path)) for _ in range(3)]
    await hub.send(tabs[0].id, "a")
    await finish(driver.connections[0])
    await hub.send(tabs[1].id, "b")
    await hub.send(tabs[2].id, "c")
    assert driver.connections[0].closed and tabs[0].connection is None
    fourth = await hub.new(str(tmp_path))
    with pytest.raises(HubError, match="busy"):
        await hub.send(fourth.id, "d")


async def test_failed_send_leaves_the_tab_usable(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "a")
    await finish(driver.connections[0])

    async def broken(text):
        raise OSError("pipe closed")

    driver.connections[0].send = broken
    with pytest.raises(HubError, match="Not sent"):
        await hub.send(tab.id, "b")
    assert tab.state() == "idle" and len(tab.messages) == 1


def test_activity_counts_messages_in_the_range(tmp_path):
    path = tmp_path / "s.jsonl"
    rows = [
        {"type": "user", "timestamp": "2026-11-28T10:00:00Z", "entrypoint": "cli"},
        {"type": "user", "timestamp": "2026-11-28T11:00:00Z", "isMeta": True},
        {"type": "mode", "timestamp": "2026-11-28T12:00:00Z"},
        {"type": "assistant", "timestamp": "2026-11-29T10:00:00Z"},
    ]
    path.write_text("not json\n" + "\n".join(map(json.dumps, rows)))
    since = history.seconds("2026-11-28T00:00:00Z")
    count, last, entrypoint = history.activity(path, since, since + 86400)
    assert (count, last, entrypoint) == (1, since + 36000, "cli")
    assert history.activity(tmp_path / "missing.jsonl", 0, 1) == (0, 0.0, None)


def test_glance_reads_the_entrypoint_and_the_last_message(tmp_path):
    path = tmp_path / "s.jsonl"
    rows = [
        {"type": "user", "timestamp": "2026-11-01T10:00:00Z", "entrypoint": "cli"},
        {"type": "assistant", "timestamp": "2026-11-02T10:00:00Z", "text": "x" * 300_000},
        {"type": "user", "timestamp": "2026-11-03T10:00:00Z"},
        {"type": "mode", "timestamp": "2026-11-09T10:00:00Z"},
    ]
    path.write_text("\n".join(map(json.dumps, rows)))
    assert history.glance(path) == ("cli", history.seconds("2026-11-03T10:00:00Z"))
    assert history.glance(tmp_path / "missing.jsonl") == (None, None)


def test_tool_results_attach_to_their_call():
    call = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}
    result = {"type": "tool_result", "tool_use_id": "t1", "content": "ok"}
    got = history.conversation([("a", "assistant", [call], 1.0), ("b", "user", [result], 2.0)])
    assert len(got) == 1 and got[0]["blocks"][0]["result"] == "ok"


def test_socket_needs_the_token_and_a_local_origin(tmp_path):
    hub, _ = make(tmp_path)
    server = app.create(hub, Orchestrator(hub, None), token="secret", port=7861)
    client = TestClient(server, base_url="http://127.0.0.1:7861")
    local = {"host": "127.0.0.1:7861"}
    with client.websocket_connect("/ws", headers=local) as socket:
        socket.send_json({"token": "wrong"})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    foreign = local | {"origin": "http://evil.test"}
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws", headers=foreign) as s:
        s.receive_json()
    with client.websocket_connect("/ws", headers=local) as socket:
        socket.send_json({"token": "secret"})
        assert socket.receive_json()["tabs"] == []
        assert socket.receive_json() == {"type": "screen_wanted"}
        socket.send_json({"type": "new", "folder": str(tmp_path)})
        assert socket.receive_json()["type"] == "tab"
        assert socket.receive_json()["type"] == "focus"
