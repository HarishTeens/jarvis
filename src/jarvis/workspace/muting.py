""" "Jarvis, mute yourself" and "Jarvis, unmute yourself", told by fixed rules, with no model.
While muted, speech is still transcribed on this computer, only to hear the words that end
it; nothing else that is said goes anywhere."""

from __future__ import annotations

from ..calibration import words

NAMES = frozenset({"jarvis", "jervis", "travis", "jarvas", "jarves"})  # as Whisper writes it
AROUND = frozenset({"hey", "ok", "okay", "please", "now", "so", "uh", "um"})
# "yourself" is also written "itself", as for "Jarvis, mute itself"
SELVES = ("yourself", "itself", "your self", "you self", "himself", "herself", "self")
MUTE = ("mute", "go on mute", "stop listening", *(f"mute {self}" for self in SELVES))
UNMUTE = ("unmute yourself", "unmute", "un mute yourself", "un mute", "start listening", "wake up")
# how "unmute" is also heard; taken only while muted, when it can mean nothing else
MISHEARD = ("on mute yourself", "and mute yourself")


def asks_to_mute(text: str) -> bool:
    """True when the whole message is that request: the same words inside a longer one,
    such as a task about muting, are not."""
    said = [word for word in words(text) if word not in AROUND]
    if len(said) < 2:
        return False
    if said[0] in NAMES:
        return " ".join(said[1:]) in MUTE
    return said[-1] in NAMES and " ".join(said[:-1]) in MUTE


def asks_to_unmute(text: str, *, muted: bool) -> bool:
    """While muted the request counts anywhere in what was heard, since other talk can run
    into it. Else only a message that is nothing but the request."""
    said = [word for word in words(text) if word not in AROUND]
    phrases = UNMUTE + (MISHEARD if muted else ())
    heard = f" {' '.join('jarvis' if w in NAMES else w for w in said)} "
    wanted = [f" {a} " for p in phrases for a in (f"jarvis {p}", f"{p} jarvis")]
    if muted:
        return any(each in heard for each in wanted)
    return heard in wanted
