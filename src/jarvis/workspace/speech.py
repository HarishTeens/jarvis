"""What the voice says and when: one line at a time, never over the operator, dropped when
they talk over it. A line's tab comes forward as the line starts."""

from __future__ import annotations

import asyncio
import random
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

START_SECONDS = 8.0  # a line that has not started by now will not
END_SECONDS = 90.0
ECHO_AFTER = 1.0  # speech that starts later than this after the voice is not its echo
ECHO_EARLY = 0.2  # the start of speech is an estimate, so it can seem to come first
ECHO_WORDS = 4  # shorter answers, such as "yes, retry it", often repeat the question
ECHO_SHARE = 0.8


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


# a commit hash: 7 to 40 hexadecimal digits with both a digit and a letter, so a number such as
# 2520000 and a word such as "defaced" stay
HASH = r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b"


def unhashed(text: str) -> str:
    """The text without commit hashes, which are unpleasant to hear. What is left reads on:
    "committed a654964, pushed" is "committed, pushed". Nothing else is touched."""

    def gone(found: re.Match[str]) -> str:
        after = text[found.end() : found.end() + 1]
        return "" if after in ("", ",", ".", ";", ":", "!", "?", "\n") else " "

    pattern = rf"[ \t]*\(?[ \t]*{HASH}(?:[ \t]*\.{{2,3}}[ \t]*{HASH})?[ \t]*\)?[ \t]*"
    return re.sub(pattern, gone, text, flags=re.I).strip()


def pronounced(text: str) -> str:
    """The text as the voice is to say it. It reads "MR" and "MRs" as "Mister", so a merge
    request is spelled out. Only in capitals: "Mr. Smith" stays. Commit hashes are left out."""
    text = re.sub(r"\bMR(?:['\u2019]?s)?\b", lambda m: "M R" if m[0] == "MR" else "M R's", text)
    return unhashed(text)


# what a person says before they start: "okay, checking". Only for what looks like a request:
# the model, which takes seconds, decides what is not one
LOOKUP = frozenset(
    [
        "what",
        "what's",
        "whats",
        "which",
        "where",
        "when",
        "who",
        "why",
        "how",
        "is",
        "are",
        "was",
        "were",
        "did",
        "does",
        "do",
        "has",
        "have",
        "check",
        "show",
        "list",
        "find",
        "look",
        "see",
        "read",
        "summarize",
        "summarise",
        "status",
        "any",
    ]
)
ACTION = frozenset(
    [
        "run",
        "start",
        "open",
        "send",
        "ask",
        "tell",
        "make",
        "create",
        "fix",
        "update",
        "add",
        "remove",
        "delete",
        "close",
        "stop",
        "cancel",
        "retry",
        "restart",
        "commit",
        "push",
        "pull",
        "merge",
        "deploy",
        "write",
        "build",
        "test",
        "give",
        "switch",
        "pause",
        "resume",
        "rename",
        "can",
        "could",
        "would",
        "will",
    ]
)
OPENERS = frozenset(["hey", "hi", "okay", "ok", "jarvis", "please", "so", "and", "now"])
CHECKING = ("Okay, checking.", "Checking.", "Let me check.", "One sec, checking.", "Looking.")
DOING = ("Okay.", "On it.", "Sure.", "Got it.", "Okay, on it.")
SHORTEST_REQUEST = 3  # words: "yes", "the second one" and "stop" are answered at once


def acknowledgment(
    text: str, last: str = "", pick: Callable[[Sequence[str]], str] | None = None
) -> str:
    """A few words to say at once for a request, before the model has thought: "Okay,
    checking." Empty for what does not look like one, so singing and answers get none. It
    differs from `last`, and is too short to be taken for an echo of the voice."""
    got = words(text)
    while got and got[0] in OPENERS:
        got = got[1:]
    if len(got) < SHORTEST_REQUEST:
        return ""
    pool = CHECKING if got[0] in LOOKUP else DOING if got[0] in ACTION else ()
    options = [line for line in pool if line != last]
    return (pick or random.choice)(options) if options else ""


@dataclass
class Sound:
    """A stretch of the voice's audio."""

    text: str
    start: float
    end: float | None = None  # None while it plays


@dataclass(frozen=True)
class Echo:
    """When speech taken for an echo began, against the audio it repeats."""

    after_start: float
    after_end: float | None  # None: the voice still played

    def __str__(self) -> str:
        began = f"speech began {max(self.after_start, 0):.2f}s after the audio started"
        if self.after_end is None:
            return f"{began}, while it played"
        return f"{began}, {self.after_end:.2f}s after it ended"


