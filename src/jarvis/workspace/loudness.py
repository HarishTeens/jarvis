"""Turns a quiet clip up before Whisper gets it. In a reading test of the operator's voice
this cut the mistakes, most on single words. Only Whisper gets the louder sound: the speech
detector, the audio log, the language check and the speaker match test get what the
microphone heard.

One level for the whole clip. A level that followed the voice within a clip was also
tried: it helped a little more with words said lower, and lost the gain on single words."""

from __future__ import annotations

import numpy as np

TARGET = 0.1  # the loudness speech is brought to, 20 dB below the loudest possible
MOST = 8.0  # times: 18 dB
PEAK = 0.95  # no sample is pushed past this
FLOOR = 0.004  # a clip that never gets louder holds no speech to raise


def boost(sound: np.ndarray) -> np.ndarray:
    """The sound, mono floats from -1 to 1, turned up when quiet and never down: its louder
    samples are brought to the target, as far as its highest peak allows."""
    peak = float(np.abs(sound).max()) if len(sound) else 0.0
    if peak < FLOOR:
        return sound
    loud = sound[np.abs(sound) > 0.05 * peak].astype(np.float64)
    gain = min(TARGET / np.sqrt(np.mean(loud**2)), PEAK / peak, MOST)
    return (sound * max(gain, 1.0)).astype(np.float32)
