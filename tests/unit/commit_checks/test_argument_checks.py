"""Test that each function of commit-checks refuses an argument of a value that it cannot take."""

from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

# Each function, the arguments of one wrong call, its keyword arguments, and the argument at fault.
WRONG_CALLS: list[tuple[str, tuple[Any, ...], Mapping[str, Any], str]] = [
    ("run_git", ([],), {}, "arguments"),
    ("git_fields", ([],), {}, "arguments"),
    ("ere_pattern", ("",), {}, "name"),
    ("folder_of_variable", ("", "modules/m/x.bats"), {}, "folder_glob"),
    ("folder_of_variable", ("modules/*", ""), {}, "file_path"),
    ("folders_of_variables", ((), ""), {}, "file_path"),
    ("paths_of_variables", ("a/b", 2, 1, 3, {}), {}, "head"),
    ("paths_of_variables", ("a/b", 0, 1, 4, {}), {}, "end"),
    ("variable_before_slash", ("a/b", 3), {}, "slash"),
    ("variable_before_slash", ("a/b", -1), {}, "slash"),
    ("follows_a_commit", ("a/b", 4), {}, "start"),
    ("follows_a_commit", ("a/b", -1), {}, "start"),
    ("ends_an_indexed_path", ("a/x.py", 0, "", set(), {}), {}, "name"),
    ("ends_an_indexed_path", ("a/x.py", 0, "x.py", set(), {}), {}, "name"),
    ("names_it_alone", ("a/x.py", "", set(), {}), {"is_dot_after": True}, "name"),
    ("is_temporary", ("",), {}, "path"),
    ("staged_files", (["docs/*", ""],), {}, "excludes"),
    ("check_file_format", ([""],), {}, "excludes"),
    ("text_unset_flags", ([], ["a.txt"]), {}, "command"),
    ("staged_contents", (["HEAD"],), {}, "object_ids"),
    ("lines_phrase", ([],), {}, "numbers"),
    ("lines_phrase", ([0, 2],), {}, "numbers"),
    ("is_in_a_working_tree", (Path("relative"),), {}, "folder"),
    ("unset_text_targets", ([Path("/a/b.txt"), Path("c.txt")],), {}, "targets"),
    ("fix_file_format", ([],), {}, "names"),
    ("fix_file_format", (["a.txt", ""],), {}, "names"),
    ("read_named_file", ("",), {}, "name"),
    ("write_named_file", ("a.txt", Path("a.txt"), b""), {}, "target"),
    ("split_option", ("references", {}, ["--exclude"], 1), {}, "position"),
    ("names_the_session", (["Session: x"], "x"), {}, "session_id"),
    ("session_line_number", ([],), {}, "paragraph"),
    ("add_session_text", ("Fix the parser\n", None, "X"), {}, "session_id"),
    ("add_session_trailer", (Path("message"), ""), {}, "session_id"),
]


@pytest.mark.parametrize(("function_name", "arguments", "keywords", "argument_name"), WRONG_CALLS)
def test_function_should_raise_value_error_when_an_argument_has_no_form_it_takes(
    commit_checks: ModuleType,
    function_name: str,
    arguments: tuple[Any, ...],
    keywords: Mapping[str, Any],
    argument_name: str,
) -> None:
    """Check that a wrong argument fails at the start of the function, and names itself."""
    # Arrange
    function = getattr(commit_checks, function_name)

    # Act
    with pytest.raises(ValueError, match=argument_name) as raised:
        function(*arguments, **keywords)

    # Assert
    assert argument_name in str(raised.value)


def test_references_to_should_raise_value_error_when_the_name_is_empty(
    commit_checks: ModuleType,
) -> None:
    """Check that references_to refuses an empty name before it asks git."""
    # Arrange
    move = commit_checks.Move("old.md", None)
    options = commit_checks.ReferenceOptions((), ())

    # Act
    with pytest.raises(ValueError, match="name") as raised:
        commit_checks.references_to("", move, options, set())

    # Assert
    assert "name" in str(raised.value)