class Speech:
    def __init__(
        self,
        speak: Callable[[str], Awaitable[None]],
        focus: Callable[[str], Awaitable[None]],
    ) -> None:
        self.epoch = 0  # grows when the operator talks over the voice
        self.deaf = False  # the mic is muted for Jarvis: what is heard does not touch it
        # set by the voice: whether speech at the microphone cuts the audio off
        self.interruptible: Callable[[bool], None] | None = None
        self._speak, self._focus = speak, focus
        self.cut: Callable[[], Awaitable[None]] | None = None  # set by the voice: stops audio
        self._queue: deque[tuple[str, str, bool]] = deque()
        self._quiet = asyncio.Event()  # the operator is not talking
        self._quiet.set()
        self._started, self._ended = asyncio.Event(), asyncio.Event()
        self._playing = False
        self.answering = False  # the line that plays answers the operator
        self._line = ""  # the text that was last given to the voice
        self._sounds: deque[Sound] = deque(maxlen=12)
        self._onset: float | None = None  # when the operator's turn began
        self.acknowledges = True  # says "okay, checking" at once for a request
        self._acknowledged = ""
        self._task: asyncio.Task[None] | None = None

    def say(self, text: str, tab: str = "", epoch: int | None = None, reply: bool = False) -> bool:
        """Queues a line. A line of an answer the operator talked over is dropped."""
        if epoch is not None and epoch != self.epoch:
            return False
        self._queue.append((text, tab, reply))
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())
        return True

    async def took_message(self) -> None:
        """A new message of the operator: whatever was to be said is about an older one, so
        it is dropped, also what plays now."""
        self.epoch += 1
        self._queue.clear()
        if self._playing:
            self._started.set()
            self._ended.set()
            if self.cut:
                await self.cut()

    def acknowledge(self, request: str) -> None:
        """Says a short acknowledgment of the operator's request, right away. Call it after
        `took_message`, so that it is the first thing of the answer."""
        if self.deaf or not self.acknowledges:
            return
        if line := acknowledgment(request, self._acknowledged):
            self._acknowledged = line
            self.say(line, reply=True)

    def sounding(self) -> bool:
        """True while the voice's audio plays."""
        return bool(self._sounds) and self._sounds[-1].end is None

    def mic(self, muted: bool) -> None:
        """Muting is of the operator's microphone only. Jarvis speaks as before, and what
        the microphone hears meanwhile neither cuts it off nor drops its lines."""
        self.deaf = muted
        if self.interruptible is not None:
            self.interruptible(not muted)
        if muted:
            self._quiet.set()

    def just_said(self, word: str, began: float) -> bool:
        """True when the voice was saying the word as that speech began, or just before."""
        return any(
            word in sound.text.lower()
            and sound.start - ECHO_EARLY <= began
            and (sound.end is None or began <= sound.end + ECHO_AFTER)
            for sound in self._sounds
        )

    def operator_started(self) -> None:
        if self.deaf:
            return
        if self._playing or self._queue:
            self.epoch += 1
            self._queue.clear()
            self._started.set()
            self._ended.set()
        self._quiet.clear()

    def operator_stopped(self) -> None:
        self._quiet.set()

    def voice_started(self) -> None:
        if not self._sounds or self._sounds[-1].end is not None:
            self._sounds.append(Sound(self._line, time.monotonic()))
        self._started.set()

    def voice_stopped(self) -> None:
        if self._sounds and self._sounds[-1].end is None:
            self._sounds[-1].end = time.monotonic()
        self._ended.set()

    def speech_began(self, ago: float) -> None:
        """Speech was found that began `ago` seconds ago. The first in a turn counts."""
        if self._onset is None:
            self._onset = time.monotonic() - ago

    def take_onset(self) -> float:
        """When the turn that ends now began; the next speech starts a new turn."""
        onset, self._onset = self._onset, None
        return time.monotonic() if onset is None else onset

    def echo(self, heard: str, began: float) -> Echo | None:
        """Not None when the transcript repeats the voice and the speech began while it
        played or just after: the microphone heard the speaker. Such words must never count
        as the operator's. The operator may repeat the voice once it has been quiet."""
        got = words(heard)
        if len(got) < ECHO_WORDS:
            return None

        def over(sound: Sound) -> float:
            return sound.start + END_SECONDS if sound.end is None else sound.end

        near = [s for s in self._sounds if began <= over(s) + ECHO_AFTER]
        first = next((s for s in near if s.start - ECHO_EARLY <= began), None)
        if first is None:
            return None
        said = {word for sound in near for word in words(sound.text)}
        if sum(word in said for word in got) / len(got) < ECHO_SHARE:
            return None
        ended = first.end is not None and began > first.end
        return Echo(began - first.start, began - first.end if ended and first.end else None)

    async def _run(self) -> None:
        while self._queue:
            await self._quiet.wait()
            if not self._queue:
                break
            text, tab, reply = self._queue.popleft()
            epoch = self.epoch
            if tab:
                await self._focus(tab)
            if epoch != self.epoch:
                continue
            self._started.clear()
            self._ended.clear()
            self._playing, self.answering = True, reply
            self._line = text
            try:
                await self._speak(pronounced(text))
                await asyncio.wait_for(self._started.wait(), START_SECONDS)
                await asyncio.wait_for(self._ended.wait(), END_SECONDS)
            except TimeoutError:
                pass
            finally:
                self._playing = False

    def close(self) -> None:
        self._queue.clear()
        if self._task is not None:
            self._task.cancel()
