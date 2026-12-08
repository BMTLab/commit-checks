"""Test how commit-checks reads the format of a file, and which files keep their bytes."""

from types import ModuleType

import pytest
from hypothesis import given
from hypothesis import strategies as st

BOM = b"\xef\xbb\xbf"
# The pieces of a text that reach each rule of the format: what may end a line, what may not,
# and what stays inside one, as a form feed or a CR between two letters.
TEXT_PIECES = [b"a", b"z", b" ", b"\t", b"\r", b"\n", b"\n", b"\x0c", "ж".encode(), BOM]
TEXTS = st.lists(st.sampled_from(TEXT_PIECES), max_size=16).map(b"".join)
BINARY_REASON = "it holds bytes that no text holds, as a binary file does"
ENCODING_REASON = "it is no UTF-8 text, as UTF-16 or Latin-1"


def model_of_the_format(content: bytes) -> bytes:
    """Bring bytes to the format, as the rule reads in words.

    The rule: no BOM at the start, even after another one,
    no space, tab or CR at the end of a line,
    no blank line at the end, and a newline after the last line.

    Parameters
    ----------
    content
        Any bytes of UTF-8 text.

    Returns
    -------
    bytes
        The text in the format.
    """
    while content.startswith(BOM):
        content = content[len(BOM) :]

    lines = [line.rstrip(b" \t\r") for line in content.split(b"\n")]

    while lines and not lines[-1]:
        lines.pop()

    return b"".join(line + b"\n" for line in lines)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"", []),
        (b"alpha\n", []),
        (b"\talpha\n", []),
        (b"alpha\x0c\n", []),
        (b"alpha\rbeta\n", []),
        (BOM, ["the file starts with a BOM"]),
        (BOM + BOM, ["the file starts with a BOM"]),
        (BOM + BOM + b"alpha\n", ["the file starts with a BOM"]),
        (b"alpha\r\n", ["a CR ends line 1"]),
        (b"alpha \r\n", ["a CR ends line 1", "a space or a tab ends line 1"]),
        (b"alpha \nbeta\t\ngamma\n", ["a space or a tab ends 2 lines, the first is line 1"]),
        (b"alpha\nbeta", ["the last line ends with no newline"]),
        (b"\n", ["the file ends with a blank line"]),
        (b"alpha\n\n\n", ["the file ends with 2 blank lines"]),
        (b"alpha\n  ", ["a space or a tab ends line 2", "the file ends with a blank line"]),
    ],
)
def test_format_faults_should_name_each_fault_when_a_text_breaks_the_format(
    commit_checks: ModuleType, content: bytes, expected: list[str]
) -> None:
    """Check each rule of the format, on each side of its boundary."""
    # Arrange: the bytes of the case.

    # Act
    faults = commit_checks.format_faults(content)

    # Assert
    assert faults == expected


@given(content=TEXTS)
def test_format_faults_should_find_none_only_when_the_text_is_in_the_format(
    commit_checks: ModuleType, content: bytes
) -> None:
    """Check that the check agrees with the rule in words, on any text."""
    # Arrange
    is_in_the_format = model_of_the_format(content) == content

    # Act
    faults = commit_checks.format_faults(content)

    # Assert
    assert (not faults) == is_in_the_format


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"", b""),
        (b"alpha\n", b"alpha\n"),
        (b"alpha", b"alpha\n"),
        (BOM + BOM + b"alpha\n", b"alpha\n"),
        (b"alpha \t\r\n\n \n", b"alpha\n"),
        (b"\n\n", b""),
        (b"\talpha\rbeta\x0c\n", b"\talpha\rbeta\x0c\n"),
    ],
)
def test_normalized_should_give_the_text_in_the_format_when_it_breaks_a_rule(
    commit_checks: ModuleType, content: bytes, expected: bytes
) -> None:
    """Check each rule of the fix, and what it keeps: a tab at the start, a CR inside a line."""
    # Arrange: the bytes of the case.

    # Act
    fixed = commit_checks.normalized(content)

    # Assert
    assert fixed == expected


@given(content=TEXTS)
def test_normalized_should_bring_any_text_to_the_format_as_the_rule_reads(
    commit_checks: ModuleType, content: bytes
) -> None:
    """Check that the fix agrees with the rule in words, and leaves no fault for the check."""
    # Arrange: the text that hypothesis gives.

    # Act
    fixed = commit_checks.normalized(content)

    # Assert
    assert fixed == model_of_the_format(content)
    assert commit_checks.format_faults(fixed) == []


@given(content=TEXTS)
def test_normalized_should_keep_every_byte_but_the_spaces_and_the_bom(
    commit_checks: ModuleType, content: bytes
) -> None:
    """Check that the fix drops no letter and no form feed, and keeps their order."""
    # Arrange
    space = b" \t\r\n"
    expected = commit_checks.without_bom(content).translate(None, space)

    # Act
    fixed = commit_checks.normalized(content)

    # Assert
    assert fixed.translate(None, space) == expected


@pytest.mark.parametrize(
    ("path", "content", "expected"),
    [
        ("notes.txt", b"alpha\r\n", None),
        ("notes.txt", b"\x1b[1mbold\x1b[0m\n", None),
        ("notes.txt", "жук\n".encode(), None),
        ("notes.txt", b"alpha\x00", BINARY_REASON),
        ("notes.txt", b"alpha\x7f\n", BINARY_REASON),
        ("notes.txt", b"\xff\xfea\x00", BINARY_REASON),
        ("notes.txt", b"caf\xe9\n", ENCODING_REASON),
        ("start.bat", b"echo off\r\n", "cmd.exe needs its CRLF"),
        ("START.BAT", b"echo off\r\n", "cmd.exe needs its CRLF"),
        ("start.cmd", b"echo off\r\n", "cmd.exe needs its CRLF"),
        ("setup.ps1", BOM + b"Write-Host\r\n", "Windows PowerShell 5.1 may need its BOM"),
        ("fix.patch", b" context \n", "a patch needs the spaces at the ends of its lines"),
        ("fix.diff", b" context \n", "a patch needs the spaces at the ends of its lines"),
        ("start.bat", b"caf\xe9\r\n", ENCODING_REASON),
        ("bat", b"echo off\r\n", None),
    ],
)
def test_reason_to_keep_should_name_the_reason_when_a_file_keeps_its_bytes(
    commit_checks: ModuleType, path: str, content: bytes, expected: str | None
) -> None:
    """Check that a binary file, another encoding and a kept extension alone keep the bytes."""
    # Arrange: the path and the bytes of the case.

    # Act
    reason = commit_checks.reason_to_keep(path, content)

    # Assert
    assert reason == expected
