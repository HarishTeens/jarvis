"""Noise filters for the microphone, such as a fan: audio goes through one of them before the
speech detector and before Whisper hear it. The page `scripts/noise_lab.py` compares them on
the live microphone, and saves the choice in `noise-filter.json`, which the voice reads when
it starts. A computer with no choice of its own uses the one in `room/` beside this file.

Every filter is a stream: it takes chunks of any length and gives back as many samples, a
little late, so a filter can be swapped in the middle of a call. All work on 16 kHz mono
floats from -1 to 1."""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from loguru import logger
from pipecat.audio.filters.base_audio_filter import BaseAudioFilter
from pipecat.frames.frames import FilterControlFrame, FilterEnableFrame

RATE = 16_000
FILE = "noise-filter.json"
PROFILE = "noise-profile.npy"
SHIPPED = Path(__file__).parent / "room"  # the choice and the room profile kept in the repository


class Filter(Protocol):
    def process(self, chunk: np.ndarray) -> np.ndarray: ...
    def reset(self) -> None: ...


class Passthrough:
    def process(self, chunk: np.ndarray) -> np.ndarray:
        return chunk

    def reset(self) -> None:
        pass


class HighPass:
    """Cuts what is below `cutoff` Hz: the rumble of a fan and of the room. Speech has
    almost nothing there."""

    def __init__(self, cutoff: float = 120.0) -> None:
        from scipy.signal import butter

        self._sos = butter(4, cutoff, "highpass", fs=RATE, output="sos")
        self.reset()

    def reset(self) -> None:
        from scipy.signal import sosfilt_zi

        self._state = sosfilt_zi(self._sos) * 0.0

    def process(self, chunk: np.ndarray) -> np.ndarray:
        from scipy.signal import sosfilt

        if not len(chunk):
            return chunk
        out, self._state = sosfilt(self._sos, chunk.astype(np.float64), zi=self._state)
        return out.astype(np.float32)


