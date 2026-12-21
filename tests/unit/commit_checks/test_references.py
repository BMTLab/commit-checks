"""Test the patterns that references hands to git grep."""

from types import ModuleType

import pytest
from hypothesis import given
from hypothesis import strategies as st

# The characters that the extended regular expressions of git grep take as special.
ERE_SPECIAL_CHARACTERS = frozenset(".[]()*+?{}|^$\\")
# Any text, and text of the pieces of a path, which reaches each step of ends_an_indexed_path.
ANY_TEXT = st.text(alphabet=st.characters(exclude_categories=["Cs"]), max_size=40)
PATH_PIECES = [
    "/",
    "./",
    "../",
    "modules",
    "m",
    "a-b",
    "~",
    '"',
    " ",
    "${ROOT}",
    "$ROOT",
    "$(ROOT)",
]
VARIABLE_PIECES = [
    "${MODULE_DIRECTORY}",
    "$MODULE_DIRECTORY",
    "$(MODULE_DIRECTORY)",
    "{MODULE_DIRECTORY}",
]
PATH_LEADS = st.lists(st.sampled_from(PATH_PIECES + VARIABLE_PIECES), max_size=12).map("".join)


@given(name=st.text(alphabet=st.characters(exclude_categories=["Cs"]), min_size=1, max_size=40))
def test_every_special_character_of_a_name_and_nothing_else_gets_a_backslash(
    commit_checks: ModuleType, name: str
) -> None:
    """Check that git grep looks for a path as it is, whatever characters it holds."""
    pattern = commit_checks.ere_pattern(name)

    middle = pattern.removeprefix(commit_checks.NAME_BEFORE).removesuffix(commit_checks.NAME_AFTER)
    expected = "".join(
        f"\\{character}" if character in ERE_SPECIAL_CHARACTERS else character
        for character in name
    )
    assert middle == expected


@pytest.mark.parametrize(
    ("indexed_paths", "expected"),
    [
        ({"bin/tool.sh"}, True),
        ({"bin/tool.py", "README.md"}, True),
        ({"bin/tool"}, False),
        ({"bin/toolkit.sh"}, False),
        ({"bin/tool.sh/inner"}, False),
        ({"other/tool.sh"}, False),
    ],
)
def test_took_extension_should_be_true_when_the_index_holds_the_old_path_and_an_extension(
    commit_checks: ModuleType, indexed_paths: set[str], *, expected: bool
) -> None:
    """Check that the old path took an extension only with a dot and a name of no folder."""
    # Arrange
    move = commit_checks.Move("bin/tool", None)

    # Act
    result = commit_checks.took_extension(move, indexed_paths)

    # Assert
    assert result is expected


def test_names_of_should_leave_out_the_file_name_when_the_path_took_an_extension(
    commit_checks: ModuleType,
) -> None:
    """Check that a program renamed to NAME.sh keeps NAME, which a search would find everywhere."""
    # Arrange
    move = commit_checks.Move("bin/tool", None)

    # Act
    names = commit_checks.names_of(move, set(), has_extension=True)

    # Assert
    assert names == ["bin/tool"]


@pytest.mark.parametrize(
    ("general_names", "expected"),
    [
        (frozenset(), ["docs/CLAUDE.local.md", "CLAUDE.local.md"]),
        (frozenset({"CLAUDE.local.md"}), ["docs/CLAUDE.local.md"]),
        (frozenset({"README.md"}), ["docs/CLAUDE.local.md", "CLAUDE.local.md"]),
    ],
)
def test_names_of_should_leave_out_the_file_name_when_it_is_a_general_name(
    commit_checks: ModuleType, general_names: frozenset[str], expected: list[str]
) -> None:
    """Check that a general name counts only as part of the whole path."""
    # Arrange
    move = commit_checks.Move("docs/CLAUDE.local.md", None)

    # Act
    names = commit_checks.names_of(move, set(), has_extension=False, general_names=general_names)

    # Assert
    assert names == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("modules/m/scripts/x.py", True),
        ("./modules/m/scripts/x.py", True),
        ('"${ROOT}/modules/m/scripts/x.py"', True),
        ('"$ROOT/modules/m/scripts/x.py"', True),
        ("$(ROOT)/modules/m/scripts/x.py", True),
        ("repository/modules/m/scripts/x.py", True),
        ("scripts/x.py", False),
        ("/scripts/x.py", False),
        ('"${ROOT}/scripts/x.py"', False),
        ("repository/scripts/x.py", False),
    ],
)
def test_ends_an_indexed_path_should_be_true_when_the_path_after_a_folder_is_indexed(
    commit_checks: ModuleType, text: str, *, expected: bool
) -> None:
    """Check that a root before the new path, such as a variable, leaves it the new path."""
    # Arrange
    name = "scripts/x.py"
    start = text.rindex(name)

    # Act
    result = commit_checks.ends_an_indexed_path(text, start, name, {"modules/m/scripts/x.py"}, {})

    # Assert
    assert result is expected


