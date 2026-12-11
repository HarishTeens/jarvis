import pytest
from claude_agent_sdk import SystemMessage

from jarvis.workspace import driver as drivers
from jarvis.workspace.hub import HubError
from jarvis.workspace.orchestrator import Orchestrator
from test_workspace import make


def listed(*ids):
    each = [{"id": i, "type": "local_bash", "description": f"about {i}"} for i in ids]
    return {"type": "tasks", "tasks": each}


def tool(name, tool_id, command):
    block = {"type": "tool", "id": tool_id, "name": name, "input": {"command": command}}
    return {"type": "assistant", "id": f"m-{tool_id}", "blocks": [block]}


async def started(tmp_path):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "watch the build")
    return hub, driver, tab, driver.connections[0]


def test_claude_code_says_what_runs_in_the_background():
    def system(subtype, **data):
        return drivers.events(SystemMessage(subtype=subtype, data=data))

    task = {"task_id": "b1", "task_type": "local_bash", "description": "Nap"}
    assert system("background_tasks_changed", tasks=[task, "junk", {}]) == [
        {"type": "tasks", "tasks": [{"id": "b1", "type": "local_bash", "description": "Nap"}]}
    ]
    assert system("background_tasks_changed", tasks=[]) == [{"type": "tasks", "tasks": []}]
    assert system("task_started", task_id="b1", tool_use_id="t1") == [
        {"type": "task_started", "id": "b1", "tool_id": "t1"}
    ]
    assert system("task_notification", task_id="b1") == []


async def test_a_tab_lists_its_shells_and_monitors_until_they_end(tmp_path):
    _hub, _driver, tab, connection = await started(tmp_path)
    await connection.on_event(tool("Bash", "t1", "npm run dev"))
    await connection.on_event(tool("Monitor", "t2", "tail -f build.log"))
    await connection.on_event(listed("b1"))
    await connection.on_event({"type": "task_started", "id": "b1", "tool_id": "t1"})
    first_seen = tab.tasks[0]["since"]
    await connection.on_event(listed("b1", "b2"))
    await connection.on_event({"type": "task_started", "id": "b2", "tool_id": "t2"})
    shown = [(t["kind"], t["description"], t["command"]) for t in tab.summary()["tasks"]]
    assert shown == [
        ("shell", "about b1", "npm run dev"),
        ("monitor", "about b2", "tail -f build.log"),
    ]
    assert tab.tasks[0]["since"] == first_seen
    await connection.on_event(listed("b2"))
    assert [t["id"] for t in tab.tasks] == ["b2"] and tab.tasks[0]["kind"] == "monitor"
    await connection.on_event({"type": "closed", "error": ""})
    assert tab.tasks == []


async def test_a_worker_with_a_background_task_is_not_closed_to_make_room(tmp_path):
    hub, driver, tab, connection = await started(tmp_path)
    hub._max = 2
    await connection.on_event(listed("b1"))
    await connection.on_event({"type": "turn_end", "interrupted": False, "error": ""})
    for _ in range(2):
        other = await hub.new(str(tmp_path))
        await hub.send(other.id, "hello")
        await driver.connections[-1].on_event(
            {"type": "turn_end", "interrupted": False, "error": ""}
        )
    assert not connection.closed and tab.tasks
    assert driver.connections[1].closed


async def test_closing_by_voice_asks_first_when_something_runs(tmp_path):
    hub, _driver, tab, connection = await started(tmp_path)
    await connection.on_event({"type": "turn_end", "interrupted": False, "error": ""})
    await connection.on_event(listed("b1"))
    agent = Orchestrator(hub, None)
    agent._by_operator, agent._turn = True, 1
    answer = await agent.close_tab(tab.id)
    assert "Not closed yet" in answer and "in the background" in answer
    assert tab.id in hub.tabs
    agent._turn = 2
    assert "stopped" in await agent.close_tab(tab.id)
    assert tab.id not in hub.tabs and connection.closed


async def test_a_running_command_can_be_moved_to_the_background(tmp_path):
    hub, _driver, tab, connection = await started(tmp_path)
    await hub.background(tab.id, "t1")  # nothing runs yet
    for tool_id in ("t1", "t2"):
        event = {"type": "task_started", "id": f"task-{tool_id}", "tool_id": tool_id}
        await connection.on_event(event | {"foreground": True})
    assert tab.summary()["foreground"] == ["t1", "t2"] and connection.backgrounded == []
    await hub.background(tab.id, "t1")
    assert connection.backgrounded == ["t1"] and tab.foreground == ["t2"]
    await hub.background(tab.id, "t1")  # it is there already
    connection.can_background = False
    with pytest.raises(HubError, match="could not"):
        await hub.background(tab.id)
    assert connection.backgrounded == ["t1", ""] and tab.foreground == ["t2"]
    await connection.on_event({"type": "tool_result", "id": "t2", "text": "done", "error": False})
    assert tab.foreground == []
    await connection.on_event(
        {"type": "task_started", "id": "x", "tool_id": "t3", "foreground": True}
    )
    await connection.on_event({"type": "turn_end", "interrupted": True, "error": ""})
    assert tab.foreground == []


async def test_the_request_claude_code_gets():
    sent = []

    class Query:
        async def _send_control_request(self, request):
            sent.append(request)
            return {"backgrounded": len(sent) < 2}

    connection = drivers.SdkConnection.__new__(drivers.SdkConnection)
    connection._client = type("Client", (), {"_query": Query()})()
    assert await connection.background("toolu_1") is True
    assert await connection.background("") is False
    assert sent == [
        {"subtype": "background_tasks", "tool_use_id": "toolu_1"},
        {"subtype": "background_tasks"},
    ]
    started = SystemMessage(
        subtype="task_started",
        data={"task_id": "b", "tool_use_id": "t", "is_backgrounded": False},
    )
    assert drivers.events(started)[0]["foreground"] is True


async def test_a_folder_listed_as_not_trusted_is_said_once(tmp_path):
    said = []
    hub, _driver = make(tmp_path, declined=lambda folder: True)

    async def listen(event):
        said.append(event)

    hub.listen(listen)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, "first")
    await hub.send(tab.id, "second")
    warnings = [e["text"] for e in said if e["type"] == "error"]
    assert len(warnings) == 1 and "not trusted" in warnings[0] and str(tmp_path) in warnings[0]


def test_only_a_folder_that_says_so_itself_is_declined(tmp_path, monkeypatch):
    import json

    from jarvis import terminal

    folder, parent = tmp_path / "a" / "b", tmp_path / "a"
    folder.mkdir(parents=True)
    (tmp_path / ".claude.json").write_text(
        json.dumps(
            {
                "projects": {
                    str(parent.resolve()): {"hasTrustDialogAccepted": True},
                    str(folder.resolve()): {"hasTrustDialogAccepted": False},
                }
            }
        )
    )
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert terminal.trusted(folder) and terminal.declined(folder)  # the app opens it anyway
    assert not terminal.declined(parent) and not terminal.declined(tmp_path / "other")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "none"))
    assert not terminal.declined(folder)
