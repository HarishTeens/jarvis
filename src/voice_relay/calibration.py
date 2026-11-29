"""Finds the speech recognition that understands a user's voice best: the user reads the
LINES aloud, and each option transcribes the same recordings and is scored against them.

It does no terminal or web work, so any onboarding flow can use it:

1. Show each of LINES and record the user. Ask again when `clip_problem` names a problem,
   else keep the take with `save_clip`.
2. Call `compare(load_clips(folder))`. It blocks for a long time, so a server calls it in a
   thread. `progress` is told which option runs.
3. Show `report(results)`, or take `best_usable(results).settings` for the config file.

Everything runs on this computer. The first use of a model downloads it. The module imports
nothing from the rest of the package, so it also runs alone (scripts/calibrate_voice.py)."""

from __future__ import annotations

import importlib.util
import re
import time
import wave
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

RATE = 16_000  # what Whisper hears
QUIET_PEAK = 300  # of 32767: a take that never gets louder holds no speech
DROPOUT_SECONDS = 0.2  # a live microphone is never exactly silent for this long
LINES = (
    "What was I working on yesterday?",
    "Delete the other voice relay session.",
    "Open a new session in the voice relay project.",
    "Ask Claude Code to run the tests, but do not fix anything.",
    "Stop, and check the git status instead.",
    "Switch to auto mode for all new sessions and when I resume one.",
    "When the voice agent is speaking, I need to be able to interrupt it.",
    "Make the chat persist after the server restarts.",
    "Commit the changes on this branch and open a pull request against staging.",
    "Which session is waiting for my approval?",
    "Draw a flowchart of the voice pipeline on the canvas.",
    "No, not that one. I meant the older copy.",
    # many R sounds, at the start, middle and end of words and next to other consonants
    "Rerun the broken parser after the server restarts.",
    "Review the error report from the orchestrator.",
    "Our free trial for new riders runs for three more days.",
    "Push the branch to the remote repository right now.",
    "The front door driver ordered four cars from the airport.",
    "Remove the red arrow near the ledger database and redraw it.",
    "I have restarted the session.",
)
# the short run: commands and R sounds, as indexes of LINES so that takes keep their numbers
QUICK = (1, 5, 8, 9, 12, 15, 16, 18)
VOCABULARY = (
    "Commands to a voice agent about coding with Claude Code: voice relay, session, canvas, "
    "Whisper, Kokoro, orchestrator, git, branch, staging, commit, pull request, auto mode."
)
MLX_TURBO = "mlx-community/whisper-large-v3-turbo"

Transcribe = Callable[[np.ndarray], str]  # sound at RATE, floats from -1 to 1


@dataclass(frozen=True)
class Option:
    name: str
    load: Callable[[], Transcribe]
    # the voice-relay settings that select it; None when the app cannot use it yet
    settings: dict[str, str] | None = None


@dataclass
class Result:
    option: Option
    wrong: float = 1.0  # the share of wrong words
    seconds: float = 0.0  # the median time for one line
    mistakes: list[tuple[str, str]] = field(default_factory=list)  # (line, heard)
    failed: str = ""  # why it gave no score
    # the share of the line's words not heard, for words spelled with an r and for the rest
    r_missed: float = 0.0
    other_missed: float = 0.0


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def missed(said: Sequence[str], heard: Sequence[str]) -> list[str]:
    """The words of the line that the fewest changes do not match with what was heard."""
    cost = [[i + j for j in range(len(heard) + 1)] for i in range(len(said) + 1)]
    for i, word in enumerate(said, 1):
        for j, other in enumerate(heard, 1):
            change = cost[i - 1][j - 1] + (word != other)
            cost[i][j] = min(change, cost[i - 1][j] + 1, cost[i][j - 1] + 1)
    lost, i, j = [], len(said), len(heard)
    while i:
        if j and cost[i][j] == cost[i - 1][j - 1] + (said[i - 1] != heard[j - 1]):
            if said[i - 1] != heard[j - 1]:
                lost.append(said[i - 1])
            i, j = i - 1, j - 1
        elif cost[i][j] == cost[i - 1][j] + 1:
            lost.append(said[i - 1])
            i -= 1
        else:
            j -= 1
    return lost[::-1]


def errors(said: Sequence[str], heard: Sequence[str]) -> int:
    """The fewest word changes, additions and removals from one to the other."""
    row = list(range(len(heard) + 1))
    for i, word in enumerate(said, 1):
        above, row[0] = row[0], i
        for j, other in enumerate(heard, 1):
            above, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, above + (word != other))
    return row[-1]


# recordings


def clip_path(folder: Path, number: int) -> Path:
    """The recording of LINES[number]."""
    return folder / f"{number + 1:02}.wav"


def save_clip(folder: Path, number: int, sound: np.ndarray, rate: int = RATE) -> None:
    """Keeps a take of LINES[number]: mono 16-bit sound at any rate."""
    if sound.dtype != np.int16:
        raise ValueError(f"sound: expected int16, got {sound.dtype}")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)  # a voice is private
    with wave.open(str(clip_path(folder, number)), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(sound.tobytes())


def clip_problem(sound: np.ndarray, rate: int = RATE) -> str:
    """Why a take of int16 sound cannot be used to judge recognition; empty when it can."""
    if not sound.size or np.abs(sound.astype(np.int32)).max() < QUIET_PEAK:
        return "Nothing was heard."
    edges = np.flatnonzero(np.diff(np.concatenate([[0], sound.ravel() == 0, [0]])))
    longest = max(
        (end - start for start, end in zip(edges[::2], edges[1::2], strict=True)), default=0
    )
    if longest >= DROPOUT_SECONDS * rate:
        return f"The microphone dropped out for {longest / rate:.1f} s."
    return ""


def load_clip(path: Path) -> np.ndarray:
    with wave.open(str(path)) as file:
        rate = file.getframerate()
        sound = np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float32)
    if rate != RATE:
        sound = np.interp(np.arange(0, len(sound), rate / RATE), np.arange(len(sound)), sound)
    return (sound / 32768).astype(np.float32)


