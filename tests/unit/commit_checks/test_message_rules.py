"""Test the rules of the lines of a message: mood, blank line, dashes and line ends."""

from types import ModuleType

import pytest

# The characters that the rule of dashes refuses, by their code points,
# so that none of them stands in this file.
REFUSED_CHARACTERS = [
    chr(code) for code in (0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x201E)
]
REFUSED_CHARACTERS += [chr(0xAB), chr(0xBB)]


@pytest.mark.parametrize(
    ("subject", "is_refused"),
    [
        ("Add the parser", False),
        ("Added the parser", True),
        ("Adds the parser", True),
        ("Adding the parser", True),
        ("Need a test", False),
        ("Bring the tests back", False),
        ("Focus the window", False),
        ("Process the queue", False),
        ("Alias the command", False),
        ("Embedded is no verb", True),
        ("Fix: the parser", False),
    ],
)
def test_mood_findings_should_refuse_a_subject_when_its_first_word_reads_as_no_imperative(
    commit_checks: ModuleType, subject: str, *, is_refused: bool
) -> None:
    """Check the endings -ed, -ing and -s, and the verbs whose own ending looks alike."""
    # Arrange
    lines = [(1, ""), (2, subject), (3, ""), (4, "Why: a reason.")]

    # Act
    findings = commit_checks.mood_findings(lines)

    # Assert
    assert bool(findings) is is_refused


@pytest.mark.parametrize(
    ("lines", "is_refused"),
    [
        ([(1, "Fix the parser"), (2, "Why: a reason.")], True),
        ([(1, "Fix the parser"), (2, ""), (3, "Why: a reason.")], False),
        ([(1, ""), (2, "Fix the parser"), (3, "Why: a reason.")], True),
        ([(1, "Fix the parser")], False),
        ([], False),
    ],
)
def test_blank_line_findings_should_refuse_a_body_when_it_follows_the_subject_at_once(
    commit_checks: ModuleType, lines: list[tuple[int, str]], *, is_refused: bool
) -> None:
    """Check that the subject is the first line of text, as git takes it after its cleanup."""
    # Arrange: the lines of the case.

    # Act
    findings = commit_checks.blank_line_findings(lines)

    # Assert
    assert bool(findings) is is_refused


@pytest.mark.parametrize("character", REFUSED_CHARACTERS)
def test_dash_findings_should_name_the_character_when_a_line_holds_one(
    commit_checks: ModuleType, character: str
) -> None:
    """Check each dash, curly quote and guillemet of the rule, and its name in the finding."""
    # Arrange
    lines = [(1, "Fix the parser"), (2, ""), (3, f"Why: a {character} b.")]

    # Act
    findings = commit_checks.dash_findings(lines)

    # Assert
    assert len(findings) == 1
    assert findings[0].startswith("line 3 holds the ")


@pytest.mark.parametrize(
    ("line", "word"),
    [
        ("Why: the parser lost the", "the"),
        ("Why: the parser lost The", "The"),
        ("Why: it lost a", "a"),
        ("Why: it lost an", "an"),
        ("Why: it lost its", "its"),
        ("  and whose", "whose"),
        ("Why: as in plan A", None),
        ("Why: we ask her", None),
        ("Why: the theme", None),
        ("the", None),
    ],
)
def test_line_end_findings_should_name_the_word_when_a_line_ends_with_an_article_or_possessive(
    commit_checks: ModuleType, line: str, word: str | None
) -> None:
    """Check the words of the rule, a capital A and her, which stay out, and a longer word."""
    # Arrange
    lines = [(1, line)]

    # Act
    findings = commit_checks.line_end_findings(lines)

    # Assert
    assert findings == ([f"line 1 ends with {word}: {line}"] if word else [])
