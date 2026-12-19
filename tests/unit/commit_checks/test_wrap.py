"""Test how wrap-message breaks the lines of a trailer again, and keeps every other byte."""

import itertools
import time
from types import ModuleType
from unittest import mock

import pytest
from hypothesis import given
from hypothesis import strategies as st

# Words of a trailer, with the articles, possessives, pause words and punctuation
# that the rules of the breaks read, a code span, a quoted text and a token too long for a line.
WORDS = [
    "the",
    "a",
    "an",
    "its",
    "their",
    "whose",
    "A",
    "her",
    "parser",
    "lost",
    "line",
    "file",
    "hook",
    "message",
    "test",
    "run",
    "check",
    "and",
    "which",
    "of",
    "in",
    "with",
    "before",
    "end,",
    "here;",
    "this:",
    "done.",
    "(see",
    "`git commit -F -`",
    '"HOME: command not found"',
    "`x`",
    "https://github.com/BMTLab/commit-checks/actions/runs/48160740257/job/123456789",
]
PLAIN_WORDS = ["parser", "lost", "line", "file", "hook", "message", "and", "of", "end,", "done."]
KEYS = ["Why:", "Changed:", "Verified:", "See:"]
VALUES = st.lists(st.sampled_from(WORDS), min_size=1, max_size=40).map(" ".join)
# The indents that git reads at the start of a continued line, each as one space.
INDENTS = st.sampled_from(["  ", "    ", "        ", "\t", "  \t"])


def as_written(key: str, value: str, width: int, indent: str = "  ") -> list[str]:
    """Break a value the way a session may write it: at each space past a width, at any word.

    Parameters
    ----------
    key
        The key of the trailer, with its colon.
    value
        The words of the trailer.
    width
        The width at which the session breaks, at the next space.
    indent
        The indent of each continued line.

    Returns
    -------
    list[str]
        The line of the key and its continued lines.
    """
    lines = [key]

    for word in value.split(" "):
        if len(lines[-1]) + 1 + len(word) > width and lines[-1].strip() != key:
            lines.append(f"{indent}{word}")
        else:
            lines[-1] = f"{lines[-1]} {word}"

    return lines


def as_one_line(lines: list[str]) -> str:
    """Read a trailer as one line, as git unfolds it: each break and its indent as one space.

    Parameters
    ----------
    lines
        The lines of a trailer.

    Returns
    -------
    str
        The trailer as one line.
    """
    return lines[0] + "".join(" " + line.lstrip(" \t") for line in lines[1:])


@given(
    key=st.sampled_from(KEYS),
    value=VALUES,
    width=st.integers(min_value=20, max_value=200),
    indent=INDENTS,
)
def test_wrap_trailer_should_keep_the_text_when_it_breaks_the_lines_again(
    commit_checks: ModuleType, key: str, value: str, width: int, indent: str
) -> None:
    """Check that the trailer read as one line is equal, byte for byte, before and after."""
    # Arrange
    lines = as_written(key, value, width, indent)

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert as_one_line(new_lines) == as_one_line(lines)


@given(
    key=st.sampled_from(KEYS),
    value=VALUES,
    width=st.integers(min_value=20, max_value=200),
    indent=INDENTS,
)
def test_wrap_trailer_should_change_nothing_when_it_runs_a_second_time(
    commit_checks: ModuleType, key: str, value: str, width: int, indent: str
) -> None:
    """Check that a second run leaves the lines of the first as they are."""
    # Arrange
    lines = commit_checks.wrap_trailer(as_written(key, value, width, indent))

    # Act
    second = (
        commit_checks.wrap_trailer(lines) if commit_checks.breaks_a_line_rule(lines) else lines
    )

    # Assert
    assert second == lines


