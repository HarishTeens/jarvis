"""The operator's own words for speech recognition: names that are said in this work and
heard wrong. Each word goes into the list that Whisper is given as a hint. Hints do not
always do it, and Whisper cannot be trained on a few takes, so a word can also have
corrections the operator approved: "when this is heard, write the word".

A correction rewrites what the operator said, so it can never take or touch a word that
turns an instruction around, such as "not" or "yes"."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TypedDict

from loguru import logger

from ..calibration import VOCABULARY, words
from .hub import HubError

WORDS = 60
WORD_CHARS = 40
LIST_CHARS = 600  # of the operator's words in the hint: Whisper reads only so much of it
CORRECTIONS = 12  # for each word
SPOKEN = 4  # words in a word or a correction: a name, not a sentence


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


# these decide what an instruction means: no correction contains one
DECIDING = _set(
    "yes yeah yep no nope not don't dont never stop cancel okay ok confirm approve deny"
)
# a correction made of these alone would take them out of any sentence
COMMANDS = _set("delete remove push commit merge send run open close start do go all now wait undo")
# everyday words: a correction made of them may change speech that means them
EVERYDAY = _set(
    "a an and are as at be but by can for from get has have he her his i if in is it its "
    "just like make me my new of on one or our out she so some that the their them then "
    "there they this to up us was we were what when which who will with would you your "
    "cloud code coat clod call cold could good file files list line test tests time work "
    "session sessions note notes tab tabs voice word words see say said"
)


class Entry(TypedDict):
    word: str
    heard: list[str]  # what is rewritten to the word


def spoken(text: str) -> str:
    """Text as corrections compare it: its words, with no case and no punctuation."""
    return " ".join(words(text.replace("\u2019", "'").replace("-", " ")))


def risky(heard: str) -> bool:
    """True when a correction could change speech that meant what it says."""
    return all(word in EVERYDAY or word in COMMANDS for word in spoken(heard).split())


def refusal(heard: str, word: str) -> str:
    """Why this can not be a correction of the word; empty when it can."""
    parts = spoken(heard).split()
    if not parts or len("".join(parts)) < 3:
        return "it is too short"
    if len(parts) > SPOKEN:
        return f"it is longer than {SPOKEN} words"
    if DECIDING & set(parts):
        return "it has a word like yes, no, not or stop, which must stay as you said it"
    if set(parts) <= COMMANDS:
        return "it is a command word"
    if " ".join(parts) == spoken(word):
        return "it is the word itself"
    return ""


class Vocabulary:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self.entries: list[Entry] = self._load()

    def _load(self) -> list[Entry]:
        if self._path is None:
            return []
        try:
            held = json.loads(self._path.read_text(encoding="utf-8"))
            return [Entry(word=str(e["word"]), heard=[str(h) for h in e["heard"]]) for e in held]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError) as error:
            logger.warning("workspace: your words were not read: {}", type(error).__name__)
            return []

    def _keep(self, entries: list[Entry]) -> None:
        if self._path is not None:
            part = self._path.with_suffix(".part")
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                part.touch(mode=0o600)
                part.write_text(json.dumps(entries), encoding="utf-8")
                part.replace(self._path)
            except OSError as error:
                raise HubError(f"Your words were not saved: {type(error).__name__}.") from None
        self.entries = entries

    def check(self, word: str) -> str:
        """The word as it is kept. Raises when it cannot be one."""
        word = " ".join(word.split())
        if not spoken(word) or len(word) > WORD_CHARS or len(word.split()) > SPOKEN:
            raise HubError(f"A word is 1 to {SPOKEN} words, at most {WORD_CHARS} characters.")
        if re.search(r'[<>"\n]', word):
            raise HubError('A word has no <, > or ".')
        return word

    def save(self, word: str, heard: list[str]) -> None:
        """Adds a word, or replaces it and its corrections."""
        word = self.check(word)
        key = spoken(word)
        others = [e for e in self.entries if spoken(e["word"]) != key]
        corrections = list(dict.fromkeys(spoken(h) for h in heard if spoken(h)))
        if len(corrections) > CORRECTIONS:
            raise HubError(f"A word takes at most {CORRECTIONS} corrections.")
        for each in corrections:
            if reason := refusal(each, word):
                raise HubError(f'"{each}" cannot be a correction: {reason}.')
            for other in others:
                if each in other["heard"] or each == spoken(other["word"]):
                    raise HubError(f'"{each}" already belongs to {other["word"]}.')
        for other in others:
            if key in other["heard"]:
                raise HubError(f'"{word}" is now corrected to {other["word"]}. Remove that first.')
        entries = [*others, Entry(word=word, heard=corrections)]
        if len(entries) > WORDS or len(", ".join(e["word"] for e in entries)) > LIST_CHARS:
            raise HubError("The list is full. Remove a word first.")
        self._keep(entries)

    def remove(self, word: str) -> None:
        self._keep([e for e in self.entries if spoken(e["word"]) != spoken(word)])

    def hint(self, extra: str = "") -> str:
        """The list Whisper is given: the project's words, then the operator's. Their words
        come last, since Whisper keeps the end of a long hint."""
        own = [e["word"] for e in self.entries]
        if extra and spoken(extra) not in map(spoken, own):
            own.append(extra)
        if not own:
            return VOCABULARY
        return f"{VOCABULARY.rstrip('.')}, {', '.join(own)}."

    def correct(self, text: str) -> tuple[str, int]:
        """The text with the approved corrections, and how many were made. Whole words
        only, and what one correction writes is not changed by another."""
        wanted = {h: e["word"] for e in self.entries for h in e["heard"]}
        if not wanted:
            return text, 0
        longest = sorted(wanted, key=len, reverse=True)

        def pattern(heard: str) -> str:
            apostrophe = "['\u2019]"
            return r"[\s\-]+".join(re.escape(w).replace("'", apostrophe) for w in heard.split())

        any_of = "|".join(f"({pattern(h)})" for h in longest)
        # not inside a word; of what an apostrophe can add, only a possessive may follow
        end = r"(?!\w|['\u2019](?!s(?!\w))\w)"
        found = re.compile(rf"(?<![\w'\u2019])(?:{any_of}){end}", re.IGNORECASE)
        return found.subn(lambda m: wanted[longest[(m.lastindex or 1) - 1]], text)
