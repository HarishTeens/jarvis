import json

import pytest

from jarvis.workspace.hub import HubError
from test_orchestrator import setup


async def tools(tmp_path):
    _hub, _driver, agent, _brain, tab = await setup(tmp_path)
    agent.scratch._path = None
    named = {name: handler for name, _, _, handler in agent.worker_tools(tab.id)}
    return agent, tab, named


async def test_a_session_gets_the_tools_to_rename_itself_and_make_artifacts(tmp_path):
    agent, tab, named = await tools(tmp_path)
    assert set(named) == {
        "rename_this_session",
        "create_artifact",
        "update_artifact",
        "list_artifacts",
    }
    assert agent.hub.worker_tools == agent.worker_tools
    assert (
        await named["rename_this_session"]({"title": "  A new  name "})
        == 'Renamed to "A new name".'
    )
    assert tab.title == "A new name"
    with pytest.raises(HubError, match="1 to"):
        await named["rename_this_session"]({"title": ""})


async def test_artifacts_are_made_changed_and_listed_by_the_session_that_made_them(tmp_path):
    agent, _tab, named = await tools(tmp_path)
    made = await named["create_artifact"](
        {"title": "Plan", "kind": "html", "content": "<h1>1</h1>"}
    )
    assert made.startswith("Created artifact s1")
    assert agent.log[-1]["text"].endswith("new artifact “Plan”.")
    assert (
        await named["update_artifact"]({"artifact_id": "s1", "content": "<h1>2</h1>"})
        == "Updated artifact s1."
    )
    item = agent.scratch.items[-1]
    assert [v["content"] for v in item["versions"]] == ["<h1>1</h1>", "<h1>2</h1>"]
    assert item["versions"][-1]["title"] == "Plan"  # an empty title keeps the name
    assert json.loads(await named["list_artifacts"]({})) == [
        {"id": "s1", "title": "Plan", "kind": "html"}
    ]
    # nothing moves on screen for it
    assert agent.scratch.owned("another session") == []


async def test_a_session_cannot_touch_what_another_made_and_bad_input_is_said(tmp_path):
    agent, _tab, named = await tools(tmp_path)
    await agent.scratch.show("markdown", "# mine", title="Operator's", owner="")
    with pytest.raises(HubError, match="made no artifact 's1'"):
        await named["update_artifact"]({"artifact_id": "s1", "content": "overwritten"})
    for bad, why in (
        ({"title": "x", "kind": "script", "content": "a"}, "kind"),
        ({"title": "x", "kind": "html", "content": "  "}, "content"),
        ({"title": "x", "kind": "html", "content": "a" * 100_001}, "at most"),
    ):
        with pytest.raises(HubError, match=why):
            await named["create_artifact"](bad)
    assert agent.scratch.items[0]["versions"][-1]["content"] == "# mine"