@given(key=st.sampled_from(KEYS), value=VALUES)
def test_wrap_trailer_should_end_no_line_with_an_article_when_another_word_follows(
    commit_checks: ModuleType, key: str, value: str
) -> None:
    """Check that the test of line-ends passes each line but the last, which ends the text."""
    # Arrange
    lines = [f"{key} {value}"]

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert not any(commit_checks.LINE_END_WORD_PATTERN.search(line) for line in new_lines[:-1])


@given(
    key=st.sampled_from(KEYS),
    value=st.lists(st.sampled_from(PLAIN_WORDS), min_size=1, max_size=60).map(" ".join),
)
def test_wrap_trailer_should_keep_each_line_within_the_limit_when_its_words_are_short(
    commit_checks: ModuleType, key: str, value: str
) -> None:
    """Check that no line runs past 72 characters where short words leave a break to take."""
    # Arrange
    lines = [f"{key} {value}"]

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert all(len(line) <= commit_checks.LINE_LENGTH_LIMIT for line in new_lines)


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (
            [
                (
                    "Why: the parser of the configuration lost the last line of a file when the"
                    " file ended without a newline, so a key at the end went missing."
                )
            ],
            [
                "Why: the parser of the configuration lost the last line of a file",
                "  when the file ended without a newline,",
                "  so a key at the end went missing.",
            ],
        ),
        (
            [
                (
                    "See: the details of the run stand in"
                    " https://github.com/BMTLab/commit-checks/actions/runs/48160740257/job/123456789"
                    " and in the log."
                )
            ],
            [
                "See: the details of the run stand in",
                "  https://github.com/BMTLab/commit-checks/actions/runs/48160740257/job/123456789",
                "  and in the log.",
            ],
        ),
        (
            ["Why: a reason that ends a line with the", "  noun on the next one."],
            ["Why: a reason that ends a line with the noun on the next one."],
        ),
        (
            ["Why: a line that a tab", "\tgoes on, which git reads too."],
            ["Why: a line that a tab goes on, which git reads too."],
        ),
        (
            ["Why: and it fails when the", "        file ended with a CR."],
            ["Why: and it fails when the file ended with a CR."],
        ),
    ],
)
def test_wrap_trailer_should_lay_out_the_lines_as_git_unfolds_them_when_a_line_breaks_a_rule(
    commit_checks: ModuleType, lines: list[str], expected: list[str]
) -> None:
    """Check a break at two pauses, a URL alone, a join, and an indent of tabs or spaces."""
    # Arrange: the lines of the case.

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert new_lines == expected


@pytest.mark.parametrize(
    "expected",
    [
        pytest.param(
            [
                "Why: the old hook read the message alone,",
                "  so a fault in the index of the second worktree passed without a word.",
            ],
            id="a-comma-before-a-preposition",
        ),
        pytest.param(
            [
                "Why: the new check reads the index,",
                "  and it names each file that the commit leaves out of the tree.",
            ],
            id="a-comma-before-a-relative-pronoun",
        ),
        pytest.param(
            [
                "Verified: make check on this tree, 3995 tests;",
                "  the old and the new program gave the same codes.",
            ],
            id="a-semicolon-before-a-comma",
        ),
        pytest.param(
            [
                "Why: the hook loses a line",
                "  when the parser of the message stops at the end of the first block.",
            ],
            id="a-conjunction-before-a-preposition",
        ),
        pytest.param(
            [
                "Why: the old script of the hook reads its settings from the folder",
                "  in which the run of the checks starts.",
            ],
            id="a-preposition-before-its-relative-pronoun",
        ),
        pytest.param(
            [
                "Why: the hook reads the message.",
                "  It then fails the commit for a line",
                "  that ends with an article of the text.",
            ],
            id="the-end-of-a-sentence-before-fewer-lines",
        ),
        pytest.param(
            [
                "See: D56 of docs/DECISIONS.md, F152 of docs/FINDINGS.md,",
                "  M72 of docs/MEASUREMENTS.md",
            ],
            id="the-later-of-two-equal-pauses",
        ),
        pytest.param(
            [
                "Verified: make check passes.",
                "  git reads each trailer.",
                "  The old script fails the two new tests of the wrap.",
            ],
            id="the-end-of-each-sentence",
        ),
    ],
)
def test_wrap_trailer_should_break_at_the_stronger_pause_when_a_weaker_one_gives_evener_lines(
    commit_checks: ModuleType, expected: list[str]
) -> None:
    """Check the order: a sentence, a clause, a comma, a conjunction, then a preposition."""
    # Arrange
    lines = [as_one_line(expected)]

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert new_lines == expected