@given(lead=st.one_of(ANY_TEXT, PATH_LEADS))
def test_ends_an_indexed_path_should_be_false_when_no_indexed_path_ends_with_the_name(
    commit_checks: ModuleType, lead: str
) -> None:
    """Check that a name passes only as the end of an indexed path, whatever comes before it."""
    # Arrange: HOME stands for a folder, so that a path of the home also needs the index.
    name = "scripts/x.py"
    text = f"{lead}/{name}"
    folders = {"MODULE_DIRECTORY": "modules/m", "HOME": "home"}

    # Act
    result = commit_checks.ends_an_indexed_path(
        text, len(lead) + 1, name, {"modules/m/other.py"}, folders
    )

    # Assert
    assert result is False


@given(lead=st.text(alphabet=st.characters(exclude_categories=["Cs"], exclude_characters="/")))
def test_ends_an_indexed_path_should_be_false_when_no_slash_stands_before_the_name(
    commit_checks: ModuleType, lead: str
) -> None:
    """Check that only a slash before the old path lets it end the new path of the index."""
    # Arrange: HOME stands for a folder, so that a path of the home also needs the index.
    name = "scripts/x.py"
    text = f"{lead}{name}"
    folders = {"MODULE_DIRECTORY": "modules/m", "HOME": "home"}

    # Act
    result = commit_checks.ends_an_indexed_path(
        text, len(lead), name, {"modules/m/scripts/x.py"}, folders
    )

    # Assert
    assert result is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('"${MODULE_DIRECTORY}/scripts/x.py"', True),
        ('"$MODULE_DIRECTORY/scripts/x.py"', True),
        ("$(MODULE_DIRECTORY)/scripts/x.py", True),
        ('f"{MODULE_DIRECTORY}/scripts/x.py"', True),
        ('"${MODULE_DIRECTORY}/../m/scripts/x.py"', True),
        ('"${REPOSITORY_ROOT}/scripts/x.py"', False),
        ('"$OTHER_MODULE_DIRECTORY/scripts/x.py"', False),
        ('"${MODULE_DIRECTORY}/old/scripts/x.py"', False),
    ],
)
def test_ends_an_indexed_path_should_be_true_when_a_known_variable_makes_an_indexed_path(
    commit_checks: ModuleType, text: str, *, expected: bool
) -> None:
    """Check that a variable of --variable stands for its folder, and any other for none."""
    # Arrange
    name = "scripts/x.py"
    start = text.rindex(name)
    folders = {"MODULE_DIRECTORY": "modules/m"}

    # Act
    result = commit_checks.ends_an_indexed_path(
        text, start, name, {"modules/m/scripts/x.py"}, folders
    )

    # Assert
    assert result is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("~/scripts/x.py", True),
        ("`~/scripts/x.py`", True),
        ('"$HOME/scripts/x.py"', True),
        ('"${HOME}/scripts/x.py"', True),
        ("$(HOME)/scripts/x.py", True),
        ("~/.config/scripts/x.py", True),
        ("a~/scripts/x.py", False),
        ("/~/scripts/x.py", False),
        ('"$HOMEDIR/scripts/x.py"', False),
        ("scripts/x.py", False),
    ],
)
def test_ends_an_indexed_path_should_be_true_when_the_path_lies_in_the_home(
    commit_checks: ModuleType, text: str, *, expected: bool
) -> None:
    """Check that ~/ and HOME before a path name the home, which holds no file of the root."""
    # Arrange
    name = "scripts/x.py"
    start = text.rindex(name)

    # Act
    result = commit_checks.ends_an_indexed_path(text, start, name, set(), {})

    # Assert
    assert result is expected


