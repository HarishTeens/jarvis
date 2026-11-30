#!/usr/bin/env python3
"""Turns the speaker match test of the workspace on or off.

    uv sync --inexact --extra voicematch    once: the packages
    uv run scripts/voice_match.py           make your voice profile, and turn the test on
    uv run scripts/voice_match.py off       remove the profile and the model

While the test is on, the log of the workspace says for each clip how closely the voice
matches yours. It blocks nothing. The profile is made from your calibration recordings
(scripts/calibrate_voice.py). It and the model stay in ~/.config/jarvis/speaker/. Restart
the workspace, or turn voice off and on, after a change."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import urllib.request

from jarvis import calibration, settings
from jarvis.workspace import speaker

URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
    "wespeaker_en_voxceleb_resnet34_LM.onnx"
)
SHA256 = "e9848563da86f263117134dfd7ad63c92355b37de492b55e325400c9d9c39012"
FOLDER = settings.CONFIG_DIR / "speaker"
FEWEST = 5  # recordings


def main() -> None:
    if sys.argv[1:] == ["off"]:
        shutil.rmtree(FOLDER, ignore_errors=True)
        print("The speaker match test is off. The profile and the model are removed.")
        return
    if sys.argv[1:]:
        sys.exit(__doc__)
    clips = calibration.load_clips(settings.CONFIG_DIR / "calibration")
    if len(clips) < FEWEST:
        sys.exit(f"Expected {FEWEST} or more recordings. Run scripts/calibrate_voice.py first.")
    FOLDER.mkdir(parents=True, exist_ok=True)
    FOLDER.chmod(0o700)
    model = FOLDER / speaker.MODEL
    if not model.exists() or hashlib.sha256(model.read_bytes()).hexdigest() != SHA256:
        print("Downloading the voice model, 27 MB…")
        with urllib.request.urlopen(URL, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != SHA256:
            sys.exit("The downloaded model is not the expected file. Nothing was changed.")
        model.write_bytes(data)
    voice = speaker.profile((sound for _, sound in clips), speaker.embedder(model))
    path = FOLDER / speaker.PROFILE
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        json.dump({"voice": voice.tolist(), "recordings": len(clips)}, file)
    print(f"The test is on, log only. Your profile is from {len(clips)} recordings: {path}")


if __name__ == "__main__":
    main()