@pytest.mark.parametrize(
    "token",
    ["...", "e.g.", "(e.g.", "E.g.", "i.e.", "vs.", "PATH...", "`.`", "!", "println!", "%G?"],
)
def test_wrap_trailer_should_end_no_line_after_a_dot_when_it_ends_no_sentence(
    commit_checks: ModuleType, token: str
) -> None:
    """Check that an ellipsis, an abbreviation, a lone sign and a name end no sentence."""
    # Arrange
    lines = [f"Why: the run {token} of the old script lost a line, and the hook passed it anyway."]

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert new_lines == [
        f"Why: the run {token} of the old script lost a line,",
        "  and the hook passed it anyway.",
    ]


@given(
    key=st.sampled_from(KEYS),
    value=st.lists(st.sampled_from(WORDS), min_size=1, max_size=9).map(" ".join),
)
def test_wrap_trailer_should_take_the_best_of_all_layouts_when_a_trailer_is_short(
    commit_checks: ModuleType, key: str, value: str
) -> None:
    """Check the choice of best_breaks against a walk through every layout of a few tokens."""
    # Arrange
    limit = 30
    parts = commit_checks.split_tokens(f"{key} {value}")
    kinds = {place: commit_checks.break_kind(parts, place) for place in range(1, len(parts))}
    free = [place for place, kind in kinds.items() if kind is not None]

    def cost(breaks: tuple[int, ...]) -> tuple[int, ...]:
        """Count the faults of a layout, the worst kind first.

        Parameters
        ----------
        breaks
            The place of the first token of each line after the first.

        Returns
        -------
        tuple[int, ...]
            The sentences that end inside a line, the characters past the limit,
            and the breaks of each kind, from the worst to the best.
        """
        starts = [0, *breaks]
        ends = [*breaks, len(parts)]
        widths = [
            commit_checks.line_width(parts, start, end)
            for start, end in zip(starts, ends, strict=True)
        ]
        ended = [kinds[place] for place in breaks]

        return (
            list(kinds.values()).count("sentence") - ended.count("sentence"),
            sum(max(0, width - limit) for width in widths),
            *(
                ended.count(kind)
                for kind in ("plain", "preposition", "conjunction", "comma", "clause")
            ),
        )

    # Act
    with mock.patch.object(commit_checks, "LINE_LENGTH_LIMIT", limit):
        breaks = tuple(commit_checks.best_breaks(parts))

    # Assert
    layouts = itertools.chain.from_iterable(
        itertools.combinations(free, size) for size in range(len(free) + 1)
    )
    assert cost(breaks) == min(map(cost, layouts))


# Regression: wrap-message broke a trailer again whose long line held a URL,
# though line-length passes such a line, so a trailer that kept every rule changed.
def test_breaks_a_line_rule_should_pass_a_long_line_when_it_holds_a_url(
    commit_checks: ModuleType,
) -> None:
    """Check that a trailer passes where line-length and line-ends pass it."""
    # Arrange
    lines = [
        "See: the run of CI, as https://github.com/BMTLab/commit-checks/actions/runs/48160740257",
        "  shows it.",
    ]

    # Act
    result = commit_checks.breaks_a_line_rule(lines)

    # Assert
    assert result is False


