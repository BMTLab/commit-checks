"""Test how add-session-trailer adds the Session trailer, and keeps every other byte."""

from types import ModuleType

import pytest
from hypothesis import given
from hypothesis import strategies as st

SESSION_ID = "6a3cc73a-b5d0-468d-b6a3-bd8e4847ba6a"
OTHER_SESSION_ID = "0b238743-681a-4129-8c6d-1216dd29416e"
SESSION_LINE = f"Session: {SESSION_ID}"
AUTHOR = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
SIGNER = "Signed-off-by: A <a@example.com>"
PROSE_WITH_A_NOTE = (
    "Fix the parser\n\nThe parser lost a line.\nNote: the file ended early.\nIt reads it now.\n"
)
WORDS = st.sampled_from(["parser", "line", "file", "hook", "lost", "the", "a", "end,", "done."])
PROSE = st.lists(WORDS, min_size=1, max_size=12).map(" ".join)
TRAILERS = st.lists(
    st.tuples(st.sampled_from(["Why", "Changed", "Verified", "See"]), PROSE).map(": ".join),
    max_size=4,
)


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({"CLAUDE_CODE_SESSION_ID": SESSION_ID}, SESSION_ID),
        ({"CLAUDE_CODE_SESSION_ID": SESSION_ID.upper()}, None),
        ({"CLAUDE_CODE_SESSION_ID": f" {SESSION_ID}"}, None),
        ({"CLAUDE_CODE_SESSION_ID": f"{{{SESSION_ID}}}"}, None),
        ({"CLAUDE_CODE_SESSION_ID": "local_f169a4b6-55e7-4de2-a986-5823412e226d"}, None),
        ({"CLAUDE_CODE_SESSION_ID": ""}, None),
        ({}, None),
    ],
)
def test_session_id_of_should_return_the_uuid_only_when_the_variable_holds_one_in_lower_case(
    commit_checks: ModuleType, environment: dict[str, str], expected: str | None
) -> None:
    """Check that only a UUID in lower case, as Claude Code sets it, names a session."""
    # Arrange: the environment of the parameter.

    # Act
    session_id = commit_checks.session_id_of(environment)

    # Assert
    assert session_id == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            f"Fix the parser\n\nWhy: a reason.\nSee: F1\n{AUTHOR}\n",
            f"Fix the parser\n\nWhy: a reason.\nSee: F1\n{SESSION_LINE}\n{AUTHOR}\n",
        ),
        (
            "Fix the parser\n\nWhy: a reason.\nVerified: make check.\n",
            f"Fix the parser\n\nWhy: a reason.\nVerified: make check.\n{SESSION_LINE}\n",
        ),
        (
            "Fix the parser\n\nWhy: a reason\n  on two lines.\n",
            f"Fix the parser\n\nWhy: a reason\n  on two lines.\n{SESSION_LINE}\n",
        ),
        (
            f"Fix the parser\n\nWhy: a reason.\n{AUTHOR}\n{SIGNER}\n",
            f"Fix the parser\n\nWhy: a reason.\n{SESSION_LINE}\n{AUTHOR}\n{SIGNER}\n",
        ),
        ("Fix the parser\n", f"Fix the parser\n\n{SESSION_LINE}\n"),
        (
            "Fix the parser\n\nThe parser lost the last line of a file.\n",
            f"Fix the parser\n\nThe parser lost the last line of a file.\n\n{SESSION_LINE}\n",
        ),
        ("Fix the parser\n\nWhy: a reason.", f"Fix the parser\n\nWhy: a reason.\n{SESSION_LINE}"),
        (
            "Fix the parser\r\n\r\nWhy: a reason.\r\n",
            f"Fix the parser\r\n\r\nWhy: a reason.\r\n{SESSION_LINE}\r\n",
        ),
        (
            "Fix the parser\n\nWhy: a reason.\nthis line broke its indent\n",
            f"Fix the parser\n\nWhy: a reason.\nthis line broke its indent\n{SESSION_LINE}\n",
        ),
        (PROSE_WITH_A_NOTE, f"{PROSE_WITH_A_NOTE}\n{SESSION_LINE}\n"),
    ],
    ids=[
        "before-the-attribution",
        "after-the-last-trailer",
        "after-the-lines-that-a-trailer-goes-on",
        "before-each-trailer-that-names-a-person",
        "a-subject-alone",
        "prose-without-trailers",
        "no-newline-at-the-end",
        "carriage-returns",
        "a-block-that-git-cannot-parse",
        "prose-with-one-line-like-a-trailer",
    ],
)
def test_add_session_text_should_add_the_line_where_git_reads_trailers_when_a_session_commits(
    commit_checks: ModuleType, text: str, expected: str
) -> None:
    """Check where the line goes in each shape of a message, before the attribution."""
    # Arrange
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text = commit_checks.add_session_text(text, comments, SESSION_ID)

    # Assert
    assert new_text == expected