class Gate:
    """Spectral gating: each frequency is turned down while it holds only what the noise
    is. The noise is what a steady sound such as a fan leaves: either found as the quietest
    each frequency gets over the last second and a half, or given as a profile that was
    recorded in the room. Speech is louder than that in its own frequencies, and passes."""

    N = 512  # samples of a frame: 32 ms
    HOP = 128
    HISTORY = int(1.5 * RATE / 128)
    SMOOTH = 0.85  # of the power of a frame, over time
    BIAS = 1.8  # the quietest moment underrates the noise
    PROFILE_BIAS = 1.25
    SUBTRACT = 1.6  # how much more than the noise is taken away
    # the least gain: -12 dB. Cutting deeper cost words of a voice little louder than the noise
    FLOOR = 0.25
    RELEASE = 0.75  # how slowly the gain may fall again

    def __init__(self, profile: np.ndarray | None = None) -> None:
        if profile is not None and len(profile) != self.N // 2 + 1:
            raise ValueError(f"profile: expected {self.N // 2 + 1} bins, got {len(profile)}")
        self._profile = None if profile is None else np.asarray(profile, np.float64)
        self._window = np.hanning(self.N + 1)[:-1]
        self._scale = 1.0 / (self._window**2).reshape(-1, self.HOP).sum(axis=0).mean()
        self.reset()

    def reset(self) -> None:
        self._input = np.zeros(self.N)
        self._pending = np.zeros(0)
        self._added = np.zeros(self.N)
        self._ready = np.zeros(self.HOP)  # one hop of delay in front, so a call is never short
        self._power: np.ndarray | None = None
        self._quiet: deque[np.ndarray] = deque(maxlen=self.HISTORY)
        self._gain = np.ones(self.N // 2 + 1)

    def _noise(self, power: np.ndarray) -> np.ndarray:
        if self._profile is not None:
            return self._profile * self.PROFILE_BIAS
        self._quiet.append(power)
        return np.min(self._quiet, axis=0) * self.BIAS

    def _frame(self, hop: np.ndarray) -> np.ndarray:
        self._input = np.concatenate([self._input[self.HOP :], hop])
        spectrum = np.fft.rfft(self._input * self._window)
        power = spectrum.real**2 + spectrum.imag**2
        self._power = (
            power if self._power is None else self.SMOOTH * self._power + (1 - self.SMOOTH) * power
        )
        noise = self._noise(self._power)
        gain = np.sqrt(
            np.clip(1.0 - self.SUBTRACT * noise / (self._power + 1e-12), self.FLOOR**2, 1.0)
        )
        gain = np.convolve(gain, [0.25, 0.5, 0.25], mode="same")  # no single bin flutters
        self._gain = np.maximum(gain, self.RELEASE * self._gain)
        out = np.fft.irfft(spectrum * self._gain, self.N) * self._window * self._scale
        self._added += out
        done, self._added = (
            self._added[: self.HOP].copy(),
            np.concatenate([self._added[self.HOP :], np.zeros(self.HOP)]),
        )
        return done

    def process(self, chunk: np.ndarray) -> np.ndarray:
        wanted = len(chunk)
        self._pending = np.concatenate([self._pending, chunk.astype(np.float64)])
        made = []
        while len(self._pending) >= self.HOP:
            made.append(self._frame(self._pending[: self.HOP]))
            self._pending = self._pending[self.HOP :]
        self._ready = np.concatenate([self._ready, *made]) if made else self._ready
        out, self._ready = self._ready[:wanted], self._ready[wanted:]
        return out.astype(np.float32)


class RNNoise:
    """RNNoise, a small neural network that was made to take noise out of speech in real
    time. Needs the extra `denoise` (pyrnnoise)."""

    def __init__(self) -> None:
        from pyrnnoise import RNNoise as Net

        self._make = lambda: Net(sample_rate=RATE)
        self.reset()

    def reset(self) -> None:
        self._net = self._make()
        self._ready = np.zeros(
            160
        )  # a frame of 10 ms is the unit: one in front, so no call is short

    def process(self, chunk: np.ndarray) -> np.ndarray:
        wanted = len(chunk)
        if wanted:
            pcm = np.clip(chunk * 32768, -32768, 32767).astype(np.int16).reshape(1, -1)
            made = [
                np.asarray(frame, np.float32).reshape(-1) / 32768
                for _prob, frame in self._net.denoise_chunk(pcm, partial=False)
            ]
            if made:
                self._ready = np.concatenate([self._ready, *made])
        out, self._ready = self._ready[:wanted], self._ready[wanted:]
        if len(out) < wanted:  # the very first calls, while the network fills its frame
            out = np.concatenate([np.zeros(wanted - len(out), np.float32), out])
        return out.astype(np.float32)


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    about: str
    make: Callable[[np.ndarray | None], Filter]
    needs: str = ""  # what must be installed
    uses_profile: bool = False


KINDS: dict[str, Kind] = {
    k.key: k
    for k in (
        Kind("none", "No filter", "What the microphone gives.", lambda profile: Passthrough()),
        Kind(
            "highpass",
            "High-pass 120 Hz",
            "Removes the low rumble of a fan. Nothing else changes.",
            lambda profile: HighPass(120.0),
        ),
        Kind(
            "gate",
            "Spectral gate",
            "Learns the steady noise as it goes and turns those frequencies down.",
            lambda profile: Gate(),
        ),
        Kind(
            "learned",
            "Gate with a room profile",
            "The same, with the noise of your room recorded once: the fan alone.",
            lambda profile: Gate(profile),
            uses_profile=True,
        ),
        Kind(
            "rnnoise",
            "RNNoise",
            "A small neural network for noise in speech.",
            lambda profile: RNNoise(),
            needs="pyrnnoise (uv sync --extra denoise)",
        ),
    )
}


def available(key: str) -> str:
    """Why a filter cannot run here; empty when it can."""
    if key not in KINDS:
        return "no such filter"
    if key == "rnnoise":
        try:
            import pyrnnoise  # noqa: F401
        except ImportError:
            return f"needs {KINDS[key].needs}"
    return ""


def make(key: str, profile: np.ndarray | None = None) -> Filter:
    """A filter, ready for a new stream. Raises ValueError for one that cannot run."""
    if reason := available(key):
        raise ValueError(f"{key}: {reason}")
    kind = KINDS[key]
    if kind.uses_profile and profile is None:
        raise ValueError(f"{key}: needs a room profile. Record the fan alone first.")
    return kind.make(profile)


def profile_of(sound: np.ndarray) -> np.ndarray:
    """The noise of a room, from a recording of it alone: the average power of each frequency
    of the gate."""
    n, hop = Gate.N, Gate.HOP
    if len(sound) < n * 4:
        raise ValueError("The recording is too short: record at least a second of the fan.")
    window = np.hanning(n + 1)[:-1]
    frames = np.stack([sound[i : i + n] * window for i in range(0, len(sound) - n, hop)])
    power = np.abs(np.fft.rfft(frames, axis=1)) ** 2
    return power.mean(axis=0)


def _own_or_shipped(folder: Path, name: str) -> Path:
    own = folder / name
    return own if own.exists() else SHIPPED / name


@dataclass
class Settings:
    """What the voice uses: a filter, and how readily the speech detector says it hears
    speech. Kept in the config folder."""

    filter: str = "none"
    confidence: float = 0.7  # of the speech detector: higher takes more to count as speech
    min_volume: float = 0.6  # of it too: quieter sound is not speech
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, folder: Path) -> Settings:
        try:
            held = json.loads(_own_or_shipped(folder, FILE).read_text(encoding="utf-8"))
            chosen = str(held.get("filter", "none"))
            return cls(
                filter=chosen if chosen in KINDS else "none",
                confidence=min(0.95, max(0.3, float(held.get("confidence", 0.7)))),
                min_volume=min(0.9, max(0.0, float(held.get("min_volume", 0.6)))),
            )
        except (OSError, ValueError, TypeError, AttributeError):
            return cls()

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / (FILE + ".part")
        part.write_text(
            json.dumps(
                {
                    "filter": self.filter,
                    "confidence": self.confidence,
                    "min_volume": self.min_volume,
                }
            ),
            encoding="utf-8",
        )
        part.replace(folder / FILE)