# Regression: best_breaks cost the cube of the tokens, so a trailer of 1000 words took 8 s.
def test_wrap_trailer_should_break_a_trailer_of_a_thousand_words_within_seconds(
    commit_checks: ModuleType,
) -> None:
    """Check that the cost grows about as the tokens do, not as their cube."""
    # Arrange
    lines = ["Why: " + " ".join(["word"] * 1000)]

    # Act
    start = time.perf_counter()
    new_lines = commit_checks.wrap_trailer(lines)
    elapsed = time.perf_counter() - start

    # Assert
    assert elapsed < 3
    assert as_one_line(new_lines) == lines[0]


# Regression: a span of 70 characters or less stayed whole after the key or an article,
# where no break may stand, so a line of 75 or 79 came out, which line-length refuses.
@pytest.mark.parametrize("lead", ["Verified:", "Why: it ran the"])
def test_wrap_trailer_should_break_a_span_inside_when_no_break_may_stand_before_it(
    commit_checks: ModuleType, lead: str
) -> None:
    """Check that a span that cannot stand whole on a line breaks at its own spaces."""
    # Arrange
    span = "`" + " ".join(["word"] * 13) + "xyz`"
    lines = [f"{lead} {span} passes."]

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert len(span) == 69
    assert all(len(line) <= commit_checks.LINE_LENGTH_LIMIT for line in new_lines)
    assert as_one_line(new_lines) == lines[0]


def test_wrap_trailer_should_keep_a_code_span_on_one_line_when_it_fits(
    commit_checks: ModuleType,
) -> None:
    """Check that git log --grep still finds a command that a trailer names in a code span."""
    # Arrange
    span = "`git commit -F - <<'EOF' && git check-message`"
    lines = [f"Verified: the hook passes the message, and the test runs {span} with it, here."]

    # Act
    new_lines = commit_checks.wrap_trailer(lines)

    # Assert
    assert any(span in line for line in new_lines)


def test_wrap_text_should_change_only_the_trailers_that_break_a_rule(
    commit_checks: ModuleType,
) -> None:
    """Check that the subject, the body, a good trailer, comments and the diff keep their bytes."""
    # Arrange
    long_subject = "Fix " + "x" * 80
    long_trailer = "Why: " + " ".join(["word"] * 20)
    text = "\n".join(
        [
            long_subject,
            "",
            "A body of prose " + "y" * 80,
            "",
            long_trailer,
            "Verified: make check.",
            "# a comment line of the editor " + "z" * 60,
            "# ------------------------ >8 ------------------------",
            "+ a line of the diff " + "w" * 80,
            "",
        ]
    )
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text, wrapped = commit_checks.wrap_text(text, comments, ["why", "verified"])

    # Assert
    old_lines, new_lines = text.split("\n"), new_text.split("\n")
    assert wrapped == ["Why"]
    assert new_lines[:4] == old_lines[:4]
    assert new_lines[-5:] == old_lines[-5:]
    assert as_one_line(new_lines[4:-5]) == long_trailer


def test_wrap_text_should_keep_a_line_of_an_author_when_it_runs_past_the_limit(
    commit_checks: ModuleType,
) -> None:
    """Check that a value ending with an address, as Co-Authored-By, keeps its one line."""
    # Arrange
    author = "Co-Authored-By: A Very Long Name Of A Coauthor <a.very.long.address@example.com>"
    text = f"Fix the parser\n\nWhy: a reason.\n{author}\n"
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text, wrapped = commit_checks.wrap_text(text, comments, ["why", "co-authored-by"])

    # Assert
    assert len(author) > commit_checks.LINE_LENGTH_LIMIT
    assert (new_text, wrapped) == (text, [])


def test_wrap_text_should_change_nothing_when_git_parses_no_trailer(
    commit_checks: ModuleType,
) -> None:
    """Check that a line that git takes for no trailer keeps its bytes, however long."""
    # Arrange
    text = "Fix the parser\n\nWhy: " + " ".join(["word"] * 20) + "\n"
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text, wrapped = commit_checks.wrap_text(text, comments, [])

    # Assert
    assert (new_text, wrapped) == (text, [])