def test_add_session_text_should_keep_the_comments_and_the_diff_when_the_editor_wrote_them(
    commit_checks: ModuleType,
) -> None:
    """Check that the line goes above the comments of the editor, and the diff keeps its bytes."""
    # Arrange
    text = "\n".join(
        [
            "Fix the parser",
            "",
            "Why: a reason.",
            AUTHOR,
            "# Please enter the commit message for your changes.",
            "# ------------------------ >8 ------------------------",
            "+Session: a line of the diff",
            "",
        ]
    )
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text = commit_checks.add_session_text(text, comments, SESSION_ID)

    # Assert
    assert new_text == text.replace(AUTHOR, f"{SESSION_LINE}\n{AUTHOR}")


@pytest.mark.parametrize("key", ["Session", "session"])
def test_add_session_text_should_return_none_when_a_trailer_names_the_session_already(
    commit_checks: ModuleType, key: str
) -> None:
    """Check that a second run, or an amend of the same session, adds no second line."""
    # Arrange
    text = f"Fix the parser\n\nWhy: a reason.\n{key}: {SESSION_ID}\n{AUTHOR}\n"
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text = commit_checks.add_session_text(text, comments, SESSION_ID)

    # Assert
    assert new_text is None


def test_add_session_text_should_keep_the_session_of_another_when_a_second_session_amends(
    commit_checks: ModuleType,
) -> None:
    """Check that an amend of a second session keeps the first Session, and adds its own."""
    # Arrange
    text = f"Fix the parser\n\nWhy: a reason.\nSession: {OTHER_SESSION_ID}\n{AUTHOR}\n"
    expected = text.replace(AUTHOR, f"{SESSION_LINE}\n{AUTHOR}")
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text = commit_checks.add_session_text(text, comments, SESSION_ID)

    # Assert
    assert new_text == expected


@pytest.mark.parametrize("text", ["", "\n\n", "# Please enter the commit message.\n"])
def test_add_session_text_should_return_none_when_the_message_holds_no_line(
    commit_checks: ModuleType, text: str
) -> None:
    """Check that an empty message, which git refuses anyway, gets no trailer."""
    # Arrange
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text = commit_checks.add_session_text(text, comments, SESSION_ID)

    # Assert
    assert new_text is None


@given(
    subject=PROSE,
    body=st.lists(PROSE, max_size=3),
    trailers=TRAILERS,
    has_author=st.booleans(),
)
def test_add_session_text_should_insert_one_line_and_keep_the_rest_for_any_message(
    commit_checks: ModuleType, subject: str, body: list[str], trailers: list[str], has_author: bool
) -> None:
    """Check that the new text is the old one with the trailer, or a blank line and it, put in."""
    # Arrange
    paragraphs = [subject, *body, "\n".join([*trailers, *([AUTHOR] if has_author else [])])]
    text = "\n\n".join(paragraph for paragraph in paragraphs if paragraph) + "\n"
    comments = commit_checks.Comments(prefix="#", is_dropped=True)

    # Act
    new_text = commit_checks.add_session_text(text, comments, SESSION_ID)

    # Assert
    old_lines, new_lines = text.split("\n"), new_text.split("\n")
    added = len(new_lines) - len(old_lines)
    start = next(index for index, line in enumerate(new_lines) if line == SESSION_LINE) - added + 1
    assert new_lines[start : start + added] in (["", SESSION_LINE], [SESSION_LINE])
    assert new_lines[:start] + new_lines[start + added :] == old_lines
    assert commit_checks.add_session_text(new_text, comments, SESSION_ID) is None