def load_clips(folder: Path) -> list[tuple[str, np.ndarray]]:
    """Each recorded line with its sound. Lines with no take are left out."""
    return [
        (line, load_clip(path))
        for number, line in enumerate(LINES)
        if (path := clip_path(folder, number)).exists()
    ]


# options


def _faster(model: str, prompt: str | None) -> Callable[[], Transcribe]:
    def load() -> Transcribe:
        from faster_whisper import WhisperModel

        loaded = WhisperModel(model, device="cpu", compute_type="int8")

        def transcribe(sound: np.ndarray) -> str:
            parts, _ = loaded.transcribe(sound, language="en", initial_prompt=prompt)
            return " ".join(part.text.strip() for part in parts)

        return transcribe

    return load


def _mlx(prompt: str | None) -> Callable[[], Transcribe]:
    def load() -> Transcribe:
        import mlx_whisper

        return lambda sound: mlx_whisper.transcribe(
            sound, path_or_hf_repo=MLX_TURBO, language="en", initial_prompt=prompt
        )["text"].strip()

    return load


def _has_mlx() -> bool:
    try:
        return importlib.util.find_spec("mlx_whisper") is not None
    except ValueError:  # the empty stand-in that services.stt puts in sys.modules
        return False


def options() -> list[Option]:
    """What can run here. The GPU options need Apple silicon and mlx-whisper."""
    found = []
    for model in ("small", "large-v3-turbo"):
        settings = {
            "VOICE_RELAY_STT": "whisper",
            "VOICE_RELAY_STT_MODEL": model,
            "VOICE_RELAY_STT_LANGUAGE": "en",
        }
        found.append(Option(model, _faster(model, None), settings))
        found.append(Option(f"{model} + vocabulary", _faster(model, VOCABULARY)))
    if _has_mlx():
        found.append(Option("large-v3-turbo on the Mac GPU", _mlx(None)))
        found.append(Option("large-v3-turbo on the Mac GPU + vocabulary", _mlx(VOCABULARY)))
    return found


# scoring


def score(option: Option, clips: Sequence[tuple[str, np.ndarray]]) -> Result:
    try:
        transcribe = option.load()
        transcribe(clips[0][1])  # the first call also loads, so it is not timed
        result = Result(option)
        wrong = total = 0
        said_words = {True: 0, False: 0}  # by whether the word has an r
        lost_words = {True: 0, False: 0}
        spent = []
        for line, sound in clips:
            began = time.monotonic()
            heard = transcribe(sound)
            spent.append(time.monotonic() - began)
            said, got = words(line), words(heard)
            count = errors(said, got)
            wrong, total = wrong + count, total + len(said)
            for counts, some in ((said_words, said), (lost_words, missed(said, got))):
                for word in some:
                    counts["r" in word] += 1
            if count:
                result.mistakes.append((line, heard))
    except Exception as error:  # one option that fails must not lose the others
        return Result(option, failed=f"{type(error).__name__}: {error}")
    result.wrong, result.seconds = wrong / total, float(np.median(spent))
    result.r_missed = lost_words[True] / max(said_words[True], 1)
    result.other_missed = lost_words[False] / max(said_words[False], 1)
    return result


def compare(
    clips: Sequence[tuple[str, np.ndarray]],
    candidates: Iterable[Option] | None = None,
    progress: Callable[[str], None] = lambda name: None,
) -> list[Result]:
    """Scores each option on the same clips. The best comes first: the fewest wrong words,
    then the fastest. Failed options come last."""
    if not clips:
        raise ValueError("clips: expected one or more recordings, got none")
    results = []
    for option in options() if candidates is None else candidates:
        progress(option.name)
        results.append(score(option, clips))
    return sorted(results, key=lambda r: (bool(r.failed), r.wrong, r.seconds))


def best_usable(results: Iterable[Result]) -> Result | None:
    """The first result of a ranked list that the app can be set to. It ranks by accuracy,
    so an onboarding flow should show its time too: a slow model delays each reply."""
    return next((r for r in results if not r.failed and r.option.settings), None)


def report(results: Sequence[Result]) -> str:
    lines = ["Fewer wrong words is better.", "", f"{'wrong words':>11}  {'seconds':>7}  option"]
    for r in results:
        if not r.failed:
            lines.append(f"{r.wrong:>11.0%}  {r.seconds:>7.1f}  {r.option.name}")
    lines += [f"failed: {r.option.name}: {r.failed}" for r in results if r.failed]
    lines += [
        "",
        "Are R words harder? The share of the lines' words not heard. R words are those",
        "spelled with an r, so this is a rough guide to the sound.",
        "",
        f"{'R words':>8}  {'others':>7}  option",
    ]
    lines += [
        f"{r.r_missed:>8.0%}  {r.other_missed:>7.0%}  {r.option.name}"
        for r in results
        if not r.failed
    ]
    lines += ["", "Mistakes:"]
    for r in results:
        if r.mistakes:
            lines.append(f"\n## {r.option.name}")
            lines += [f"  read:  {line}\n  heard: {heard}" for line, heard in r.mistakes]
    best = best_usable(results)
    if best and best.option.settings:
        lines += ["", f"Most accurate option the app can use now: {best.option.name}"]
        lines += [f"  {name}={value}" for name, value in best.option.settings.items()]
    return "\n".join(lines)
