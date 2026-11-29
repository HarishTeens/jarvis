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

    uv run scripts/calibrate_voice.py            record, then compare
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


def record(folder: Path, mic: str | None, first: int = 1) -> None:
    import sounddevice

    print(f"Microphone: {sounddevice.query_devices(mic, kind='input')['name']}")
    print("Speak as you normally talk to the agent.\n")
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
        number = first - 1
        while number < len(calibration.LINES):
            print(f"[{number + 1}/{len(calibration.LINES)}]  {calibration.LINES[number]}")
            input("  Press Enter, then read the line.")
            chunks.clear()
            input("  Recording. Press Enter when you are done.")
            sound = np.concatenate(chunks) if chunks else np.zeros(0, np.int16)
            problem = calibration.clip_problem(sound)
            if problem:
                print(f"  {problem} Read it again. If this repeats, try another --mic.\n")
                continue
            calibration.save_clip(folder, number, sound)
            if input("  Enter to go on, or r to read it again: ").strip().lower() != "r":
                number += 1
            print()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reuse", action="store_true", help="do not record again")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="where recordings are kept")
    parser.add_argument("--mic", help="part of a microphone's name; default: the system's")
    parser.add_argument("--start", type=int, default=1, help="record from this line on")
    args = parser.parse_args()
    if not args.reuse:
        record(args.folder, args.mic, args.start)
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
