"""How spoken words are written: "slash" and "dash" as their signs, numbers as digits, and
tickets such as AB-2520. Plain rules, so the same words always give the same text, and no
model rewrites what the operator said. They apply to what the voice heard, not to what is
typed."""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterable

UNITS = dict(
    zip(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        ],
        range(20),
        strict=True,
    )
)
TENS = dict(
    zip(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"],
        range(20, 100, 10),
        strict=True,
    )
)
SCALES = {"thousand": 1000, "lakh": 100_000, "million": 1_000_000}
SCALES |= {"crore": 10_000_000, "billion": 1_000_000_000}
NUMBER = {*UNITS, *TENS, *SCALES, "hundred"}
ORDINALS = frozenset(
    [
        "first",
        "second",
        "third",
        "fourth",
        "fifth",
        "sixth",
        "seventh",
        "eighth",
        "ninth",
        "tenth",
        "eleventh",
        "twelfth",
        "thirteenth",
        "fourteenth",
        "fifteenth",
        "sixteenth",
        "seventeenth",
        "eighteenth",
        "nineteenth",
        "twentieth",
        "thirtieth",
        "hundredth",
        "thousandth",
    ]
)
# "one" is mostly not a count ("the other one"): it is a digit only after one of these
BEFORE_ONE = frozenset(
    [
        "number",
        "version",
        "ticket",
        "step",
        "phase",
        "part",
        "option",
        "page",
        "line",
        "chapter",
        "level",
        "port",
        "sprint",
        "milestone",
        "release",
        "dash",
        "slash",
        "point",
    ]
)
SIGNS = {"slash": "/", "dash": "-"}
# before "slash" or "dash", these show that the word itself is meant
ARTICLES = frozenset(["a", "an", "the", "this", "that", "each", "every", "no"])
# after one of these, a slash starts a command or a path: "run /compact"
STARTS = frozenset(
    [
        "run",
        "type",
        "use",
        "do",
        "send",
        "execute",
        "command",
        "enter",
        "call",
        "try",
        "with",
        "then",
        "at",
        "to",
        "in",
    ]
)

WORD = re.compile(r"[A-Za-z']+")


def _begins_hundreds(words: list[str], at: int) -> bool:
    """True when the number that starts here is a count of hundreds."""
    after = at + 1
    if words[at] in TENS and after < len(words) and 1 <= UNITS.get(words[after], 0) <= 9:
        after += 1
    return after < len(words) and words[after] == "hundred"


def _cardinal(words: list[str], at: int) -> tuple[int, int]:
    """The longest number that starts at `at` and reads as one, and the place after it."""
    total = current = 0
    last = ""  # unit, tens, hundred or scale
    start = at
    while at < len(words):
        word = words[at]
        if word == "and":
            follows = at + 1 < len(words) and words[at + 1] in {*UNITS, *TENS}
            if last not in ("hundred", "scale") or not follows:
                break
        elif word in ("zero", "oh"):
            if at > start:
                break
            return 0, at + 1
        elif (word in UNITS or word in TENS) and last == "hundred" and _begins_hundreds(words, at):
            break  # "five hundred six hundred" is two numbers
        elif word in UNITS or word in TENS:
            value = UNITS.get(word, TENS.get(word, 0))
            after_tens = last == "tens" and 1 <= value <= 9
            if last in ("unit", "tens") and not after_tens:
                break
            current += value
            last = "tens" if word in TENS else "unit"
        elif word == "hundred":
            if last not in ("unit", "tens") or current >= 100:
                break
            current *= 100
            last = "hundred"
        elif word in SCALES:
            if not current:
                break
            total += current * SCALES[word]
            current, last = 0, "scale"
        else:
            break
        at += 1
    return total + current, at


def _digits(words: list[str]) -> str:
    """A run of number words as digits. Numbers said one after another make one: "twenty
    five twenty" and "two five two oh" are 2520. A number with hundred or thousand in it
    stands by itself."""
    groups: list[tuple[str, bool]] = []  # the digits, and whether a scale word is in them
    at = 0
    while at < len(words):
        value, end = _cardinal(words, at)
        if end == at:  # a word that begins no number
            groups.append((words[at], True))
            end = at + 1
        else:
            scaled = any(w == "hundred" or w in SCALES for w in words[at:end])
            groups.append((str(value), scaled))
        at = end
    out = groups[0][0]
    for (_, before), (text, scaled) in itertools.pairwise(groups):
        out += f" {text}" if before or scaled else text
    return out


