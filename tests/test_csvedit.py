import json
import os
import random

import pytest

from jarvis.workspace import csvedit, files
from jarvis.workspace.hub import HubError
from test_files import home, write
from test_orchestrator import setup

__all__ = ["home"]  # a fixture of the tests of files


def shown(path):
    drawn = files.table(str(path), files.roots())
    return drawn, json.loads(drawn.content)


def save(path, edits, seen=None):
    seen = seen or shown(path)[1]["digest"]
    return files.save(str(path.resolve()), seen, edits, files.roots())


@pytest.mark.parametrize(
    "before, edit, after",
    [
        # only the cell changes: quotes, line ends, blank lines and the last line stay
        ('a,"b",c\r\n1,"2",3\r\n\r\n4,5,6', [0, 2, "X"], 'a,"b",c\r\n1,"2",X\r\n\r\n4,5,6'),
        ('a,b\n"1" ,2\n3,"4"\n', [1, 1, "9"], 'a,b\n"1" ,2\n3,"9"\n'),
        ("a,b\r1,2\r", [0, 0, 'say "hi", then\ngo'], 'a,b\r"say ""hi"", then\ngo",2\r'),
        ('a,b\n"two\nlines",2\n3,4\n', [1, 0, "n"], 'a,b\n"two\nlines",2\nn,4\n'),
        ("a;b\n1,5;2\n", [0, 0, "2;5"], 'a;b\n"2;5";2\n'),
        ("a,b,c\n1\n2,3,4\n", [0, 2, "z"], "a,b,c\n1,,z\n2,3,4\n"),
        ("a,b\n1,2\n", [0, 0, ""], "a,b\n,2\n"),
        ("only\n1\n2\n", [0, 0, ""], 'only\n""\n2\n'),
        ('a,b\n1,say "x"\n', [0, 0, "7"], 'a,b\n7,say "x"\n'),
    ],
)
def test_only_the_edited_cell_changes(home, before, edit, after):
    path = home / "Downloads" / "a.csv"
    path.write_bytes(before.encode())
    save(path, [edit])
    assert path.read_bytes() == after.encode()


@pytest.mark.parametrize("mark, encoding", [(m, e) for m, e in csvedit.MARKS] + [(b"", "utf-8")])
def test_the_encoding_and_its_mark_stay(home, mark, encoding):
    path = home / "Downloads" / "a.csv"
    path.write_bytes(mark + "name,city\r\nZoë,Köln\r\n".encode(encoding))
    save(path, [[0, 1, "München €"]])
    assert path.read_bytes() == mark + "name,city\r\nZoë,München €\r\n".encode(encoding)


def test_what_the_screen_leaves_out_is_kept(home, monkeypatch):
    monkeypatch.setattr(files, "ROWS", 3)
    monkeypatch.setattr(files, "COLUMNS", 2)
    long = "L" * 900
    lines = ["a,b,hidden"] + [f"{i},{long},h{i}" for i in range(10)]
    path = write(home / "Downloads" / "big.csv", "\n".join(lines) + "\n")
    drawn, data = shown(path)
    assert len(data["rows"]) == 3 and len(data["rows"][0]) == 2 and [0, 1] in data["long"]
    whole = files.cell(drawn.path, data["digest"], 1, 1, files.roots())
    assert whole == long
    save(path, [[1, 0, "new"]])
    lines[2] = f"new,{long},h1"
    assert path.read_text() == "\n".join(lines) + "\n"


def test_a_save_overwrites_the_file_keeps_its_mode_and_leaves_nothing_beside_it(home):
    path = write(home / "Downloads" / "a.csv", "a\n1\n")
    path.chmod(0o640)
    saved = save(path, [[0, 0, "2"]])
    assert path.read_text() == "a\n2\n" and path.stat().st_mode & 0o777 == 0o640
    assert os.listdir(path.parent) == ["a.csv"]  # no backup and no part file
    again = files.save(
        saved.path, json.loads(saved.content)["digest"], [[0, 0, "3"]], files.roots()
    )
    assert path.read_text() == "a\n3\n" and json.loads(again.content)["rows"] == [["3"]]


def test_a_file_changed_outside_is_not_written(home, monkeypatch):
    path = write(home / "Downloads" / "a.csv", "a\n1\n")
    seen = shown(path)[1]["digest"]
    path.write_text("a\n1\n2\n")
    with pytest.raises(HubError, match="changed since"):
        save(path, [[0, 0, "x"]], seen)
    assert path.read_text() == "a\n1\n2\n"
    # also when it changes while the save runs
    real = csvedit.os.fsync

    def meanwhile(handle):
        path.write_text("a\ntheirs\n")
        real(handle)

    monkeypatch.setattr(csvedit.os, "fsync", meanwhile)
    with pytest.raises(HubError, match="while it was being saved"):
        save(path, [[0, 0, "mine"]])
    assert path.read_text() == "a\ntheirs\n" and os.listdir(path.parent) == ["a.csv"]


