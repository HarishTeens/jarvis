# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#     "faster-whisper>=1.2",
#     "mlx-whisper>=0.4; sys_platform == 'darwin' and platform_machine == 'arm64'",
#     "sounddevice>=0.5",
#     "numpy",
# ]
# ///
"""The terminal flow of voice calibration. The work is in voice_relay/calibration.py.

    uv run scripts/calibrate_voice.py            record 8 lines, then compare
    uv run scripts/calibrate_voice.py --full     record all the lines
    uv run scripts/calibrate_voice.py --mic "MacBook Pro Microphone"
    uv run scripts/calibrate_voice.py --reuse    compare the saved recordings again

Everything runs on this computer. The first run downloads the models (a few GB). The
recordings stay in the folder below until you delete it."""

from __future__ import annotations

import argparse
import importlib.util
import sys
import time
from pathlib import Path

import numpy as np

# loaded by its path: this script has its own environment, without the voice-relay package
_SOURCE = Path(__file__).resolve().parents[1] / "src" / "voice_relay" / "calibration.py"
_SPEC = importlib.util.spec_from_file_location("calibration", _SOURCE)
assert _SPEC is not None and _SPEC.loader is not None
calibration = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = calibration  # dataclasses look their module up there
_SPEC.loader.exec_module(calibration)

FOLDER = Path.home() / ".config" / "voice-relay" / "calibration"
WARM_UP_SECONDS = 3.0


def record(folder: Path, mic: str | None, numbers: tuple[int, ...]) -> None:
    import sounddevice

    print(f"Microphone: {sounddevice.query_devices(mic, kind='input')['name']}")
    print("Speak as you normally talk to the agent. One Enter for each line.\n")
    chunks: list[np.ndarray] = []
    # one stream for all lines: a headset needs a moment each time its microphone opens
    with sounddevice.InputStream(
        device=mic,
        samplerate=calibration.RATE,
        channels=1,
        dtype="int16",
        callback=lambda data, *_: chunks.append(data.copy()),
    ):
        print("Starting the microphone ...\n")
        time.sleep(WARM_UP_SECONDS)
        at = 0
        while at < len(numbers):
            print(f"[{at + 1}/{len(numbers)}]  {calibration.LINES[numbers[at]]}")
            chunks.clear()  # it records as soon as the line shows
            typed = input("  Read it, then press Enter (r + Enter redoes the line before): ")
            if typed.strip().lower() == "r":
                at = max(at - 1, 0)
                continue
            sound = np.concatenate(chunks) if chunks else np.zeros(0, np.int16)
            problem = calibration.clip_problem(sound)
            if problem:
                print(f"  {problem} Read it again. If this repeats, try another --mic.\n")
                continue
            calibration.save_clip(folder, numbers[at], sound)
            at += 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reuse", action="store_true", help="do not record again")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="where recordings are kept")
    parser.add_argument("--mic", help="part of a microphone's name; default: the system's")
    parser.add_argument("--full", action="store_true", help="every line, not the short run")
    args = parser.parse_args()
    if not args.reuse:
        numbers = tuple(range(len(calibration.LINES))) if args.full else calibration.QUICK
        record(args.folder, args.mic, numbers)
    clips = calibration.load_clips(args.folder)
    if not clips:
        raise SystemExit(f"No recordings in {args.folder}. Run without --reuse first.")
    results = calibration.compare(
        clips, progress=lambda name: print(f"Testing {name} ...", flush=True)
    )
    text = f"{len(clips)} lines.\n{calibration.report(results)}"
    (args.folder / "report.txt").write_text(text, encoding="utf-8")
    print(f"\n{text}\n\nSaved to {args.folder / 'report.txt'}")


if __name__ == "__main__":
    main()
