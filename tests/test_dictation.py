import pytest

from jarvis.workspace.dictation import numbers, written


@pytest.mark.parametrize(
    "heard, text",
    [
        # large numbers, said the ways people say them
        ("twenty five twenty", "2520"),
        ("Twenty-five twenty.", "2520."),
        ("two five two zero", "2520"),
        ("two five two oh", "2520"),
        ("two thousand five hundred and twenty", "2520"),
        ("two thousand five hundred twenty", "2520"),
        ("twenty five hundred and twenty", "2520"),
        ("twenty four sixty eight", "2468"),
        ("nineteen oh five", "1905"),
        ("twenty twenty six", "2026"),
        ("five twenty", "520"),
        ("one hundred and five", "105"),
        ("a hundred tests", "100 tests"),
        ("three lakh twenty thousand", "320000"),
        ("five hundred six hundred", "500 600"),
        # small ones
        ("run two tests", "run 2 tests"),
        ("zero errors and twelve warnings", "0 errors and 12 warnings"),
        ("five and six", "5 and 6"),
        ("options two, three, or four", "options 2, 3, or 4"),
        ("version two point five", "version 2.5"),
        ("ticket number one", "ticket number 1"),
        # not numbers to write as digits
        ("delete the other one", "delete the other one"),
        ("no one did it one by one", "no one did it one by one"),
        ("Which one?", "Which one?"),
        ("on the twenty first", "on the twenty first"),
        ("the first and second", "the first and second"),
        ("Oh, thousands of them, thanks a million", "Oh, thousands of them, thanks a million"),
        ("someone often", "someone often"),
        ("2520 stays and 2,520 too", "2520 stays and 2,520 too"),
    ],
)
def test_numbers_are_written_as_digits(heard, text):
    assert numbers(heard) == text


@pytest.mark.parametrize(
    "heard, text",
    [
        ("feat slash voice dash workspace", "feat/voice-workspace"),
        ("src slash jarvis slash workspace", "src/jarvis/workspace"),
        ("Feat, slash, voice.", "Feat/voice."),
        ("Slash compact", "/compact"),
        ("yes and slash or no", "yes and/or no"),
        ("run slash compact", "run /compact"),
        ("git push dash dash force", "git push --force"),
        ("ls dash la", "ls -la"),
        ("a slash command and the dash", "a slash command and the dash"),
        ("check the dashboard, it slashes costs", "check the dashboard, it slashes costs"),
        # tickets
        ("WC dash 2520", "WC-2520"),
        ("WC dash twenty five twenty", "WC-2520"),
        ("open WC Dash two five two zero.", "open WC-2520."),
        ("There are 2,520 rows.", "There are 2520 rows."),
        ("1,234,567 and 1,5 and 12,34", "1234567 and 1,5 and 12,34"),
        ("CVE-2024-1234 on 2026-11-30", "CVE-2024-1234 on 2026-11-30"),
        ("between 2,500 and 20", "between 2500 and 20"),
    ],
)
def test_slash_and_dash_are_written_as_signs(heard, text):
    assert written(heard) == text


@pytest.mark.parametrize(
    "heard",
    [
        "WC 2520",
        "wc 2520",
        "W C 2520",
        "W.C. 2520",
        "WC-2,520",
        "wc dash two thousand five hundred twenty",
        "WC twenty five twenty",
        "WC-25-20",
        "WC-2-520",
        "WC, dash, 25 20",
    ],
)
def test_a_prefix_of_the_operators_makes_a_ticket_with_no_dash_said(heard):
    assert written(heard, ["WC", "Zylqor"]) == "WC-2520"


def test_with_no_such_prefix_nothing_is_made_into_a_ticket():
    assert written("WC 2520 and PR 12") == "WC 2520 and PR 12"
    assert written("WC 5 times and the wcx 2520", ["WC"]) == "WC 5 times and the wcx 2520"
    assert written("WC-2520 10 times", ["WC"]) == "WC-2520 10 times"


@pytest.mark.parametrize("said", ["yes", "no", "No, don't push.", "Stop.", "Yes, delete it."])
def test_what_decides_an_instruction_is_never_touched(said):
    assert written(said, ["WC"]) == said