@pytest.mark.parametrize(
    ("indexed_paths", "expected"), [({"home/scripts/x.py"}, True), (set(), False)]
)
def test_ends_an_indexed_path_should_take_the_home_from_variable_home_when_it_names_one(
    commit_checks: ModuleType, indexed_paths: set[str], *, expected: bool
) -> None:
    """Check that --variable HOME=GLOB makes ~/ stand for the folder of the repository."""
    # Arrange
    text = "~/scripts/x.py"
    name = "scripts/x.py"

    # Act
    result = commit_checks.ends_an_indexed_path(text, 2, name, indexed_paths, {"HOME": "home"})

    # Assert
    assert result is expected


# Regression: references took 1a2b3c4:docs/old.md, which cites the commit that held the file,
# for a reference to the deleted docs/old.md.
@pytest.mark.parametrize("name", ["docs/old.md", "old.md"])
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1a2b3c4:docs/old.md", False),
        ("Raw: `1a2b3c4:docs/old.md`.", False),
        ("git show 1a2b3c4:./docs/old.md", False),
        ("1a2b3c4:packages/@types/docs/old.md", False),
        (f"{'a1' * 20}:docs/old.md", False),
        (f"{'a1' * 32}:docs/old.md", False),
        ("1a2b3c:docs/old.md", True),
        (f"{'a1' * 20}a:docs/old.md", True),
        (f"{'a1' * 31}a:docs/old.md", True),
        (f"{'a1' * 32}a:docs/old.md", True),
        ("1a2b3cg:docs/old.md", True),
        ("1A2B3C4:docs/old.md", True),
        ("notes-1a2b3c4:docs/old.md", True),
        ("feature/1a2b3c4:docs/old.md", True),
        ("1a2b3c4/docs/old.md", True),
        ("1a2b3c4: docs/old.md", True),
        ("1a2b3c4:docs/new.md,docs/old.md", True),
        ("1a2b3c4~1:docs/old.md", True),
        ("1a2b3c4^:docs/old.md", True),
        ("HEAD:docs/old.md", True),
        ("HEAD~1:docs/old.md", True),
        ("v1.6.0:docs/old.md", True),
        (":docs/old.md", True),
        ("docs/old.md", True),
        ("1a2b3c4:docs/old.md, once docs/old.md", True),
    ],
)
def test_names_it_alone_should_be_false_when_each_mention_follows_a_commit_and_a_colon(
    commit_checks: ModuleType, text: str, name: str, *, expected: bool
) -> None:
    """Check that a mention passes only where its path stands right after a hash and a colon."""
    # Arrange: a line, and the old path or its file name, which references looks for in turn.

    # Act
    result = commit_checks.names_it_alone(text, name, set(), {}, is_dot_after=True)

    # Assert
    assert result is expected


@pytest.mark.parametrize(
    ("folder_glob", "file_path", "expected"),
    [
        ("modules/*", "modules/m/tests/x.bats", "modules/m"),
        ("modules/*/home", "modules/m/tests/x.bats", "modules/m/home"),
        ("modules/*", "modules/m/x.bats", "modules/m"),
        ("modules/*", "modules/x.bats", None),
        ("modules/*", "tests/x.bats", None),
        ("modules/test-*", "modules/m/tests/x.bats", None),
        ("shared/lib", "tests/x.bats", "shared/lib"),
    ],
)
def test_folder_of_variable_should_take_each_wildcard_from_the_folders_of_the_file(
    commit_checks: ModuleType, folder_glob: str, file_path: str, expected: str | None
) -> None:
    """Check that a glob matches the file up to its last wildcard and keeps the rest."""
    # Arrange: the glob of a --variable and the file of a line.

    # Act
    folder = commit_checks.folder_of_variable(folder_glob, file_path)

    # Assert
    assert folder == expected


