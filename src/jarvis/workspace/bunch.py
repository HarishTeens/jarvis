""" "Bunch of things" mode: Jarvis holds what the operator says, and answers and acts only
when they say that was all. The phrases are fixed rules, with no model."""

from __future__ import annotations

import re

from .muting import AROUND, NAMES

FILLERS = AROUND | {"and"}
# each needs the name, and must be the whole message
START = (
    "bunch of things",
    "a bunch of things",
    "bunch of things mode",
    "start bunch of things mode",
    "i have a bunch of things",
    "i've got a bunch of things",
    "i have got a bunch of things",
    "i have a few things",
    "listen to all of this",
)
# these end the mode as a whole message, with no name
END_ALONE = (
    "that's all",
    "thats all",
    "that is all",
    "that's all for now",
    "i'm done",
    "i am done",
)
# these end it with the name, also after more words in the same message
END_NAMED = (*END_ALONE, "that's it", "that is it", "done", "go ahead", "go", "over to you")
CANCEL = ("scrap that", "cancel that", "discard that", "never mind", "forget all that")


def _tokens(text: str) -> list[tuple[str, int]]:
    """The words that count, each with where it starts. Any form of the name is "jarvis"."""
    found = re.finditer(r"[a-z0-9']+", text.lower().replace("\u2019", "'"))
    return [("jarvis" if m[0] in NAMES else m[0], m.start()) for m in found if m[0] not in FILLERS]


def _whole(said: str, phrases: tuple[str, ...]) -> bool:
    return any(said in (f"jarvis {p}", f"{p} jarvis") for p in phrases)


def starts(text: str) -> bool:
    return _whole(" ".join(word for word, _ in _tokens(text)), START)


def cancels(text: str) -> bool:
    return _whole(" ".join(word for word, _ in _tokens(text)), CANCEL)


def ends(text: str) -> str | None:
    """None when the message does not end the mode. Else what it said before the words
    that end it, which is one more thing to do; empty when there is nothing."""
    tokens = _tokens(text)
    said = [word for word, _ in tokens]
    if " ".join(said) in END_ALONE:
        return ""
    for phrase in END_NAMED:
        parts = phrase.split()
        for wanted in (["jarvis", *parts], [*parts, "jarvis"]):
            if said[-len(wanted) :] == wanted:
                return text[: tokens[-len(wanted)][1]].rstrip(" ,;:-")
    return None
