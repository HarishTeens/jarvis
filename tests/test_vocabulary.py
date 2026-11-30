import asyncio
import base64
import json

import numpy as np
import pytest

from jarvis.calibration import VOCABULARY
from jarvis.workspace import app, stt
from jarvis.workspace.hub import HubError
from jarvis.workspace.orchestrator import TOOLS
from jarvis.workspace.vocabulary import Vocabulary, refusal, risky


def test_words_are_kept_between_runs_and_hinted_last(tmp_path):
    path = tmp_path / "words.json"
    first = Vocabulary(path)
    assert first.hint() == VOCABULARY and first.correct("anything") == ("anything", 0)
    first.save("  Soft  Cery ", ["soft sorry", "Soft, sorry!", ""])
    first.save("Zylqor", [])
    again = Vocabulary(path)
    assert again.entries == [
        {"word": "Soft Cery", "heard": ["soft sorry"]},
        {"word": "Zylqor", "heard": []},
    ]
    assert again.hint().endswith("auto mode, Soft Cery, Zylqor.")
    assert again.hint("zylqor") == again.hint() and again.hint("Dagster").endswith(", Dagster.")
    again.save("zylqor", ["zil core"])  # the same word again replaces it
    again.remove("SOFT CERY")
    assert Vocabulary(path).entries == [{"word": "zylqor", "heard": ["zil core"]}]


def test_a_correction_changes_whole_words_only_and_once(tmp_path):
    words = Vocabulary(tmp_path / "w.json")
    words.save("Dagster", ["dag star", "dagger"])
    words.save("Kube", ["cube", "cue b"])
    words.save("star map", ["kube map"])
    said = "Open Dag-Star, dag  star. The daggers and a cubed cube's Cue b; kube map."
    assert words.correct(said) == (
        "Open Dagster, Dagster. The daggers and a cubed Kube's Kube; star map.",
        5,
    )
    # a possessive keeps its ending; another word that starts the same way stays
    assert words.correct("cube'll cube\u2019s cube'd") == ("cube'll Kube\u2019s cube'd", 1)
    assert words.correct("DAGGER run") == ("Dagster run", 1)
    words.save("Claude's", ["clods"])
    words.save("O'Neil", ["oh neil's"])
    assert words.correct("ask oh neil\u2019s") == ("ask O'Neil", 1)


def test_no_correction_can_turn_an_instruction_around(tmp_path):
    words = Vocabulary(tmp_path / "w.json")
    for heard in (
        "not",
        "yes",
        "do not",
        "don't push",
        "no way",
        "stop it",
        "delete",
        "go push",
        "ok",
        "ab",
        "one two three four five",
        "Zylqor",
    ):
        assert refusal(heard, "Zylqor"), heard
        if heard != "ab":
            with pytest.raises(HubError):
                words.save("Zylqor", [heard])
    assert words.entries == []
    assert not refusal("zil core", "Zylqor") and not refusal("go lang", "Golang")
    assert risky("cloud code") and risky("the file") and not risky("zil core")


def test_words_and_corrections_do_not_clash_and_the_list_has_an_end(tmp_path):
    words = Vocabulary(tmp_path / "w.json")
    words.save("Alpha", ["al far"])
    for word, heard in (("Beta", ["al far"]), ("Beta", ["alpha"]), ("al far", [])):
        with pytest.raises(HubError):
            words.save(word, heard)
    for bad in ("", "?!", "a b c d e", "x" * 41, "<s>"):
        with pytest.raises(HubError):
            words.save(bad, [])
    with pytest.raises(HubError, match="at most"):
        words.save("Beta", [f"bee ta{i}" for i in range(13)])
    with pytest.raises(HubError, match="full"):
        for i in range(70):
            words.save(f"Word{i}name", [])
    assert len(", ".join(e["word"] for e in words.entries)) <= 600


def test_a_broken_file_starts_empty(tmp_path):
    path = tmp_path / "w.json"
    for content in ("{", "3", '[{"word": "x"}]'):
        path.write_text(content)
        assert Vocabulary(path).entries == []


def test_the_hint_given_back_with_the_operators_words_is_dropped(tmp_path):
    words = Vocabulary(tmp_path / "w.json")
    words.save("Zylqor", [])
    words.save("Dagster", [])
    echoed = "auto mode, Zylqor, Dagster, auto mode"
    assert stt.from_the_list(words.hint(), words.hint())
    assert not stt.from_the_list(echoed)
    assert not stt.from_the_list("restart Dagster and then check Zylqor logs", words.hint())


def test_a_take_is_heard_with_and_without_the_new_word(tmp_path, monkeypatch):
    words = Vocabulary(tmp_path / "w.json")
    hints = []

    def hear(sound, service, env, hint):
        hints.append(hint)
        assert sound.dtype == np.float32 and abs(sound.max() - 0.5) < 0.01
        return "Zylqor." if "Zylqor" in hint else "Zil core."

    monkeypatch.setattr(stt, "hear", hear)

    def take(samples):
        sound = base64.b64encode(np.asarray(samples, np.int16).tobytes()).decode()
        return asyncio.run(app.teach(words, "Zylqor", sound))

    assert take([16384] * 16000) == {"now": "Zil core.", "with_word": "Zylqor."}
    assert "Zylqor" not in hints[0] and "Zylqor" in hints[1] and words.entries == []
    assert not list(tmp_path.iterdir())  # no sound and nothing else is written
    for samples, said in (([0] * 16000, "Nothing"), ([9000] * 100, "Nothing")):
        with pytest.raises(HubError, match=said):
            take(samples)
    for sound in ("not base64!", "A" * 500_000, "AAA="):
        with pytest.raises(HubError):
            asyncio.run(app.teach(words, "Zylqor", sound))


def test_the_agent_has_no_tool_for_the_words():
    assert not [name for name in TOOLS if "word" in name or "vocab" in name]
    json.dumps(TOOLS, default=str)
