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
    # both got the scene and the library as they opened
    assert [e["type"] for e in first.events[2:]] == ["canvas_elements"]
    assert [e["type"] for e in second.events[2:]] == ["canvas_op"]


async def test_a_refusal_of_the_canvas_reaches_the_agent(tmp_path):
    boards, browser = await setup(tmp_path)
    browser.answer = {"error": "bad mermaid"}
    with pytest.raises(HubError, match="bad mermaid"):
        await boards.edit([{"op": "mermaid", "source": "x"}], by_operator=True)


def test_a_board_name_cannot_leave_the_boards_folder():
    assert slug("../../.ssh/Keys!") == "ssh-keys" and slug("///") == "main"


def icon(uid, *types, name=""):
    elements = [{"id": f"{uid}-{n}", "type": t, "groupIds": ["g"]} for n, t in enumerate(types)]
    return {"id": uid, "name": name, "status": "unpublished", "elements": elements}


def test_the_library_is_kept_and_the_version_before_it(tmp_path):
    boards = Boards(None, tmp_path)
    boards.keep_library([icon("a", "ellipse"), {"id": "empty", "elements": []}, "junk"])
    boards.keep_library([icon("a", "ellipse"), icon("b", "line")])
    assert [i["id"] for i in Boards(None, tmp_path).library()] == ["a", "b"]
    assert "library" not in boards.names()  # it is not a board
    assert '"b"' not in (tmp_path / "library.bak").read_text(encoding="utf-8")


def test_only_the_server_says_what_an_icon_is_made_of(tmp_path):
    boards = Boards(None, tmp_path)
    boards.keep_library([icon("cylinder", "ellipse", "line"), icon("photo", "image")])
    asked = {"op": "library", "item": "cylinder", "elements": [{"id": "forged"}]}
    boards.check([asked], by_operator=False)
    assert [e["id"] for e in boards._filled(asked)["elements"]] == ["cylinder-0", "cylinder-1"]
    for wrong in (
        {"op": "library"},
        {"op": "library", "item": "none"},
        {"op": "library", "item": "photo"},
        {"op": "library", "item": "cylinder", "copy_of": "x"},
    ):
        with pytest.raises(HubError):
            boards.check([wrong], by_operator=True)


def test_replacing_or_moving_the_operators_drawing_needs_their_request(tmp_path):
    boards = Boards(None, tmp_path)
    boards.keep_library([icon("cylinder", "ellipse")])
    board = boards.board(boards.current)
    board.merge([{"id": "mine", "type": "rectangle", "groupIds": ["g1"]}], by_agent=True)
    board.merge([{"id": "theirs", "type": "line", "groupIds": ["g1"]}], by_agent=False)
    # a group move would take the operator's part along
    for change in (
        {"op": "update", "id": "mine", "x": 1},
        {"op": "replace", "id": "theirs", "item": "cylinder"},
    ):
        with pytest.raises(HubError, match="operator drew"):
            boards.check([change], by_operator=True)
        with pytest.raises(HubError, match="operator drew"):
            boards.check([change | {"operator_asked": True}], by_operator=False)
        boards.check([change | {"operator_asked": True}], by_operator=True)
    copy = {"op": "library", "copy_of": "mine"}
    assert {e["id"] for e in boards._filled(copy)["elements"]} == {"mine", "theirs"}


async def test_an_edit_the_page_passes_over_is_never_reported_as_done(tmp_path):
    boards, browser = await setup(tmp_path)
    boards.board("main").merge([element("db")], by_agent=True)
    boards.keep_library([icon("cylinder", "ellipse")])
    replace = {"op": "replace", "id": "db", "item": "cylinder"}
    browser.answer = {"elements": []}  # as an old page answers an operation it does not know
    for operation in (replace, {"op": "delete", "id": "db"}, {"op": "update", "id": "db"}):
        with pytest.raises(HubError, match="did not change"):
            await boards.edit([operation], by_operator=True)
    # half done is not done: the box went but no cylinder came
    browser.answer = {"elements": [element("db", 2, isDeleted=True)]}
    with pytest.raises(HubError, match="did not change"):
        await boards.edit([replace], by_operator=True)

    boards.board("main").merge([element("db", 3)], by_agent=True)
    browser.answer = {"elements": [element("db", 4, isDeleted=True), element("new")]}
    await boards.edit([replace], by_operator=True)
