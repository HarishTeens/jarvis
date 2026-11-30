import json

from jarvis.workspace import history
from test_workspace import make


def saved_sessions(monkeypatch, sessions):
    """The transcripts there are: id to (folder, title)."""
    monkeypatch.setattr(history, "folder", lambda sid: sessions.get(sid, ("", ""))[0])
    monkeypatch.setattr(history, "title", lambda sid: sessions.get(sid, ("", ""))[1])
    said = [{"id": "m1", "role": "user", "blocks": [{"type": "text", "text": "hi"}], "at": 1}]
    monkeypatch.setattr(history, "messages", lambda sid: said if sid in sessions else [])
    monkeypatch.setattr(history, "rename", lambda sid, title: None)
    monkeypatch.setattr(history, "keep_title", lambda sid: None)


def run(tmp_path):
    return make(tmp_path, open_tabs=tmp_path / "tabs.json", models=tmp_path / "models.json")


async def test_the_open_tabs_come_back_in_order_with_no_worker(tmp_path, monkeypatch):
    sessions = {"old": (str(tmp_path), "Old work")}
    saved_sessions(monkeypatch, sessions)
    first, _ = run(tmp_path)
    old = await first.open("old", "Old work")
    new = await first.new(str(tmp_path))
    closed = await first.new(str(tmp_path))
    await first.close(closed.id)
    await first.set_model("old", "opus")
    await first.send(new.id, "work")
    await first.shutdown()  # stopping the app forgets no tab
    sessions[new.id] = (str(tmp_path), "New work")
    second, driver = run(tmp_path)
    await second.restore()
    assert list(second.tabs) == [old.id, new.id]
    assert [t.title for t in second.tabs.values()] == ["Old work", "New work"]
    assert second.tabs["old"].messages and second.tabs["old"].model == "opus"
    assert not driver.opened and all(t.connection is None for t in second.tabs.values())
    await second.send(new.id, "go on")  # it continues the saved session
    assert driver.opened[0].resume == new.id


async def test_a_new_tab_that_never_ran_comes_back_as_new(tmp_path, monkeypatch):
    saved_sessions(monkeypatch, {})
    first, _ = run(tmp_path)
    tab = await first.new(str(tmp_path))
    await first.rename(tab.id, "Later")
    second, driver = run(tmp_path)
    monkeypatch.setattr(history, "rename", lambda sid, title: None)
    await second.restore()
    assert second.tabs[tab.id].fresh and second.tabs[tab.id].title == "Later"
    await second.send(tab.id, "start")
    assert driver.opened[0].resume is None


async def test_a_deleted_session_is_left_out_and_an_unreadable_one_stays_saved(
    tmp_path, monkeypatch
):
    sessions = {name: (str(tmp_path), name) for name in ("good", "broken", "gone")}
    saved_sessions(monkeypatch, sessions)
    first, _ = run(tmp_path)
    for name in sessions:
        await first.open(name, name)
    del sessions["gone"]
    read = history.messages

    def messages(sid):
        if sid == "broken":
            raise OSError("busy")
        return read(sid)

    monkeypatch.setattr(history, "messages", messages)
    second, _ = run(tmp_path)
    await second.restore()
    await second.new(str(tmp_path))  # a later change keeps the unread one saved
    ids = [e["id"] for e in json.loads((tmp_path / "tabs.json").read_text())]
    assert next(iter(second.tabs)) == "good" and "broken" not in second.tabs
    assert "broken" in ids and "gone" not in ids
    monkeypatch.setattr(history, "messages", read)
    third, _ = run(tmp_path)
    await third.restore()
    assert {"good", "broken"} <= set(third.tabs)


async def test_a_session_that_runs_elsewhere_comes_back_read_only(tmp_path, monkeypatch):
    saved_sessions(monkeypatch, {"busy": (str(tmp_path), "Busy")})
    first, _ = run(tmp_path)
    await first.open("busy", "Busy")
    second, driver = run(tmp_path)
    driver.running = {"busy"}
    await second.restore()
    assert second.tabs["busy"].readonly


async def test_a_broken_list_of_tabs_starts_empty(tmp_path):
    for content in ("{", "3", '[1, {"id": 2}]'):
        (tmp_path / "tabs.json").write_text(content)
        hub, _ = run(tmp_path)
        await hub.restore()
        assert hub.tabs == {}
