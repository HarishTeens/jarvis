import sys
import types

import numpy as np
from loguru import logger

from jarvis.calibration import VOCABULARY
from jarvis.workspace.stt import from_the_list, lone_thanks, transcribe, use_mlx


def test_the_word_list_given_back_is_not_the_operators():
    assert from_the_list("Commands to a voice agent about coding with Claude Code.")
    assert from_the_list(VOCABULARY)
    # as one model gave it back for a damaged recording, with words left out
    assert from_the_list("Commands to a voice agent about Claude Code.")
    assert not from_the_list("pull request, auto mode")  # short, so it can be meant
    assert not from_the_list("Delete the other Jarvis session.")
    assert not from_the_list("Commit on the branch and open a pull request.")


def test_only_a_lone_thank_you_is_dropped():
    for noise in ("Thank you.", "thank you", " Thank you! "):
        assert lone_thanks(noise)
    for meant in (
        "yes",
        "Okay.",
        "No.",
        "Thanks.",
        "Thank you, now run the tests.",
        "Yes, thank you.",
    ):
        assert not lone_thanks(meant)


def test_the_log_has_whispers_scores_and_none_of_its_words(monkeypatch):
    def segment(text, no_speech):
        return {
            "text": text,
            "no_speech_prob": no_speech,
            "avg_logprob": -0.42,
            "start": 0,
            "end": 2,
        }

    found = {"segments": [segment("secret plan", 0.12), segment("more secrets", 0.75)]}
    fake = types.SimpleNamespace(transcribe=lambda *a, **k: found)
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake)
    lines = []
    sink = logger.add(lines.append, format="{message}")
    try:
        assert transcribe(np.zeros(16, np.float32)) == "secret plan"
        logged = "".join(lines)
        assert transcribe(np.zeros(16, np.float32), scores=False) == "secret plan"
    finally:
        logger.remove(sink)
    assert "no speech 0.12, average log probability -0.42, kept" in logged
    assert "no speech 0.75, average log probability -0.42, left out" in logged
    assert "secret" not in logged and "".join(lines) == logged


def test_the_gpu_model_can_be_turned_off():
    assert not use_mlx({"JARVIS_WORKSPACE_STT": "cpu"})