@given(
    folders=st.lists(
        st.text(
            alphabet=st.characters(exclude_categories=["Cs"], exclude_characters="/"), min_size=1
        ),
        min_size=1,
        max_size=4,
    )
)
def test_folder_of_variable_should_give_the_folders_of_the_file_for_a_glob_of_wildcards(
    commit_checks: ModuleType, folders: list[str]
) -> None:
    """Check that a glob of one * per folder gives back the folders that hold the file."""
    # Arrange
    file_path = "/".join([*folders, "x.bats"])
    folder_glob = "/".join("*" for _ in folders)

    # Act
    folder = commit_checks.folder_of_variable(folder_glob, file_path)

    # Assert
    assert folder == "/".join(folders)


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        ("MODULE_DIRECTORY=modules/*", ("MODULE_DIRECTORY", "modules/*")),
        ("_HOME2=a/b=c", ("_HOME2", "a/b=c")),
        ("MODULE_DIRECTORY=./modules//*/", ("MODULE_DIRECTORY", "modules/*")),
        ("ROOT=.", ("ROOT", ".")),
    ],
)
def test_parse_variable_should_split_at_the_first_equals_sign(
    commit_checks: ModuleType, argument: str, expected: tuple[str, str]
) -> None:
    """Check that the name ends at the first = and the glob keeps any other."""
    # Arrange: the value of a --variable.

    # Act
    variable = commit_checks.parse_variable(argument)

    # Assert
    assert (variable.name, variable.folder_glob) == expected


@pytest.mark.parametrize(
    "argument",
    ["MODULE_DIRECTORY", "MODULE_DIRECTORY=", "=modules/*", "2X=a", "A-B=a", "X=/a", "X=../a"],
)
def test_parse_variable_should_raise_a_usage_error_when_the_value_is_no_name_and_glob(
    commit_checks: ModuleType, argument: str
) -> None:
    """Check that a --variable without a name of the shell or a relative glob ends with usage."""
    # Arrange: the value of a --variable.

    # Act
    with pytest.raises(commit_checks.UsageError) as raised:
        commit_checks.parse_variable(argument)

    # Assert
    assert "--variable needs NAME=GLOB" in str(raised.value)


def test_names_of_should_give_nothing_when_a_file_at_the_top_has_a_general_name(
    commit_checks: ModuleType,
) -> None:
    """Check that a file at the top whose path is a general name leaves nothing to look for."""
    # Arrange
    move = commit_checks.Move("CLAUDE.local.md", None)

    # Act
    names = commit_checks.names_of(
        move, set(), has_extension=False, general_names=frozenset({"CLAUDE.local.md"})
    )

    # Assert
    assert names == []


@pytest.mark.parametrize("argument", ["CLAUDE.local.md", "README", ".gitignore"])
def test_parse_general_name_should_return_a_file_name_as_it_is(
    commit_checks: ModuleType, argument: str
) -> None:
    """Check that a file name without a folder passes as written."""
    # Arrange: the value of a --general-name.

    # Act
    name = commit_checks.parse_general_name(argument)

    # Assert
    assert name == argument


@pytest.mark.parametrize("argument", ["docs/CLAUDE.local.md", "/README.md", "CLAUDE/", ".", ".."])
def test_parse_general_name_should_raise_a_usage_error_when_the_value_is_no_file_name(
    commit_checks: ModuleType, argument: str
) -> None:
    """Check that a --general-name with a folder ends with usage, since it would match no name."""
    # Arrange: the value of a --general-name.

    # Act
    with pytest.raises(commit_checks.UsageError) as raised:
        commit_checks.parse_general_name(argument)

    # Assert
    assert "--general-name needs a file name, without a slash" in str(raised.value)


def test_parse_reference_options_should_collect_each_general_name(
    commit_checks: ModuleType,
) -> None:
    """Check that each --general-name, in both forms, joins the names of the options."""
    # Arrange
    arguments = [
        "--general-name",
        "CLAUDE.local.md",
        "--exclude",
        "a.md",
        "--general-name=SKILL.md",
    ]

    # Act
    options = commit_checks.parse_reference_options(arguments)

    # Assert
    assert options.general_names == frozenset({"CLAUDE.local.md", "SKILL.md"})
    assert options.excludes == ("a.md",)


def test_ere_pattern_should_end_without_a_dot_when_no_dot_may_follow(
    commit_checks: ModuleType,
) -> None:
    """Check that the pattern of a path that took an extension leaves out its dot."""
    # Arrange: the path of a program that took an extension.

    # Act
    pattern = commit_checks.ere_pattern("bin/tool", is_dot_after=False)

    # Assert
    assert pattern.endswith(commit_checks.NAME_AFTER_WITHOUT_DOT)
