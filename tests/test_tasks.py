from claude_agent_sdk import SystemMessage

from jarvis.workspace import driver as drivers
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