def numbers(text: str) -> str:
    """Number words as digits. Punctuation ends a number, and ordinals stay words."""
    found = list(WORD.finditer(text))
    lower = [m.group().lower() for m in found]

    def joined(i: int) -> bool:
        return bool(re.fullmatch(r"[ \t]+|-", text[found[i - 1].end() : found[i].start()]))

    pieces: list[tuple[int, int, str]] = []
    i = 0
    while i < len(found):
        word = lower[i]
        article = word == "a" and i + 1 < len(found) and lower[i + 1] in ("hundred", "thousand")
        if word not in UNITS and word not in TENS and not (article and joined(i + 1)):
            i += 1
            continue
        run = ["one" if article else word]
        end = i + 1
        while end < len(found) and joined(end):
            following = lower[end]
            more = end + 1 < len(found) and joined(end + 1) and lower[end + 1] in {*UNITS, *TENS}
            if following in NUMBER or following == "oh" or (following == "and" and more):
                run.append(following)
                end += 1
            else:
                break
        if end < len(found) and joined(end) and lower[end] in ORDINALS:
            i = end + 1
            continue
        before = lower[i - 1] if i else ""
        if run == ["one"] and before not in BEFORE_ONE:
            i = end
            continue
        pieces.append((found[i].start(), found[end - 1].end(), _digits(run)))
        i = end
    for start, stop, digits in reversed(pieces):
        text = text[:start] + digits + text[stop:]
    # "2 point 5" is a decimal number
    return re.sub(r"\b(\d+) point (\d+)\b", r"\1.\2", text, flags=re.IGNORECASE)


def signs(text: str) -> str:
    """ "slash" and "dash" as / and -, joined to the words beside them. "dash dash force" is
    --force, and a dash before one or two letters is a flag: "ls -la". The word stays after
    an article, and in "slash command"."""
    token = re.compile(r"\b(?:slash|dash)\b", re.IGNORECASE)
    kept: list[tuple[int, int]] = []
    for match in token.finditer(text):
        before = re.findall(r"([A-Za-z']+)[ \t]+$", text[: match.start()])
        after = text[match.end() :]
        meant_as_word = (before and before[0].lower() in ARTICLES) or re.match(
            r"[ \t]+commands?\b", after, re.IGNORECASE
        )
        if not meant_as_word:
            kept.append(match.span())
    # signs said one after another are one cluster: "dash dash"
    clusters: list[tuple[int, int, str]] = []
    for start, end in kept:
        sign = SIGNS[text[start:end].lower()]
        if clusters and re.fullmatch(r"[ \t,]*", text[clusters[-1][1] : start]):
            first, _, held = clusters[-1]
            clusters[-1] = (first, end, held + sign)
        else:
            clusters.append((start, end, sign))
    for start, end, cluster in reversed(clusters):
        # the commas a pause gives go with the spaces around the sign
        left, right = text[:start].rstrip(" \t,"), text[end:].lstrip(" \t,")
        previous = re.findall(r"[A-Za-z']+$", left)
        following = re.match(r"[A-Za-z]+", right)
        flag = cluster == "--" or (
            cluster == "-"
            and following is not None
            and len(following.group()) <= 2
            and not re.search(r"\d$", left)
        )
        command = cluster == "/" and previous and previous[0].lower() in STARTS
        if flag or command:
            left = f"{left} " if left else ""
        if re.match(r"[.!?;:]", right) or not right:
            right = text[end:].lstrip(" \t")
        text = left + cluster + right
    return text


def tickets(text: str, prefixes: Iterable[str]) -> str:
    """A known ticket prefix and its number as AB-2520, also when the dash was not said,
    the letters came apart or the number was heard in parts. Other letters are left as they
    are: in CVE-2024-1234 both numbers matter."""
    for prefix in prefixes:
        letters = r"[ .]*".join(prefix)
        # one number, or parts with dashes: "25-20", "2-520"; two pairs with a space: "25 20"
        number = r"(\d{2}[ \t]\d{2}|\d+(?:-\d+)+|\d{2,})"
        text = re.sub(
            rf"\b{letters}\.?(?:[ \t]*-[ \t]*|[ \t]+){number}\b",
            lambda m, p=prefix: f"{p}-{re.sub(r'[ \t-]', '', m[1])}",
            text,
            flags=re.IGNORECASE,
        )
    return text


def ungrouped(text: str) -> str:
    """2,520 as 2520: the commas Whisper puts into large numbers."""
    return re.sub(r"(?<![\d,.])\d{1,3}(?:,\d{3})+(?![\d,])", lambda m: m[0].replace(",", ""), text)


def written(text: str, words: Iterable[str] = ()) -> str:
    """What was heard, as the operator wants it written. A word of theirs that is 2 to 6
    capital letters is a ticket prefix."""
    prefixes = [w for w in words if re.fullmatch(r"[A-Z]{2,6}", w)]
    return tickets(signs(ungrouped(numbers(text))), prefixes)
