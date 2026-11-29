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