def saved_profile(folder: Path) -> np.ndarray | None:
    try:
        held = np.load(_own_or_shipped(folder, PROFILE))
        return held if held.shape == (Gate.N // 2 + 1,) else None
    except (OSError, ValueError):
        return None


def live(folder: Path) -> Any | None:
    """The filter of the voice, as the saved choice says, for pipecat's transport. None when
    there is none to use, or it cannot run here: the voice then works as ever."""
    chosen = Settings.load(folder).filter
    if chosen == "none":
        return None
    try:
        stream = make(chosen, saved_profile(folder))
    except ValueError as error:
        logger.warning("voice: the noise filter is off: {}", error)
        return None
    logger.info("voice: noise filter: {}", KINDS[chosen].label)
    return LiveFilter(stream)


class LiveFilter(BaseAudioFilter):
    """A filter as pipecat's transport takes it: it works on the microphone's audio before
    the speech detector and Whisper. Anything that goes wrong leaves the sound as it was."""

    def __init__(self, stream: Filter) -> None:
        self._stream, self._on, self._rate = stream, True, RATE

    async def start(self, sample_rate: int) -> None:
        self._rate = sample_rate
        if sample_rate != RATE:
            logger.warning(
                "voice: the noise filter needs {} Hz, not {}: it is off", RATE, sample_rate
            )
        self._stream.reset()

    async def stop(self) -> None:
        pass

    async def process_frame(self, frame: FilterControlFrame) -> None:
        if isinstance(frame, FilterEnableFrame):
            self._on = frame.enable

    async def filter(self, audio: bytes) -> bytes:
        if not self._on or self._rate != RATE or len(audio) < 2:
            return audio
        try:
            sound = np.frombuffer(audio[: len(audio) // 2 * 2], np.int16).astype(np.float32) / 32768
            made = self._stream.process(sound)
            return (np.clip(made, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        except Exception as error:  # a filter must never take the voice down
            logger.warning("voice: the noise filter failed: {}", type(error).__name__)
            return audio
