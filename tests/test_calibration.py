import numpy as np
import pytest

from voice_relay import calibration
from voice_relay.calibration import LINES, Option


def test_takes_are_kept_and_resampled(tmp_path):
    calibration.save_clip(tmp_path, 2, np.full(48_000, 1000, np.int16), rate=48_000)
    ((line, sound),) = calibration.load_clips(tmp_path)
    assert line == LINES[2] and len(sound) == calibration.RATE
    with pytest.raises(ValueError, match="int16"):
        calibration.save_clip(tmp_path, 0, np.zeros(10, np.float32))


def test_word_errors():
    said = calibration.words("Delete the other voice-relay session.")
    assert calibration.errors(said, said) == 0
    assert calibration.errors(said, calibration.words("delete the mother voice relay")) == 2


def test_results_are_ranked_and_only_settings_the_app_has_are_offered():
    def heard(text):
        return lambda: lambda sound: text

    def broken():
        raise OSError("no model")

    options = [
        Option("broken", broken, {"A": "1"}),
        Option("poor", heard("run test"), {"A": "2"}),
        Option("exact", heard("Run the tests")),  # the app cannot use it
    ]
    seen = []
    results = calibration.compare([("Run the tests.", np.zeros(1))], options, seen.append)
    assert [r.option.name for r in results] == ["exact", "poor", "broken"]
    assert seen == ["broken", "poor", "exact"] and "no model" in results[-1].failed
    assert calibration.best_usable(results).option.name == "poor"
    assert "A=2" in calibration.report(results)
    with pytest.raises(ValueError):
        calibration.compare([], options)


def test_takes_with_no_sound_or_a_dropout_are_refused():
    rate = calibration.RATE
    speech = np.where(np.arange(2 * rate) % 2, 2000, -2000).astype(np.int16)
    assert calibration.clip_problem(speech) == ""
    assert "Nothing" in calibration.clip_problem(np.zeros(rate, np.int16))
    cut = np.concatenate([speech, np.zeros(rate, np.int16)])
    assert "dropped out for 1.0 s" in calibration.clip_problem(cut)


def test_words_with_an_r_are_scored_apart():
    said = calibration.words("Rerun the broken server now")
    assert calibration.missed(said, calibration.words("we run the broken fish now")) == [
        "rerun",
        "server",
    ]
    assert calibration.missed(said, calibration.words("the broken server")) == ["rerun", "now"]
    assert calibration.missed(said, said) == []
    heard = Option("some", lambda: lambda sound: "the dog sat")
    result = calibration.score(heard, [("The red car sat.", np.zeros(1))])
    assert (result.r_missed, result.other_missed) == (1.0, 0.0)
    assert "Are R words harder?" in calibration.report([result])
