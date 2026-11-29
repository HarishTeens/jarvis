from voice_relay.calibration import VOCABULARY
from voice_relay.workspace.stt import from_the_list, use_mlx


def test_the_word_list_given_back_is_not_the_operators():
    assert from_the_list("Commands to a voice agent about coding with Claude Code.")
    assert from_the_list(VOCABULARY)
    # as one model gave it back for a damaged recording, with words left out
    assert from_the_list("Commands to a voice agent about Claude Code.")
    assert not from_the_list("pull request, auto mode")  # short, so it can be meant
    assert not from_the_list("Delete the other voice relay session.")
    assert not from_the_list("Commit on the branch and open a pull request.")


def test_the_gpu_model_can_be_turned_off():
    assert not use_mlx({"VOICE_RELAY_WORKSPACE_STT": "cpu"})