def test_a_failed_write_leaves_the_file_whole(home, monkeypatch):
    path = write(home / "Downloads" / "a.csv", "a\n1\n")

    def full(handle):
        raise OSError(28, "No space left")

    monkeypatch.setattr(csvedit.os, "fsync", full)
    with pytest.raises(HubError, match="Not saved"):
        save(path, [[0, 0, "x"]])
    assert path.read_text() == "a\n1\n" and os.listdir(path.parent) == ["a.csv"]


def test_a_file_that_cannot_be_written_back_safely_is_view_only(home):
    latin = home / "Downloads" / "latin.csv"
    latin.write_bytes(b"name\ncaf\xe9\n")
    locked = write(home / "Downloads" / "locked.csv", "a\n1\n")
    locked.chmod(0o444)
    for path, why in ((latin, "not UTF-8"), (locked, "read-only")):
        before = path.read_bytes()
        assert why in shown(path)[1]["locked"]
        with pytest.raises(HubError, match="cannot be edited"):
            save(path, [[0, 0, "x"]])
        assert path.read_bytes() == before


def test_bad_edits_and_paths_are_refused(home):
    path = write(home / "Downloads" / "a.csv", "a,b\n1,2\n")
    seen = shown(path)[1]["digest"]
    bad = (
        [],
        [[1, 0, "x"]],
        [[0, 2, "x"]],
        [[-1, 0, "head"]],
        [[0, 0, 5]],
        [[0, 0]],
        [[0, 0, "x\0"]],
        [[0, 0, "x" * 60_000]],
        [["0", 0, "x"]],
        [[0, 0, "\ud800"]],
    )
    for edits in bad:
        with pytest.raises(HubError):
            save(path, edits, seen)
    outside = write(home / ".secret" / "k.csv", "a\n1\n")
    link = home / "Downloads" / "link.csv"
    link.symlink_to(outside)
    for other in (outside, link):
        with pytest.raises(HubError):
            files.save(str(other), files.digest(outside.read_bytes()), [[0, 0, "x"]], files.roots())
    assert path.read_text() == "a,b\n1,2\n" and outside.read_text() == "a\n1\n"


def test_any_text_is_either_changed_in_that_cell_only_or_refused():
    """Random files: the other cells and the untouched lines stay, or nothing is written."""
    random.seed(7)
    done = refused = 0
    for _ in range(20_000):
        text = "".join(random.choice('ab,," \r\n;') for _ in range(random.randint(1, 24)))
        try:
            found = csvedit.records(text, ",")
        except ValueError:
            refused += 1
            continue
        if len(found) < 2:
            continue
        row = random.randrange(len(found) - 1)
        column = random.randrange(max(len(r.values) for r in found))
        value = random.choice(["", "z", 'q"q', "x,y", "m\nn", " s "])
        old = found[row + 1].values[column] if column < len(found[row + 1].values) else None
        try:
            new = csvedit.changed(text, ",", {(row, column): value})
        except HubError:
            refused += 1
            continue
        after = [r.values for r in csvedit.records(new, ",")]
        expected = [list(r.values) for r in found]
        expected[row + 1] += [""] * (column + 1 - len(expected[row + 1]))
        expected[row + 1][column] = value
        assert after == expected, (text, row, column, value, new)
        if old == value and not text.count('"'):
            assert new == text
        record = found[row + 1]
        start = record.cells[0][0]
        assert new.startswith(text[:start]) and new.endswith(text[record.end :])
        done += 1
    assert done > 5000 and refused < done


async def test_only_the_operators_gui_saves_and_the_table_is_renewed(home, tmp_path):
    _hub, _driver, agent, brain, _tab = await setup(tmp_path)
    path = write(home / "Downloads" / "a.csv", "name\nold\n")
    brain.steps = [lambda: agent.show_file(str(path))]
    await agent.hear("show a")
    await agent.drain()
    item = agent.scratch.items[-1]
    seen = json.loads(item["versions"][-1]["content"])["digest"]
    await agent.save_table(item["id"], seen, [[0, 0, "new"]])
    assert path.read_text() == "name\nnew\n" and len(item["versions"]) == 1
    held = json.loads(item["versions"][-1]["content"])
    assert held["rows"] == [["new"]] and held["digest"] != seen
    assert "old" not in item["versions"][-1]["content"]
    assert not any("new" in line["text"] for line in agent.log)  # the agent hears nothing
    note = await agent.scratch.show("markdown", "x", title="Note")
    for wrong in (note, "s999"):
        with pytest.raises(HubError, match="Show the file again"):
            await agent.save_table(wrong, seen, [[0, 0, "z"]])
    from jarvis.workspace.orchestrator import TOOLS

    assert not {"save_table", "table_cell"} & set(TOOLS)
