import pytest

from test_workspace import make
from voice_relay.workspace.board import Boards, slug
from voice_relay.workspace.hub import HubError


def element(uid, version=1, **fields):
    return {"id": uid, "type": "rectangle", "version": version, "versionNonce": 5} | fields


class Browser:
    """Applies each operation list by returning the given elements."""

    def __init__(self, boards):
        self.boards, self.events, self.answer = boards, [], {}

    async def __call__(self, event):
        self.events.append(event)
        if "request_id" in event:
            self.boards.result(event["request_id"], self.answer)


async def setup(tmp_path):
    hub, _ = make(tmp_path)
    boards = Boards(hub, tmp_path / "boards")
    browser = Browser(boards)
    await boards.ready(browser)
    return boards, browser


async def test_the_newer_version_of_each_element_wins(tmp_path):
    boards, browser = await setup(tmp_path)
    await boards.change("main", [element("a", 3, x=1), element("b", 1)], [], browser)
    await boards.change("main", [element("a", 2, x=9), element("b", 2, x=7)], [], browser)
    scene = boards.board("main").elements
    assert (scene["a"]["x"], scene["b"]["x"]) == (1, 7)


async def test_a_board_is_saved_and_read_again(tmp_path):
    boards, browser = await setup(tmp_path)
    await boards.change("main", [element("a")], [], browser)
    again = Boards(make(tmp_path)[0], tmp_path / "boards")
    assert list(again.board("main").elements) == ["a"] and "main" in again.names()


async def test_the_agent_changes_its_own_but_not_the_operators_drawings(tmp_path):
    boards, browser = await setup(tmp_path)
    await boards.change("main", [element("mine")], [], browser)
    browser.answer = {"elements": [element("agent-1")], "created": ["agent-1"]}
    assert await boards.edit([{"op": "add"}], by_operator=False) == ["agent-1"]
    boards.check([{"op": "delete", "id": "agent-1"}], by_operator=False)
    for operation, by_operator in (
        ({"op": "delete", "id": "mine"}, False),
        ({"op": "delete", "id": "mine", "operator_asked": True}, False),
        ({"op": "update", "id": "mine"}, True),
    ):
        with pytest.raises(HubError, match="operator drew"):
            boards.check([operation], by_operator=by_operator)
    boards.check([{"op": "delete", "id": "mine", "operator_asked": True}], by_operator=True)


async def test_the_description_names_the_selection_and_the_operators_changes(tmp_path):
    boards, browser = await setup(tmp_path)
    label = element("t", containerId="box", text="Scraper", type="text")
    await boards.change("main", [element("box"), label], ["box"], browser)
    first = boards.board("main").describe(boards.selected)
    assert 'box rectangle "Scraper"' in first and "SELECTED" in first and "by operator" in first
    assert "since your last look: nothing" in boards.board("main").describe([])
    await boards.change("main", [element("box", 2, isDeleted=True)], [], browser)
    assert "Deleted: box" in boards.board("main").describe([])


async def test_an_edit_goes_to_one_browser_and_its_result_to_the_others(tmp_path):
    boards, first = await setup(tmp_path)
    second = Browser(boards)
    await boards.ready(second)
    second.answer = {"elements": [element("agent-1")]}
    await boards.edit([{"op": "add"}], by_operator=True)
    assert [e["type"] for e in first.events[1:]] == ["canvas_elements"]
    assert [e["type"] for e in second.events[1:]] == ["canvas_op"]


async def test_a_refusal_of_the_canvas_reaches_the_agent(tmp_path):
    boards, browser = await setup(tmp_path)
    browser.answer = {"error": "bad mermaid"}
    with pytest.raises(HubError, match="bad mermaid"):
        await boards.edit([{"op": "mermaid", "source": "x"}], by_operator=True)


def test_a_board_name_cannot_leave_the_boards_folder():
    assert slug("../../.ssh/Keys!") == "ssh-keys" and slug("///") == "main"
