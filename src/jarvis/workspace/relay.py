"""What keeps a message that the agent writes for a session close to what the operator
said. The agent rewrites speech into a clear request, so the server can no longer promise
the operator's own words. These rules hold whatever the model does:

- it cannot bring in a step that is hard to undo, such as a push or a delete, that the
  operator did not say or agree to;
- a limit they set on such a step, such as "do not push", cannot be left out;
- when they said not to do something, the message cannot drop every "not".

They compare words. They cannot tell whether the rest of a message means what was meant."""

from __future__ import annotations

import re
from collections.abc import Iterable

# the steps that are hard to undo, each with the forms of its verb
STEPS = {
    "push": r"push(?:es|ed|ing)?",
    "commit": r"commit(?:s|ted|ting)?",
    "merge": r"merg(?:e|es|ed|ing)",
    "rebase": r"rebas(?:e|es|ed|ing)",
    "delete": r"delet(?:e|es|ed|ing|ion)",
    "remove": r"remov(?:e|es|ed|ing|al)",
    "drop": r"drop(?:s|ped|ping)?",
    "wipe": r"wip(?:e|es|ed|ing)",
    "discard": r"discard(?:s|ed|ing)?",
    "revert": r"revert(?:s|ed|ing)?",
    "reset": r"reset(?:s|ting)?",
    "overwrite": r"over(?:write|writes|wrote|written|writing)",
    "force": r"forc(?:e|es|ed|ing)",
    "deploy": r"deploy(?:s|ed|ing|ment)?",
    "publish": r"publish(?:es|ed|ing)?",
    "release": r"releas(?:e|es|ed|ing)",
    "approve": r"approv(?:e|es|ed|ing|al)",
    "uninstall": r"uninstall(?:s|ed|ing)?",
}
# how speech recognition writes a step. Only words that this work does not otherwise use:
# "comment" is not here, since it is often meant
MISHEARD = {"commit": r"comet(?:s|ed|ing)?|comit(?:s|ed|ing)?", "push": r"bush"}
NOT = r"(?:don['\u2019]?t|do not|never|without|not|no|nothing|avoid|skip|hold off(?: on)?)"
# "I don't know why" is not an instruction
FORBIDS = re.compile(
    r"\b(?:don['\u2019]?t|do not|never|without)\b"
    r"(?!\s+(?:know|think|remember|see|understand|get|need|mind|recall|have)\b)",
    re.IGNORECASE,
)
AGREES = re.compile(
    r"\W*(?:yes|yeah|yep|yup|sure|okay|ok|correct|right|confirm(?:ed)?|go ahead|go for it|do it|"
    r"please do|sounds good)\b",
    re.IGNORECASE,
)


def agrees(said: str) -> bool:
    """True when an answer begins as a yes does."""
    return bool(AGREES.match(said))


def _says(step: str, text: str) -> bool:
    return bool(re.search(rf"\b{STEPS[step]}\b", text, re.IGNORECASE))


def _forbidden(step: str, text: str) -> bool:
    """True when the text says not to take the step: a "not" with at most a few words
    between it and the step, in the same clause."""
    pattern = rf"\b{NOT}\b(?:[ \t]+[\w'\u2019-]+){{0,3}}?[ \t]+{STEPS[step]}\b"
    return bool(re.search(pattern, text, re.IGNORECASE))


def _meant(said: str) -> str:
    """What the operator said, with the mishearings of a step read as the step."""
    for step, heard in MISHEARD.items():
        said = re.sub(rf"\b(?:{heard})\b", step, said, flags=re.IGNORECASE)
    return said


def problem(message: str, said: Iterable[str], agreed_to: Iterable[str] = ()) -> str:
    """Why the message may not be sent; empty when it may. `said` is what the operator
    said in the messages being sent on, `agreed_to` the questions they said yes to."""
    theirs = _meant("\n".join(said))
    # run together words count too: "commitandpush"
    allowed = "\n".join([theirs, *agreed_to])
    for step in STEPS:
        if _says(step, message) and not _says(step, allowed) and step not in allowed.lower():
            return (
                f'The message has "{step}", which the operator did not say. If they did not '
                "ask for it, leave it out. If you think speech recognition got their word "
                f'wrong, ask them with the word in it, such as "Did you mean {step}?", and '
                "send with both message ids after they say yes. Never say the same thing "
                "in other words to get it through."
            )
        if _forbidden(step, theirs) and not _forbidden(step, message):
            return (
                f'The operator said not to {step}. Say "do not {step}" in the message, in '
                "so many words."
            )
    if FORBIDS.search(theirs) and not re.search(rf"\b{NOT}\b", message, re.IGNORECASE):
        return "The operator said not to do something. Keep that limit in the message."
    return ""
