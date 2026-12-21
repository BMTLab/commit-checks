#!/usr/bin/env -S python3 -I
"""Check what nothing but a commit can show, for the git hooks of pre-commit.

Usage: commit-checks COMMAND [ARGUMENT...]
Effects: the checks read the index and the message of a commit, and change neither;
  file-format --fix changes the files that it names, in place,
  and wrap-message and add-session-trailer the file of the message, and nothing else.
Dependencies: git 2.28 or newer, for --no-relative, and Python 3.10 or newer as python3.
Settings: CLAUDE_CODE_SESSION_ID, which Claude Code sets in the shell of each session:
  add-session-trailer writes the UUID that it holds, and adds nothing where it is unset.
Exit codes:
  0 success,
  10 CC_ERR_USAGE,
  20 CC_ERR_TRAILERS,
  30 CC_ERR_REFERENCES,
  40 CC_ERR_TEMPORARY,
  50 CC_ERR_GIT,
  60 CC_ERR_LINE_LENGTH,
  70 CC_ERR_FILE_FORMAT,
  80 CC_ERR_MOOD,
  90 CC_ERR_BLANK_LINE,
  100 CC_ERR_DASHES,
  110 CC_ERR_LINE_ENDS,
  141 the reader of stdout or of stderr stopped early, as head does.
See: commit-checks --help, README.md, tests/.

How it works:
  pre-commit runs each command from .pre-commit-hooks.yaml while git makes a commit:
  trailers, line-length and the other rules of the lines on the message,
  and the other commands on the index,
  which holds what the commit adds to the history.
  Each finding is a line on stdout, and the last lines on stderr say what to do.
  A check that also holds for the working tree, such as a linter or a test,
  belongs in make check instead, so it has no command here.
  file-format --fix brings a file to the format that the check of file-format reads,
  with the same exceptions, so --fix removes each fault that the check finds,
  where .gitattributes of the working tree and of the index agree.
  wrap-message breaks the lines of a trailer again where one of them breaks line-length
  or line-ends, by the same tests, so the hooks after it pass what it writes,
  apart from a token too long for any line that holds no URL,
  and an article as the last word of a trailer, which no break can mend.
  add-session-trailer adds Session: and the UUID of the session of Claude Code
  that makes the commit, before the trailers that name a person, as Co-Authored-By,
  so that a commit leads to its session, and the transcript to the request behind it.
  The terminal of the user and a commit on GitHub set no such variable, and get no line.

Version: 1.7.0
"""

# Python 3.13 and older evaluate annotations when a def runs,
# and the names of TYPE_CHECKING below exist only for mypy.
from __future__ import annotations

import fnmatch
import functools
import io
import itertools
import operator
import os
import posixpath
import re
import shutil
import signal
import stat
import subprocess  # ruff: ignore[suspicious-subprocess-import], git is the point
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Final, TextIO

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from collections.abc import Set as AbstractSet

# region Constants

PROGRAM: Final = "commit-checks"
VERSION: Final = "1.7.0"

CC_ERR_USAGE: Final = 10
CC_ERR_TRAILERS: Final = 20
CC_ERR_REFERENCES: Final = 30
CC_ERR_TEMPORARY: Final = 40
CC_ERR_GIT: Final = 50
CC_ERR_LINE_LENGTH: Final = 60
CC_ERR_FILE_FORMAT: Final = 70
CC_ERR_MOOD: Final = 80
CC_ERR_BLANK_LINE: Final = 90
CC_ERR_DASHES: Final = 100
CC_ERR_LINE_ENDS: Final = 110

# The status of a run whose reader of stdout or of stderr stopped early, as head does.
CLOSED_PIPE_STATUS: Final = 128 + signal.SIGPIPE

# git grep ends with 1 when nothing matches, which is no failure.
GIT_GREP_NO_MATCH: Final = 1
# git config ends with 1 when it finds no key, which is no failure.
GIT_CONFIG_UNSET: Final = 1
# A git command that takes longer than this hangs, such as on a lock.
GIT_TIMEOUT_SECONDS: Final = 60

# A trailer opens with a token, a colon and a space, as git reads it by default.
TRAILER_LINE_PATTERN: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*: \S")
# git commit --verbose puts the diff below this line, and the message ends there.
SCISSORS: Final = "------------------------ >8 ------------------------"
COMMENT_CHARACTER: Final = "#"
# The settings that decide which lines of a message git drops as comments.
COMMENT_SETTINGS: Final = r"^(core\.commentstring|core\.commentchar|commit\.cleanup)$"
# git sets GIT_EDITOR to this for the hooks of a commit that opens no editor, as -m and -F do.
NO_EDITOR: Final = ":"
# Claude Code sets this in the shell of each of its sessions: the UUID that names
# the transcript of the session, which add-session-trailer writes into a message.
SESSION_VARIABLE: Final = "CLAUDE_CODE_SESSION_ID"
SESSION_KEY: Final = "Session"
SESSION_ID_PATTERN: Final = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)
# The trailers that name a person end the block, as the attribution of a session asks.
ATTRIBUTION_KEYS: Final = frozenset({"co-authored-by", "signed-off-by"})
# The longest line of a message, in characters:
# git log indents each line by four spaces, and 72 of them still fit in 80 columns.
LINE_LENGTH_LIMIT: Final = 72
# A URL cannot break, so a line that holds one may run past the limit.
URL_PATTERN: Final = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S")
# A subject that starts with a word ending in -ed, -ing or -s reads as no verb
# in the imperative mood: "Add", never "Added", "Adds" or "Adding".
# The verbs whose own ending looks alike stay out, as Need and Bring;
# a word ending in -as, -is, -ss or -us, as Focus, is no third person.
# The pattern of the hook that repositories kept in their own config before, as it was.
MOOD_PATTERN: Final = re.compile(
    r"""
    (?! (?: Bleed | Breed | Embed | Exceed | Feed | Need | Proceed
          | Seed | Shed | Speed | Succeed
          | Bring | Ping | Ring | Sing | Spring | String | Swing | Wing
        ) \b )
    [A-Za-z]+ (?: ed | ing | [^aisu\W]s ) \b
    """,
    re.VERBOSE | re.ASCII,
)
# The dashes and the quotes that the style of the maintainer keeps out of messages:
# the en and em dash, the curly single and double quotes, the low quote and the guillemets.
# re reads \N{NAME} itself, so no such character stands in this file.
DASH_PATTERN: Final = re.compile(
    r"[\N{EN DASH}\N{EM DASH}"
    r"\N{LEFT SINGLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}"
    r"\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}"
    r"\N{DOUBLE LOW-9 QUOTATION MARK}"
    r"\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}"
    r"\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}]"
)
# A line breaks where a reader would pause, so it ends with no article or possessive,
# whose noun would then stand on the next line.
# A capital A stays out, since it is also a name, as in "plan A",
# and so does "her", which is also an object, as in "ask her".
LINE_END_WORD_PATTERN: Final = re.compile(
    r"\s(a|(?i:the|an|its|his|their|our|your|my|whose))\s*$", re.ASCII
)
# A continued line of a trailer opens with this indent, as git reads it.
CONTINUATION_INDENT: Final = "  "
# git unfolds a continued line by dropping each space and tab at its start.
GIT_INDENT_CHARACTERS: Final = " \t"
# A token of a trailer: a code span or a quoted text is one token,
# since git log --grep matches line by line and would miss a name split over two;
# a backtick or a quote that opens no span stands as a character of its token.
TOKEN_PATTERN: Final = re.compile(r'(?:`[^`\n]*`|"[^"\n]*"|[^\s`"]|[`"])+')
WORD_PATTERN: Final = re.compile(r"[A-Za-z]+")
# A value that ends with an address names a person, as Co-Authored-By or Signed-off-by:
# GitHub reads one such line for each person, so wrap-message keeps it whole.
IDENTITY_PATTERN: Final = re.compile(r"<[^<>\s]+>$")
# A token that ends a sentence: one sign after a letter, a digit or a closing sign,
# so an ellipsis, as in "FILE...", and a sign that stands alone end none.
SENTENCE_END_PATTERN: Final = re.compile(r"[\w)\]>`\"'%][.!?]$")
# These end with a full stop in the middle of a sentence.
ABBREVIATIONS: Final = frozenset({"cf.", "e.g.", "i.e.", "vs."})
CLAUSE_ENDINGS: Final = (";", ":")
# The words that open a clause: conjunctions and relative pronouns.
CONJUNCTIONS: Final = frozenset(
    {
        "although",
        "and",
        "as",
        "because",
        "but",
        "if",
        "nor",
        "once",
        "or",
        "since",
        "so",
        "than",
        "though",
        "unless",
        "until",
        "when",
        "whether",
        "while",
        "yet",
        "that",
        "what",
        "where",
        "which",
        "who",
        "whom",
        "whose",
    }
)
PREPOSITIONS: Final = frozenset(
    {
        "about",
        "above",
        "across",
        "after",
        "against",
        "along",
        "among",
        "around",
        "at",
        "before",
        "behind",
        "below",
        "beside",
        "between",
        "beyond",
        "by",
        "despite",
        "down",
        "during",
        "except",
        "for",
        "from",
        "in",
        "inside",
        "into",
        "like",
        "near",
        "of",
        "off",
        "on",
        "onto",
        "outside",
        "over",
        "past",
        "per",
        "through",
        "throughout",
        "to",
        "toward",
        "towards",
        "under",
        "upon",
        "via",
        "with",
        "within",
        "without",
    }
)
# The kinds of a break that cost a layout, from the worst to the best, as break_kind names them.
# In reviewed Markdown prose with 2244 breaks, this order finds 78 of 100 of them,
# and 54 of 100 of its own breaks stand there; the even widths of 1.5.0 gave 33 and 27.
# The end of a sentence is missing here, since a line always ends there.
COSTLY_BREAKS: Final = ("plain", "preposition", "conjunction", "comma", "clause")

# The files that editors, merge tools and patch leave behind.
TEMPORARY_PATTERNS: Final = (
    "*.orig",
    "*.rej",
    "*.bak",
    "*.swp",
    "*.swo",
    "*~",
    ".#*",
    "#*#",
    "*.tmp",
    ".DS_Store",
    "Thumbs.db",
)
# A changelog names an old path on purpose: it is history.
REFERENCE_EXCLUDES: Final = ("**/CHANGELOG.md",)
# A name stands alone when no letter, digit, underscore, dot or hyphen touches it:
# a slash may come before it, as in rules/old.md, and a full stop after it.
NAME_BEFORE: Final = "(^|[^[:alnum:]_.-])"
NAME_AFTER: Final = "([^[:alnum:]_-]|$)"
# A path that took an extension, as bin/tool became bin/tool.sh, lives on in the new path:
# no dot may follow the old one, or each mention of the new file would count.
NAME_AFTER_WITHOUT_DOT: Final = "([^[:alnum:]_.-]|$)"
# A character of a path as a text writes it: where one stands before a slash before the name,
# the name ends a longer path, which is no reference when the index holds it,
# as modules/m/home/tool.sh after a move of home/tool.sh.
PATH_CHARACTER: Final = re.compile(r"[A-Za-z0-9_./~+-]")
# What stands before a name in a path that a text cites from a commit,
# as 1a2b3c4:docs/ before old.md: the hash as a whole word, a colon, and the folders of the path,
# which end at a space, a quote or a mark that parts two paths.
# The hash has from the 7 digits that git shortens it to, up to the 40 of SHA-1,
# or the 64 of SHA-256.
# Only a hash names one commit for good: HEAD and a branch move on to commits without the path,
# and a tag looks like any other word before a colon, as in host:docs/old.md.
CITATION_LEAD_PATTERN: Final = re.compile(
    rf"(?<!{PATH_CHARACTER.pattern})(?:[0-9a-f]{{7,40}}|[0-9a-f]{{64}}):[^\s:`\"'()<>|,;]*\Z"
)
# The same bounds as NAME_BEFORE and NAME_AFTER, for a check of a line in Python.
PYTHON_NAME_BEFORE: Final = r"(?<![A-Za-z0-9_.-])"
PYTHON_NAME_AFTER: Final = r"(?![A-Za-z0-9_-])"
PYTHON_NAME_AFTER_WITHOUT_DOT: Final = r"(?![A-Za-z0-9_.-])"
# The characters that the extended regular expressions of git grep take as special.
ERE_SPECIAL_PATTERN: Final = re.compile(r"([.\[\]()*+?{}|^$\\])")
# The name of a variable of the shell, of make or of Python, as --variable NAME=GLOB takes it.
VARIABLE_NAME: Final = r"[A-Za-z_][A-Za-z0-9_]*"
VARIABLE_NAME_PATTERN: Final = re.compile(VARIABLE_NAME)
# A variable right before a slash, from the last { or $ before it on:
# ${NAME} and the {NAME} of a Python f-string match from the brace, then $(NAME) and $NAME.
VARIABLE_BEFORE_SLASH_PATTERN: Final = re.compile(
    rf"\{{({VARIABLE_NAME})\}}|\$\(({VARIABLE_NAME})\)|\$({VARIABLE_NAME})"
)
# The variable of the home folder, which ~/ at the start of a path stands for too.
HOME_VARIABLE: Final = "HOME"
# The ID of a git object: SHA-1 or SHA-256, in hex.
OBJECT_ID_PATTERN: Final = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# A part of a glob that holds one of these characters is a wildcard, as fnmatch reads it.
WILDCARD_PATTERN: Final = re.compile(r"[*?\[]")
# The options of references, with what to do when one has no value.
REFERENCE_OPTIONS: Final = {
    "--exclude": "--exclude needs a glob, such as docs/history/*.md",
    "--variable": "--variable needs NAME=GLOB, such as MODULE_DIRECTORY=modules/*",
    "--general-name": "--general-name needs a file name, such as CLAUDE.local.md",
}

# The options of file-format, with what to do when one has no value.
FILE_FORMAT_OPTIONS: Final = {
    "--exclude": "--exclude needs a glob, such as tests/fixtures/**",
}
# The modes of a file and of a program in the index; a link or a submodule holds no text.
FILE_MODES: Final = frozenset({"100644", "100755"})
# git check-attr says this for an attribute that -text or binary turns off.
ATTRIBUTE_UNSET: Final = "unset"
ATTRIBUTE_REASON: Final = ".gitattributes marks it -text or binary"
BOM: Final = b"\xef\xbb\xbf"
# The ASCII bytes that never stand in text, as file of libmagic reads them:
# of the control bytes, only BEL, BS, the tab, LF, VT, FF, CR and ESC do.
BINARY_BYTE_PATTERN: Final = re.compile(rb"[\x00-\x06\x0e-\x1a\x1c-\x1f\x7f]")
# What the format takes from the end of a line: a form feed or a vertical tab stays,
# as the page break of an older source file.
LINE_END_SPACE: Final = b" \t\r"
# Each run of LINE_END_SPACE at the end of a line holds one of these,
# so a text without any needs no walk over its lines.
LINE_END_MARKS: Final = (b" \n", b"\t\n", b"\r")
# The files that keep their bytes, by their extension in any letter case, and why.
KEPT_EXTENSIONS: Final = {
    ".bat": "cmd.exe needs its CRLF",
    ".cmd": "cmd.exe needs its CRLF",
    ".ps1": "Windows PowerShell 5.1 may need its BOM",
    ".diff": "a patch needs the spaces at the ends of its lines",
    ".patch": "a patch needs the spaces at the ends of its lines",
}

# What to do next when git fails, by the kind of the failure.
NEXT_STEP_NO_GIT: Final = "install git, or put it on PATH"
NEXT_STEP_GIT_HANGS: Final = "end the other git of this repository, then try again"
NEXT_STEP_GIT_FAILS: Final = "run commit-checks inside a git repository, or fix what git says"

# The untracked files that untracked lists before it counts the rest.
UNTRACKED_SHOWN: Final = 20

HELP: Final = f"""\
Usage: commit-checks COMMAND [ARGUMENT...]

Check what nothing but a commit can show, for the git hooks of pre-commit.

Commands:
  wrap-message FILE    Break the lines of each trailer of the message in FILE again, in place,
                       where one runs past {LINE_LENGTH_LIMIT} characters or ends with an article:
                       at a pause first, never after an article or a possessive,
                       and never inside a code span or a quoted text that fits in a line.
  add-session-trailer FILE
                       Add Session: and the UUID of {SESSION_VARIABLE} to the trailers
                       of the message in FILE, in place, before the trailers that name a person,
                       as Co-Authored-By; nothing where the variable holds no UUID,
                       or a trailer names that session already.
  trailers FILE        Every trailer of the commit message in FILE is one that git parses,
                       and no blank line parts the trailers.
  line-length FILE     No line of the message in FILE runs past {LINE_LENGTH_LIMIT} characters,
                       apart from a line that holds a URL.
  imperative-mood FILE The subject starts with a verb in the imperative mood, as Add,
                       never with a word that ends with -ed, -ing or -s, as Added or Adds.
  blank-line FILE      A blank line parts the subject from the body.
  dashes FILE          No line holds an en or em dash, a curly quote or a guillemet.
  line-ends FILE       No line ends with an article or a possessive, as a, the or its.
  references [--exclude GLOB]... [--variable NAME=GLOB]... [--general-name NAME]...
                       No file of the index names a path that the commit renames or deletes.
                       CHANGELOG.md may keep the old names; --exclude GLOB leaves out more files.
                       A path right after the hash of a commit and a colon,
                       as 1a2b3c4:docs/old.md, names the file of that commit, so it may stay.
                       A path after ${{NAME}}/ counts from the folder that --variable gives NAME:
                       each part of GLOB up to its last * takes the folder at its place
                       above the file, so modules/* stands for modules/m in modules/m/tests.
                       A path after ~/ or ${{HOME}}/ names a file of the home,
                       not one of the repository,
                       unless --variable HOME=GLOB names the folder that mirrors the home.
                       A general file name of --general-name, as CLAUDE.local.md,
                       counts only as the end of a longer path, though no file of the index
                       has it now: a text uses it for any file of that name.
  temporary            The commit adds no temporary file, such as a .orig, .rej, .bak or .swp.
  untracked            List the untracked files, which the commit leaves out; never fails.
  file-format [--exclude GLOB]...
                       Each file that the commit adds or changes is UTF-8 without a BOM,
                       with LF line ends, no space or tab at the end of a line,
                       and a newline after its last line, with no blank line after it.
                       A link, a binary file, a file that is no UTF-8 text,
                       a .bat, .cmd, .ps1, .diff or .patch file,
                       and a file that .gitattributes marks -text or binary keep their bytes;
                       --exclude GLOB leaves out more files.
  file-format --fix [--] FILE...
                       Bring each FILE to the format, in place, with the same exceptions:
                       a file that keeps its bytes stays as it is, with a line on stderr.
                       A link stays, and the file that it points at changes.
  --help               Print this help.
  --version            Print the version.

Settings:
  {SESSION_VARIABLE}  The UUID of the session of Claude Code, which Claude Code sets
                          in the shell of each session; add-session-trailer writes it.

Exit codes:
  0   success
  10  CC_ERR_USAGE: a wrong command line, or a file that it cannot read or write
  20  CC_ERR_TRAILERS: a line that looks like a trailer is none that git parses
  30  CC_ERR_REFERENCES: a file names a path that the commit renames or deletes
  40  CC_ERR_TEMPORARY: the commit adds a temporary file
  50  CC_ERR_GIT: git failed, such as outside a repository
  60  CC_ERR_LINE_LENGTH: a line of the message is longer than {LINE_LENGTH_LIMIT} characters
  70  CC_ERR_FILE_FORMAT: a file that the commit adds or changes breaks the file format
  80  CC_ERR_MOOD: the subject starts with no verb in the imperative mood
  90  CC_ERR_BLANK_LINE: no blank line parts the subject from the body
  100 CC_ERR_DASHES: a line of the message holds a dash or a curly quote
  110 CC_ERR_LINE_ENDS: a line of the message ends with an article or a possessive
  141 the reader of stdout or of stderr stopped early, as head does
"""

# endregion Constants

# region Errors


class UsageError(Exception):
    """A command line that commit-checks cannot run."""


class GitError(Exception):
    """A git command that failed, with the words git printed and what to do next."""

    def __init__(self, message: str, next_step: str) -> None:
        """Keep the words of the failure and the next step.

        Parameters
        ----------
        message
            What went wrong, such as the words that git printed.
        next_step
            What the user does next, such as ``install git, or put it on PATH``.
        """
        super().__init__(message)
        self.next_step = next_step


# endregion Errors

# region git


def run_git(arguments: Sequence[str], stdin: bytes = b"", accepted: int = 0) -> bytes:
    """Run git and return what it prints on stdout.

    Parameters
    ----------
    arguments
        The arguments after ``git``.
    stdin
        What git reads on its stdin.
    accepted
        One more exit status that is no failure, besides 0.

    Returns
    -------
    bytes
        The stdout of git, as bytes, since a path may be in no encoding at all.

    Raises
    ------
    GitError
        When git is missing, fails or hangs.
    ValueError
        When arguments is empty.
    """
    if not arguments:
        message = f"arguments must name a git command, not {arguments!r}"

        raise ValueError(message)

    executable = shutil.which("git")

    if executable is None:
        message = "git is not on PATH"

        raise GitError(message, NEXT_STEP_NO_GIT)

    try:
        completed = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true], git by its full path, with an argv list
            [executable, *arguments],
            input=stdin,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        message = f"git {arguments[0]} took longer than {GIT_TIMEOUT_SECONDS} seconds"

        raise GitError(message, NEXT_STEP_GIT_HANGS) from error

    if completed.returncode not in {0, accepted}:
        words = completed.stderr.decode("utf-8", errors="replace").strip()
        message = words or f"git {arguments[0]} ended with {completed.returncode}"

        raise GitError(message, NEXT_STEP_GIT_FAILS)

    return completed.stdout


def git_fields(arguments: Sequence[str]) -> list[str]:
    """Run a git command with ``-z`` and return its fields, NUL by NUL.

    Parameters
    ----------
    arguments
        The arguments after ``git``, ``-z`` among them.

    Returns
    -------
    list[str]
        The fields, without the empty one after the last NUL.

    Raises
    ------
    ValueError
        When arguments is empty.
    """
    if not arguments:
        message = f"arguments must name a git command, not {arguments!r}"

        raise ValueError(message)

    output = run_git(arguments).decode("utf-8", errors="surrogateescape")

    return [field for field in output.split("\0") if field]


# endregion git

# region Message


@dataclass(frozen=True, slots=True)
class Comments:
    """How git marks the comments of a message, and whether it drops them."""

    prefix: str
    is_dropped: bool


def comments_of_commit() -> Comments:
    """Tell how git marks the comments of the commit at hand, and whether it drops them.

    Returns
    -------
    Comments
        The prefix of core.commentString or core.commentChar, else #,
        and whether git drops the comment lines: always under commit.cleanup strip,
        and under the default cleanup only when the commit opens an editor.
    """
    output = run_git(["config", "--get-regexp", COMMENT_SETTINGS], accepted=GIT_CONFIG_UNSET)
    settings: dict[str, str] = {}

    for line in output.decode("utf-8", errors="replace").split("\n"):
        key, _, value = line.partition(" ")
        if key:
            settings[key] = value

    prefix = settings.get("core.commentstring") or settings.get("core.commentchar") or "auto"
    cleanup = settings.get("commit.cleanup", "default")
    # git commit -m and -F keep the comment lines, and git tells the hooks by GIT_EDITOR.
    is_edited = os.environ.get("GIT_EDITOR") != NO_EDITOR

    # With auto, git takes a character that the message does not use, # first of all.
    return Comments(
        prefix=COMMENT_CHARACTER if prefix == "auto" else prefix,
        is_dropped=cleanup == "strip" or (cleanup == "default" and is_edited),
    )


def is_comment(line: str, comments: Comments) -> bool:
    """Tell whether git drops a line of a message as a comment.

    Parameters
    ----------
    line
        One line of the message.
    comments
        How git marks the comments, and whether it drops them.

    Returns
    -------
    bool
        True for a comment line that git drops.
    """
    # git drops every line that starts with the comment prefix,
    # such as the files of git status, which it writes as # and a tab.
    return comments.is_dropped and line.startswith(comments.prefix)


def read_message(message: Path, *, errors: str = "replace") -> str:
    """Read the file of a commit message as bytes, and decode them as UTF-8.

    Parameters
    ----------
    message
        The file of the commit message, as the commit-msg hook gets it.
    errors
        What the decode does with a byte that is no UTF-8: a check replaces it,
        and wrap-message keeps it as a surrogate, so that it writes the byte back.

    Returns
    -------
    str
        The text, with each carriage return where the file holds it.

    Raises
    ------
    UsageError
        When the file cannot be read: it is missing, a folder, or closed to this user.
    """
    try:
        # read_text would turn a lone carriage return into a newline, which git keeps in its line.
        content = message.read_bytes()
    except OSError as error:
        problem = (
            f"cannot read the message file {message}: {error.strerror or error};"
            " give the file that holds the message"
        )

        raise UsageError(problem) from error

    return content.decode("utf-8", errors=errors)


def message_lines(text: str, comments: Comments) -> list[tuple[int, str]]:
    """Return the lines of a message that git keeps, each with its number in the file.

    Parameters
    ----------
    text
        The message as the hook reads it, comments and the diff of --verbose included.
    comments
        How git marks the comments, and whether it drops them.

    Returns
    -------
    list[tuple[int, str]]
        The number of each line, from 1, and the line without the spaces at its end,
        for every line above the diff that is no comment.
    """
    scissors = f"{comments.prefix} {SCISSORS}"
    lines: list[tuple[int, str]] = []

    # git ends a line at a newline alone; splitlines would also end it
    # at a carriage return, a form feed or U+2028.
    for number, line in enumerate(text.split("\n"), start=1):
        if line == scissors:
            break
        if not is_comment(line, comments):
            lines.append((number, line.rstrip()))

    return lines


def kept_lines(text: str, comments: Comments) -> list[str]:
    """Return the lines of a message that git keeps.

    Parameters
    ----------
    text
        The message as the hook reads it, comments and the diff of --verbose included.
    comments
        How git marks the comments, and whether it drops them.

    Returns
    -------
    list[str]
        The lines without comments, without the diff, and without blank lines at the end.
    """
    lines = [line for _, line in message_lines(text, comments)]

    while lines and not lines[-1]:
        lines.pop()

    return lines


# endregion Message

# region Trailers


def paragraphs(lines: Sequence[str]) -> list[list[str]]:
    """Split lines into paragraphs at the blank lines.

    Parameters
    ----------
    lines
        The lines of a message.

    Returns
    -------
    list[list[str]]
        Each paragraph, with at least one line.
    """
    groups: list[list[str]] = [[]]

    for line in lines:
        if line.strip():
            groups[-1].append(line)
        elif groups[-1]:
            groups.append([])

    return [group for group in groups if group]


def is_continuation(line: str) -> bool:
    """Tell whether a line goes on with the trailer above it, by its indent.

    Parameters
    ----------
    line
        One line of a paragraph.

    Returns
    -------
    bool
        True when the line opens with a space or a tab.
    """
    return line[:1].isspace()


def trailer_key(line: str) -> str:
    """Return the key of a trailer line, in lower case.

    Parameters
    ----------
    line
        A line such as ``Why: the reason``.

    Returns
    -------
    str
        The key, such as ``why``.
    """
    return line.split(":", 1)[0].lower()


def trailer_share(paragraph: Sequence[str]) -> tuple[int, int]:
    """Count the lines of a paragraph that look like trailers.

    Parameters
    ----------
    paragraph
        The lines of one paragraph.

    Returns
    -------
    tuple[int, int]
        The lines that look like trailers, and all lines but the continuations.
    """
    heads = [line for line in paragraph if not is_continuation(line)]
    trailers = [line for line in heads if TRAILER_LINE_PATTERN.match(line)]

    return len(trailers), len(heads)


def parsed_keys(lines: Sequence[str]) -> list[str]:
    """Return the keys of the trailers that git parses from a message, in their order.

    Parameters
    ----------
    lines
        The kept lines of the message.

    Returns
    -------
    list[str]
        The key of each trailer, in lower case.
    """
    # git log reads the trailers of a commit without the divider of a patch.
    message = "\n".join(lines) + "\n"
    stdin = message.encode("utf-8", errors="surrogateescape")
    output = run_git(["interpret-trailers", "--parse", "--no-divider"], stdin=stdin)

    trailers = output.decode("utf-8", errors="replace").split("\n")

    return [trailer_key(line) for line in trailers if line]


def unparsed_lines(paragraph: Sequence[str], keys: Sequence[str]) -> list[str]:
    """Return the lines of the last paragraph that git takes for no trailer.

    Parameters
    ----------
    paragraph
        The last paragraph of the message.
    keys
        The keys of the trailers that git parsed, in their order.

    Returns
    -------
    list[str]
        Each line that is neither a parsed trailer nor its continuation.
    """
    remaining = list(keys)
    lines: list[str] = []

    for line in paragraph:
        if is_continuation(line):
            continue
        if TRAILER_LINE_PATTERN.match(line) and remaining and remaining[0] == trailer_key(line):
            remaining.pop(0)
        else:
            lines.append(line)

    return lines


def check_trailers(message: Path) -> list[str]:
    """Find the lines of a message that look like trailers but are none that git parses.

    Parameters
    ----------
    message
        The file of the commit message, as the commit-msg hook gets it.

    Returns
    -------
    list[str]
        One finding per line.
    """
    lines = kept_lines(read_message(message), comments_of_commit())
    # The first paragraph is the subject, which carries no trailer.
    body = paragraphs(lines)[1:]

    if not body:
        return []

    findings: list[str] = []

    # A paragraph of trailers before the last one is lost: git reads the last paragraph alone.
    for block in body[:-1]:
        trailers, heads = trailer_share(block)
        if trailers and trailers == heads:
            findings.append(f"a blank line parts this trailer from the last paragraph: {block[0]}")

    # Prose may hold a line such as "Note: x",
    # but a paragraph of trailers holds at least as many trailers as other lines.
    trailers, heads = trailer_share(body[-1])

    if trailers and trailers >= heads - trailers:
        findings.extend(
            f"git takes this line for no trailer: {line}"
            for line in unparsed_lines(body[-1], parsed_keys(lines))
        )

    return findings


# endregion Trailers

# region Line length


def long_lines(lines: Sequence[tuple[int, str]]) -> list[str]:
    """Find the lines that are longer than LINE_LENGTH_LIMIT characters and hold no URL.

    Parameters
    ----------
    lines
        The number of each line in the file of the message, and the line.

    Returns
    -------
    list[str]
        One finding per line, with its number and its length.
    """
    # len counts characters, so a letter of two or more bytes in UTF-8 counts once.
    return [
        f"line {number} has {len(line)} characters: {line}"
        for number, line in lines
        if len(line) > LINE_LENGTH_LIMIT and not URL_PATTERN.search(line)
    ]


# endregion Line length

# region Message rules


def subject_index(lines: Sequence[tuple[int, str]]) -> int | None:
    """Return the place of the subject among the lines of a message.

    Parameters
    ----------
    lines
        The number of each line in the file of the message, and the line.

    Returns
    -------
    int | None
        The place of the first line that holds text, since git drops the blank lines before it,
        or None for a message without text.
    """
    return next((place for place, (_, line) in enumerate(lines) if line.strip()), None)


def mood_findings(lines: Sequence[tuple[int, str]]) -> list[str]:
    """Find a subject that starts with no verb in the imperative mood.

    Parameters
    ----------
    lines
        The number of each line in the file of the message, and the line.

    Returns
    -------
    list[str]
        At most one finding, with the word and the subject.
    """
    place = subject_index(lines)

    if place is None:
        return []

    number, line = lines[place]
    match = MOOD_PATTERN.match(line)

    if match is None:
        return []

    return [f"line {number} starts with {match.group()}, no verb in the imperative mood: {line}"]


def blank_line_findings(lines: Sequence[tuple[int, str]]) -> list[str]:
    """Find a line of text right after the subject, which git would join to the subject.

    Parameters
    ----------
    lines
        The number of each line in the file of the message, and the line.

    Returns
    -------
    list[str]
        At most one finding, with the line after the subject.
    """
    place = subject_index(lines)

    if place is None or place + 1 >= len(lines):
        return []

    number, line = lines[place + 1]

    if not line.strip():
        return []

    return [f"line {number} follows the subject with no blank line between them: {line}"]


def dash_findings(lines: Sequence[tuple[int, str]]) -> list[str]:
    """Find the lines that hold a dash, a curly quote or a guillemet.

    Parameters
    ----------
    lines
        The number of each line in the file of the message, and the line.

    Returns
    -------
    list[str]
        One finding per line, with the name of the first such character.
    """
    return [
        f"line {number} holds the {unicodedata.name(match.group()).lower()}: {line}"
        for number, line in lines
        if (match := DASH_PATTERN.search(line))
    ]


def line_end_findings(lines: Sequence[tuple[int, str]]) -> list[str]:
    """Find the lines that end with an article or a possessive.

    Parameters
    ----------
    lines
        The number of each line in the file of the message, and the line.

    Returns
    -------
    list[str]
        One finding per line, with the word at its end.
    """
    return [
        f"line {number} ends with {match.group(1)}: {line}"
        for number, line in lines
        if (match := LINE_END_WORD_PATTERN.search(line))
    ]


@dataclass(frozen=True, slots=True)
class MessageRule:
    """A rule over the lines of a message as git keeps them: its check, its code and its advice.

    A command of a rule is the pattern Strategy: one runner takes the check as a value.
    """

    name: str
    find: Callable[[Sequence[tuple[int, str]]], list[str]]
    status: int
    advice: tuple[str, ...]


# endregion Message rules

# region Wrap


def split_tokens(value: str) -> list[tuple[str, str]]:
    """Split the value of a trailer into its tokens, each with the space before it.

    Parameters
    ----------
    value
        The trailer as one line, its key first.

    Returns
    -------
    list[tuple[str, str]]
        Each token and the space before it, empty for the first,
        so that joining them gives the value without the spaces at its end.
    """
    parts: list[tuple[str, str]] = []
    end = 0

    for match in TOKEN_PATTERN.finditer(value):
        parts.append((value[end : match.start()], match.group()))
        end = match.end()

    return parts


def split_long_spans(
    parts: Sequence[tuple[str, str]], places: AbstractSet[int]
) -> list[tuple[str, str]]:
    """Split each span of code or of quoted text at the given places into its words.

    Parameters
    ----------
    parts
        The tokens, each with the space before it.
    places
        The places of the tokens to split, as those of a line past the limit.

    Returns
    -------
    list[tuple[str, str]]
        The tokens, with each span at the places split at the spaces inside it.
    """
    result: list[tuple[str, str]] = []

    for place, (separator, token) in enumerate(parts):
        if place not in places or " " not in token:
            result.append((separator, token))
            continue
        end = 0
        for word_place, match in enumerate(re.finditer(r"\S+", token)):
            result.append(
                (separator if word_place == 0 else token[end : match.start()], match.group())
            )
            end = match.end()

    return result


def break_kind(parts: Sequence[tuple[str, str]], place: int) -> str | None:
    """Tell whether a line may break before a token, and how strong the pause there is.

    Parameters
    ----------
    parts
        The tokens of a trailer, each with the space before it, its key first.
    place
        The place of the token, from 1.

    Returns
    -------
    str | None
        ``sentence`` after the end of a sentence, ``clause`` after a semicolon or a colon,
        ``comma`` after a comma, ``conjunction`` before a conjunction or a relative pronoun,
        ``preposition`` before a preposition, ``plain`` at any other single space,
        such as the one inside "in which", where the pause stands before both words,
        and None where no break may stand: at a space that is no single space,
        right after the key, and after an article or a possessive, by the test of line-ends.

    Raises
    ------
    ValueError
        When place is no place of a token after the first.
    """
    if not 1 <= place < len(parts):
        message = f"place must be a place of parts after the first, not {place} of {len(parts)}"

        raise ValueError(message)

    separator, token = parts[place]
    previous = parts[place - 1][1]

    if separator != " " or place == 1 or LINE_END_WORD_PATTERN.search(f" {previous}"):
        return None

    word_before = previous.lstrip("([\"'`").lower()
    # A name such as println! or %G? goes on in lower case, and ends no sentence.
    is_name = previous.endswith(("!", "?")) and token[0].islower()

    if SENTENCE_END_PATTERN.search(previous) and word_before not in ABBREVIATIONS and not is_name:
        return "sentence"

    if previous.endswith(CLAUSE_ENDINGS):
        return "clause"

    if previous.endswith(","):
        return "comma"

    match = WORD_PATTERN.match(token.lstrip("(\"'`"))
    # "in which" and "so that" open with their first word, so the pause stands before it.
    is_inside_phrase = word_before in PREPOSITIONS | CONJUNCTIONS
    word = match.group().lower() if match and not is_inside_phrase else ""

    if word in CONJUNCTIONS:
        return "conjunction"

    return "preposition" if word in PREPOSITIONS else "plain"


def line_width(parts: Sequence[tuple[str, str]], start: int, end: int) -> int:
    """Count the characters of the line that holds some tokens of a trailer.

    Parameters
    ----------
    parts
        The tokens, each with the space before it.
    start
        The place of the first token of the line.
    end
        The place after its last token.

    Returns
    -------
    int
        The characters, the indent of a continued line among them.
    """
    indent = 0 if start == 0 else len(CONTINUATION_INDENT)
    tail = sum(len(separator) + len(token) for separator, token in parts[start + 1 : end])

    return indent + len(parts[start][1]) + tail


def best_breaks(parts: Sequence[tuple[str, str]]) -> list[int]:
    """Choose where the lines of a trailer break.

    A line always ends at the end of a sentence. Of the layouts that keep this,
    one with fewer characters past LINE_LENGTH_LIMIT wins, so a token too long for any line,
    as a URL, stands alone on its line; then one with fewer breaks of the worst kind
    of COSTLY_BREAKS, then of the next one, and so on.
    Of two equal pauses, the later one that fits ends the line.
    The widths of the lines never count: a line ends at a pause, also where more words would fit.

    Parameters
    ----------
    parts
        The tokens of a trailer, each with the space before it, its key first.

    Returns
    -------
    list[int]
        The place of the first token of each line after the first.
    """
    count = len(parts)
    kinds = [None, *(break_kind(parts, place) for place in range(1, count))]
    # For each end, the cost of the best layout of the tokens before it, and its breaks:
    # the characters past the limit, then the breaks of each kind of COSTLY_BREAKS.
    best: dict[int, tuple[tuple[int, ...], list[int]]] = {0: ((0,) * (1 + len(COSTLY_BREAKS)), [])}

    for end in range(1, count + 1):
        tail = 0
        has_break_inside = False
        # From the last start down, so the width grows by one token at each step.
        # A line past the limit that holds a place to break is never the best:
        # a break there leaves fewer characters past the limit, so no longer line need be tried.
        for start in range(end - 1, -1, -1):
            if start < end - 1:
                tail += len(parts[start + 1][0]) + len(parts[start + 1][1])
                has_break_inside = has_break_inside or kinds[start + 1] is not None
            width = (0 if start == 0 else len(CONTINUATION_INDENT)) + len(parts[start][1]) + tail

            if width > LINE_LENGTH_LIMIT and has_break_inside:
                break
            if start > 0 and kinds[start] is None:
                continue
            costs, breaks = best[start]
            step = (
                max(0, width - LINE_LENGTH_LIMIT),
                *(int(kinds[start] == kind) for kind in COSTLY_BREAKS),
            )
            cost = tuple(map(operator.add, costs, step))
            # The latest start wins a tie, so a line goes on to the last of two equal pauses.
            if end not in best or cost < best[end][0]:
                best[end] = (cost, [*breaks, start] if start > 0 else breaks)
            # A line that started earlier would run over the end of a sentence.
            if kinds[start] == "sentence":
                break

    return best[count][1]


def wrap_trailer(lines: Sequence[str]) -> list[str]:
    """Break the lines of one trailer again, at the pauses of its text.

    Parameters
    ----------
    lines
        The line of the key and its continued lines.

    Returns
    -------
    list[str]
        The new lines, which hold the same text as git unfolds it,
        each break and the spaces and tabs at the start of a continued line as one space.

    Raises
    ------
    ValueError
        When lines is empty.
    """
    if not lines:
        message = "lines must hold the line of a trailer, not []"

        raise ValueError(message)

    # git goes on with a trailer only on a line that opens with a space or a tab.
    if any(not line.startswith(tuple(GIT_INDENT_CHARACTERS)) for line in lines[1:]):
        return list(lines)

    value = lines[0] + "".join(" " + line.lstrip(GIT_INDENT_CHARACTERS) for line in lines[1:])
    parts = split_tokens(value)
    starts = [0, *best_breaks(parts)]
    ends = [*starts[1:], len(parts)]

    # A span stays whole wherever a layout keeps its line within the limit;
    # where it cannot, as after the key or an article, where no break may stand,
    # the span breaks at its own spaces, and the layout runs again.
    places = {
        place
        for start, end in zip(starts, ends, strict=True)
        if line_width(parts, start, end) > LINE_LENGTH_LIMIT
        for place in range(start, end)
    }

    if any(" " in parts[place][1] for place in places):
        parts = split_long_spans(parts, places)
        starts = [0, *best_breaks(parts)]
        ends = [*starts[1:], len(parts)]

    new_lines: list[str] = []

    # A break takes the place of the single space before the first token of its line.
    for start, end in zip(starts, ends, strict=True):
        text = parts[start][1] + "".join(
            f"{space}{token}" for space, token in parts[start + 1 : end]
        )
        new_lines.append(text if start == 0 else f"{CONTINUATION_INDENT}{text}")

    return new_lines


def breaks_a_line_rule(lines: Sequence[str]) -> bool:
    """Tell whether a line of a trailer is too long or ends with an article or a possessive.

    Parameters
    ----------
    lines
        The lines of a trailer.

    Returns
    -------
    bool
        True when one of them breaks a rule that line-length or line-ends holds,
        by the same tests: a long line that holds a URL passes, as line-length passes it.
    """
    return any(
        (len(line) > LINE_LENGTH_LIMIT and not URL_PATTERN.search(line))
        or LINE_END_WORD_PATTERN.search(line)
        for line in lines
    )


def last_paragraph(lines: Sequence[tuple[int, str]]) -> list[tuple[int, str]]:
    """Return the last paragraph of a message, where the trailers stand, but never its subject.

    Parameters
    ----------
    lines
        The number of each line in the file of the message, and the line.

    Returns
    -------
    list[tuple[int, str]]
        The lines of the last paragraph, or none where it holds the subject,
        since git reads no trailer there.
    """
    end = len(lines)

    while end > 0 and not lines[end - 1][1].strip():
        end -= 1

    start = end

    while start > 0 and lines[start - 1][1].strip():
        start -= 1

    if start <= (subject_index(lines) or 0):
        return []

    return list(lines[start:end])


def trailer_runs(
    paragraph: Sequence[tuple[int, str]], keys: Sequence[str]
) -> list[list[tuple[int, str]]]:
    """Return the lines of each trailer that git parses: the line of its key and those it goes on.

    Parameters
    ----------
    paragraph
        The last paragraph, each line with its number in the file.
    keys
        The keys of the trailers that git parsed, in their order, in lower case.

    Returns
    -------
    list[list[tuple[int, str]]]
        Each trailer, as unparsed_lines tells a trailer from a line that git takes for none.
    """
    remaining = list(keys)
    runs: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] | None = None

    for number, line in paragraph:
        if is_continuation(line):
            if current is not None:
                current.append((number, line))
            continue
        current = None
        if TRAILER_LINE_PATTERN.match(line) and remaining and remaining[0] == trailer_key(line):
            remaining.pop(0)
            current = [(number, line)]
            runs.append(current)

    return runs


def wrap_text(text: str, comments: Comments, keys: Sequence[str]) -> tuple[str, list[str]]:
    """Break again each trailer of a message whose line is too long or ends with an article.

    Parameters
    ----------
    text
        The message as the hook reads it, comments and the diff of --verbose included.
    comments
        How git marks the comments, and whether it drops them.
    keys
        The keys of the trailers that git parses from the message, in lower case.

    Returns
    -------
    tuple[str, list[str]]
        The message, with each other byte where it was, and the keys of the trailers that changed.
    """
    raw_lines = text.split("\n")
    wrapped: list[str] = []

    # From the last trailer up, so that a new count of lines moves no number above it.
    for run in reversed(trailer_runs(last_paragraph(message_lines(text, comments)), keys)):
        numbers = [number for number, _ in run]
        lines = [line for _, line in run]
        # A comment between the lines of a trailer keeps the trailer as it is.
        if numbers != list(range(numbers[0], numbers[0] + len(numbers))):
            continue
        if not breaks_a_line_rule(lines) or IDENTITY_PATTERN.search(lines[-1]):
            continue
        new_lines = wrap_trailer(lines)
        if new_lines != lines:
            raw_lines[numbers[0] - 1 : numbers[-1]] = new_lines
            wrapped.insert(0, lines[0].split(":", 1)[0])

    return "\n".join(raw_lines), wrapped


def wrap_message(message: Path) -> list[str]:
    """Break again, in place, each trailer of a message file whose line breaks a rule.

    Parameters
    ----------
    message
        The file of the commit message, as the commit-msg hook gets it.

    Returns
    -------
    list[str]
        The keys of the trailers that changed.

    Raises
    ------
    UsageError
        When the file cannot be written.
    """
    # Each byte that is no UTF-8 goes back as it was.
    text = read_message(message, errors="surrogateescape")
    comments = comments_of_commit()
    new_text, wrapped = wrap_text(text, comments, parsed_keys(kept_lines(text, comments)))

    if not wrapped:
        return []

    try:
        message.write_bytes(new_text.encode("utf-8", errors="surrogateescape"))
    except OSError as error:
        problem = f"cannot write the message file {message}: {error.strerror or error}"

        raise UsageError(problem) from error

    return wrapped


# endregion Wrap

# region Session


def session_id_of(environment: Mapping[str, str]) -> str | None:
    """Return the UUID of the session of Claude Code that makes the commit, where one does.

    Parameters
    ----------
    environment
        The environment of the hook, as os.environ.

    Returns
    -------
    str | None
        The value of CLAUDE_CODE_SESSION_ID where it is a UUID in lower case;
        None where it is unset, empty or no UUID, as in the terminal of the user.
    """
    value = environment.get(SESSION_VARIABLE, "")

    return value if SESSION_ID_PATTERN.fullmatch(value) else None


def names_the_session(paragraph: Sequence[str], session_id: str) -> bool:
    """Tell whether a paragraph of trailers holds a Session trailer that names a session.

    Parameters
    ----------
    paragraph
        The lines of the last paragraph of the message.
    session_id
        The UUID of the session, in lower case.

    Returns
    -------
    bool
        True where a line reads Session: and that UUID, with the key in any case.

    Raises
    ------
    ValueError
        When session_id is no UUID in lower case.
    """
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        message = f"session_id: no UUID in lower case: {session_id!r}"

        raise ValueError(message)

    return any(
        TRAILER_LINE_PATTERN.match(line)
        and trailer_key(line) == SESSION_KEY.lower()
        and line.split(":", 1)[1].strip() == session_id
        for line in paragraph
    )


def session_line_number(paragraph: Sequence[tuple[int, str]]) -> int:
    """Return the number of the line before which Session goes in a paragraph of trailers.

    Parameters
    ----------
    paragraph
        The last paragraph of the message, each line with its number in the file.

    Returns
    -------
    int
        The number of the first line of the trailers that name a person at the end
        of the paragraph, as Co-Authored-By, so that they stay last;
        where none stands there, the number after the last line of the paragraph.

    Raises
    ------
    ValueError
        When paragraph holds no line.
    """
    if not paragraph:
        message = f"paragraph: no line: {paragraph!r}"

        raise ValueError(message)

    first = len(paragraph)

    # From the last line up, past each trailer that names a person and the lines it goes on.
    for index in range(len(paragraph) - 1, -1, -1):
        line = paragraph[index][1]

        if is_continuation(line):
            continue
        if not (TRAILER_LINE_PATTERN.match(line) and trailer_key(line) in ATTRIBUTION_KEYS):
            break
        first = index

    return paragraph[first][0] if first < len(paragraph) else paragraph[-1][0] + 1


def add_session_text(text: str, comments: Comments, session_id: str) -> str | None:
    """Add Session: and the UUID of a session to the trailers of a message.

    Parameters
    ----------
    text
        The message as the hook reads it, comments and the diff of --verbose included.
    comments
        How git marks the comments, and whether it drops them.
    session_id
        The UUID of the session, in lower case.

    Returns
    -------
    str | None
        The message with the trailer, each other byte where it was;
        None where a trailer names the session already,
        or where the message holds no line, which git refuses anyway.

    Raises
    ------
    ValueError
        When session_id is no UUID in lower case.
    """
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        message = f"session_id: no UUID in lower case: {session_id!r}"

        raise ValueError(message)

    lines = message_lines(text, comments)
    filled = [number for number, line in lines if line]

    if not filled:
        return None

    paragraph = last_paragraph(lines)
    trailers, heads = trailer_share([line for _, line in paragraph])
    trailer = f"{SESSION_KEY}: {session_id}"

    # The test of check_trailers: a paragraph of trailers holds as many trailers as other lines,
    # so a block that git cannot parse still takes the line, and its finding stays as it was.
    if trailers and trailers >= heads - trailers:
        if names_the_session([line for _, line in paragraph], session_id):
            return None

        number = session_line_number(paragraph)
        new_lines = [trailer]
    else:
        number = filled[-1] + 1
        new_lines = ["", trailer]

    raw_lines = text.split("\n")
    # The new lines end as the line above them does, with a carriage return or without.
    ending = "\r" if raw_lines[number - 2].endswith("\r") else ""
    raw_lines[number - 1 : number - 1] = [f"{line}{ending}" for line in new_lines]

    return "\n".join(raw_lines)


def add_session_trailer(message: Path, session_id: str) -> bool:
    """Add Session: and the UUID of a session to the trailers of a message file, in place.

    Parameters
    ----------
    message
        The file of the commit message, as the commit-msg hook gets it.
    session_id
        The UUID of the session, in lower case.

    Returns
    -------
    bool
        True where the file changed; False where a trailer names the session already.

    Raises
    ------
    ValueError
        When session_id is no UUID in lower case.
    UsageError
        When the file cannot be read or written.
    """
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        problem = f"session_id: no UUID in lower case: {session_id!r}"

        raise ValueError(problem)

    # Each byte that is no UTF-8 goes back as it was.
    text = read_message(message, errors="surrogateescape")
    new_text = add_session_text(text, comments_of_commit(), session_id)

    if new_text is None:
        return False

    try:
        message.write_bytes(new_text.encode("utf-8", errors="surrogateescape"))
    except OSError as error:
        problem = f"cannot write the message file {message}: {error.strerror or error}"

        raise UsageError(problem) from error

    return True


# endregion Session

# region References


@dataclass(frozen=True, slots=True)
class Move:
    """A path that a commit renames or deletes."""

    old: str
    new: str | None

    def what_happens(self) -> str:
        """Say what the commit does to the old path.

        Returns
        -------
        str
            Such as ``renames to docs/new.md``, or ``deletes``.
        """
        return f"renames to {self.new}" if self.new else "deletes"


@dataclass(frozen=True, slots=True)
class FolderVariable:
    """A variable that stands for a folder of the repository, as --variable NAME=GLOB names it."""

    name: str
    folder_glob: str


@dataclass(frozen=True, slots=True)
class ReferenceOptions:
    """The options of the references command."""

    excludes: tuple[str, ...]
    variables: tuple[FolderVariable, ...]
    # The file names of --general-name, which count only as part of a whole path.
    general_names: frozenset[str] = frozenset()


def staged_moves() -> list[Move]:
    """Return the paths that the staged commit renames or deletes.

    Returns
    -------
    list[Move]
        Each rename and each deletion of the index against HEAD.
    """
    # diff.relative = true would leave out each change outside the current folder.
    fields = git_fields(["diff", "--cached", "--no-relative", "--name-status", "-M", "-z"])
    moves: list[Move] = []
    position = 0

    while position < len(fields):
        status = fields[position]
        # A rename or a copy gives two paths, the other changes one.
        if status.startswith(("R", "C")):
            if status.startswith("R"):
                moves.append(Move(fields[position + 1], fields[position + 2]))
            position += 3
        else:
            if status == "D":
                moves.append(Move(fields[position + 1], None))
            position += 2

    return moves


def ere_pattern(name: str, *, is_dot_after: bool = True) -> str:
    """Return a pattern for git grep that finds a path or a name standing alone.

    Parameters
    ----------
    name
        A path, such as ``docs/old.md``, or a file name.
    is_dot_after
        Whether a dot may follow the name, as the full stop of a sentence;
        a path that took an extension takes none, since the dot opens its new name.

    Returns
    -------
    str
        An extended regular expression for ``git grep -E``.

    Raises
    ------
    ValueError
        When name is empty.
    """
    if not name:
        message = f"name must hold a path or a name, not {name!r}"

        raise ValueError(message)

    # Python 3.11 and older take no backslash inside the braces of an f-string.
    escaped = ERE_SPECIAL_PATTERN.sub(r"\\\1", name)
    after = NAME_AFTER if is_dot_after else NAME_AFTER_WITHOUT_DOT

    return f"{NAME_BEFORE}{escaped}{after}"


def took_extension(move: Move, indexed_paths: set[str]) -> bool:
    """Tell whether the index holds the old path of a move with an extension added.

    A program renamed from ``bin/tool`` to ``bin/tool.sh`` keeps ``tool`` as its command,
    which an install links without the extension, so a mention of ``tool`` stays true.

    Parameters
    ----------
    move
        The rename or the deletion.
    indexed_paths
        The paths that the index holds after the commit.

    Returns
    -------
    bool
        True when a path of the index is the old path, a dot and a name without a slash.
    """
    prefix = f"{move.old}."

    return any(
        path.startswith(prefix) and "/" not in path[len(prefix) :] for path in indexed_paths
    )


def names_of(
    move: Move,
    indexed_names: set[str],
    *,
    has_extension: bool,
    general_names: AbstractSet[str] = frozenset(),
) -> list[str]:
    """Return what a reference to the old path of a move can say.

    Parameters
    ----------
    move
        The rename or the deletion.
    indexed_names
        The file names that the index still holds after the commit.
    has_extension
        Whether the old path took an extension, so that its file name lives on.
    general_names
        The general file names, which a text uses for any file of that name,
        as ``CLAUDE.local.md``, so that the name alone never means the old file.

    Returns
    -------
    list[str]
        The old path, and its file name when no file of the index still has that name,
        the path took no extension, and general_names leaves the name out.
        A path at the top that general_names holds is that name alone, so it gives nothing.
    """
    if move.old in general_names:
        return []

    names = [move.old]
    name = PurePosixPath(move.old).name
    is_own_name = name not in indexed_names and name not in general_names

    if name != move.old and is_own_name and not has_extension:
        names.append(name)

    return names


def folder_of_variable(folder_glob: str, file_path: str) -> str | None:
    """Return the folder that a variable stands for in a file, from the glob of --variable.

    Each part of the glob up to its last wildcard matches the folder at its place
    above the file, and the parts after it stay as written:
    ``modules/*/home`` gives ``modules/m/home`` in ``modules/m/tests/x.bats``.

    Parameters
    ----------
    folder_glob
        The glob, from the top of the repository, such as ``modules/*``.
    file_path
        The path of the file that holds the line, from the top of the repository.

    Returns
    -------
    str | None
        The folder, or None where the folders of the file do not match the glob.

    Raises
    ------
    ValueError
        When folder_glob or file_path is empty.
    """
    if not folder_glob or not file_path:
        message = (
            f"folder_glob and file_path must hold paths, not {folder_glob!r} and {file_path!r}"
        )

        raise ValueError(message)

    glob_parts = folder_glob.split("/")
    folders = file_path.split("/")[:-1]
    wildcards = [place for place, part in enumerate(glob_parts) if WILDCARD_PATTERN.search(part)]
    matched_count = wildcards[-1] + 1 if wildcards else 0

    if matched_count > len(folders):
        return None

    # fnmatch takes one part at a time, so a * never crosses a slash.
    taken = folders[:matched_count]
    pairs = zip(taken, glob_parts[:matched_count], strict=True)

    if not all(itertools.starmap(fnmatch.fnmatchcase, pairs)):
        return None

    return "/".join([*taken, *glob_parts[matched_count:]])


def folders_of_variables(variables: Sequence[FolderVariable], file_path: str) -> dict[str, str]:
    """Return the folder that each variable of --variable stands for in a file.

    Parameters
    ----------
    variables
        The variables of --variable.
    file_path
        The path of the file that holds the line, from the top of the repository.

    Returns
    -------
    dict[str, str]
        The folder of each variable whose glob the folders of the file match.

    Raises
    ------
    ValueError
        When file_path is empty.
    """
    if not file_path:
        message = f"file_path must hold a path, not {file_path!r}"

        raise ValueError(message)

    return {
        variable.name: folder
        for variable in variables
        if (folder := folder_of_variable(variable.folder_glob, file_path)) is not None
    }


def paths_of_variables(
    text: str, head: int, start: int, end: int, variable_folders: Mapping[str, str]
) -> list[str]:
    """Return the paths that the variables of --variable make of a path in a line.

    Parameters
    ----------
    text
        The line.
    head
        Where the path starts, as the walk back over its characters finds it.
    start
        Where the name at the end of the path starts.
    end
        Where that name ends.
    variable_folders
        The folder that each variable of --variable stands for in the file of the line.

    Returns
    -------
    list[str]
        For each slash before the name that a known variable stands right before,
        the folder of the variable joined with the rest of the path, normalized.

    Raises
    ------
    ValueError
        When head, start and end are no places of text in their order.
    """
    if not 0 <= head <= start <= end <= len(text):
        message = (
            "head, start and end must be places of text in order,"
            f" not {head}, {start} and {end} of {len(text)}"
        )

        raise ValueError(message)

    if not variable_folders:
        return []

    paths: list[str] = []

    for slash in range(head, start):
        folder = variable_folders.get(variable_before_slash(text, slash) or "")
        if folder is not None:
            # normpath folds a ../ after the variable, as in ${MODULE_DIRECTORY}/../m/x.py.
            paths.append(posixpath.normpath(f"{folder}{text[slash:end]}"))

    return paths


def variable_before_slash(text: str, slash: int) -> str | None:
    """Return the name of the variable that stands right before a slash of a path.

    Parameters
    ----------
    text
        The line.
    slash
        A place in the line.

    Returns
    -------
    str | None
        The name, as NAME of ``${NAME}/``, ``$NAME/``, ``$(NAME)/`` or ``{NAME}/``,
        and HOME for a ``~/`` that opens a path, as the shell reads it;
        None where no slash stands at the place, or no variable stands before it.

    Raises
    ------
    ValueError
        When slash is no place of text.
    """
    if not 0 <= slash < len(text):
        message = f"slash must be a place of text, not {slash} of {len(text)}"

        raise ValueError(message)

    if text[slash] != "/":
        return None

    # A ~ after a letter of a path, as in a~/x, is a part of the name of a folder.
    is_tilde = text[slash - 1 : slash] == "~"
    if is_tilde and (slash == 1 or not PATH_CHARACTER.fullmatch(text[slash - 2])):
        return HOME_VARIABLE

    # The walk back stops at the brace of ${NAME}, but takes the letters of $NAME,
    # so the slash after a variable lies at the head of the path or after it.
    opener = max(text.rfind("$", 0, slash), text.rfind("{", 0, slash))
    variable = (
        VARIABLE_BEFORE_SLASH_PATTERN.fullmatch(text, opener, slash) if opener >= 0 else None
    )

    if variable is None:
        return None

    return next(group for group in variable.groups() if group)


def follows_a_commit(text: str, start: int) -> bool:
    """Tell whether a name in a line belongs to a path that the text cites from a commit.

    ``1a2b3c4:docs/old.md`` names the file as that commit holds it,
    so the citation stays true after a later commit renames or deletes the file.

    Parameters
    ----------
    text
        The line.
    start
        Where the name starts in the line.

    Returns
    -------
    bool
        True where the path that holds the name comes right after the hash of a commit
        and a colon.

    Raises
    ------
    ValueError
        When start is no place of text.
    """
    if not 0 <= start <= len(text):
        message = f"start must be a place of text, not {start} of {len(text)}"

        raise ValueError(message)

    # The search ends at start, so the end of the pattern stands right before the name.
    return CITATION_LEAD_PATTERN.search(text, 0, start) is not None


def ends_an_indexed_path(
    text: str,
    start: int,
    name: str,
    indexed_paths: AbstractSet[str],
    variable_folders: Mapping[str, str],
) -> bool:
    """Tell whether a name in a line ends a longer path that the index holds.

    Parameters
    ----------
    text
        The line.
    start
        Where the name starts in the line.
    name
        The old path, or its file name.
    indexed_paths
        The paths that the index holds after the commit.
    variable_folders
        The folder that each variable of --variable stands for in the file of the line.

    Returns
    -------
    bool
        True where a slash stands before the name, and the path that it ends
        is a path of the index, as a whole, from any slash before the name on,
        or after a variable of --variable, from the folder of the variable.

    Raises
    ------
    ValueError
        When name is empty, or does not stand in text at start.
    """
    if not name or start < 0 or not text.startswith(name, start):
        message = f"name must stand in text at start, not {name!r} at {start}"

        raise ValueError(message)

    if start == 0 or text[start - 1] != "/":
        return False

    head = start - 1
    while head > 0 and PATH_CHARACTER.fullmatch(text[head - 1]):
        head -= 1

    end = start + len(name)
    path = text[head:end]
    # The path of the index may start at any slash of the text: after ./, after a variable
    # of the root, as in "${ROOT}/modules/m/x.py" or $(ROOT)/modules/m/x.py,
    # or after the folder above the repository. A tail that the index holds is a file
    # after the commit, longer than the name, so the line names that file and not the old path.
    tails = (path[slash + 1 :] for slash in range(start - 1 - head) if path[slash] == "/")

    if path in indexed_paths or any(tail in indexed_paths for tail in tails):
        return True

    # A path after ~/ or $HOME/ names a file of the home, as ~/.claude/settings.json does,
    # which no file of the repository is, unless --variable HOME=GLOB names its mirror.
    variables = {variable_before_slash(text, slash) for slash in range(head, start)}

    if HOME_VARIABLE in variables and HOME_VARIABLE not in variable_folders:
        return True

    # Only --variable tells what a variable holds: any other may stand for the root,
    # so "${ROOT}/scripts/x.py" keeps naming scripts/x.py.
    resolved = paths_of_variables(text, head, start, end, variable_folders)

    return any(resolved_path in indexed_paths for resolved_path in resolved)


def names_it_alone(
    text: str,
    name: str,
    indexed_paths: AbstractSet[str],
    variable_folders: Mapping[str, str],
    *,
    is_dot_after: bool,
) -> bool:
    """Tell whether a line names a path or a name as a file that the commit renames or deletes.

    Parameters
    ----------
    text
        A line that git grep found.
    name
        The old path, or its file name.
    indexed_paths
        The paths that the index holds after the commit.
    variable_folders
        The folder that each variable of --variable stands for in the file of the line.
    is_dot_after
        Whether a dot may follow the name, as ere_pattern takes it.

    Returns
    -------
    bool
        True when one place of the name in the line is neither the end of a path of the index
        nor a part of a path after the hash of a commit and a colon.

    Raises
    ------
    ValueError
        When name is empty.
    """
    if not name:
        message = f"name must hold a path or a name, not {name!r}"

        raise ValueError(message)

    after = PYTHON_NAME_AFTER if is_dot_after else PYTHON_NAME_AFTER_WITHOUT_DOT
    pattern = re.compile(f"{PYTHON_NAME_BEFORE}{re.escape(name)}{after}")

    return any(
        not follows_a_commit(text, match.start())
        and not ends_an_indexed_path(text, match.start(), name, indexed_paths, variable_folders)
        for match in pattern.finditer(text)
    )


def references_to(
    name: str,
    move: Move,
    options: ReferenceOptions,
    indexed_paths: AbstractSet[str],
    *,
    is_dot_after: bool = True,
) -> list[str]:
    """Find the lines of the index that name a path or a name.

    Parameters
    ----------
    name
        The old path, or its file name.
    move
        The move it belongs to, for the finding.
    options
        The globs of the files that may name it, besides the changelog,
        and the variables of --variable.
    indexed_paths
        The paths that the index holds after the commit: a longer path among them
        that ends with the name is another file, not a reference to it.
    is_dot_after
        Whether a dot may follow the name, as ere_pattern takes it.

    Returns
    -------
    list[str]
        One finding per line, as ``FILE:LINE: ...``.

    Raises
    ------
    ValueError
        When name is empty.
    """
    if not name:
        message = f"name must hold a path or a name, not {name!r}"

        raise ValueError(message)

    globs = [*REFERENCE_EXCLUDES, *options.excludes]
    pathspecs = [":(top)", *(f":(top,exclude,glob){glob}" for glob in globs)]
    pattern = ere_pattern(name, is_dot_after=is_dot_after)
    # --full-name prints each path from the top, as staged_moves gives it,
    # where git grep would print it from the current folder, as ../README.md.
    arguments = ["grep", "--cached", "--full-name", "-I", "-n", "-z", "-E", "-e", pattern]
    output = run_git([*arguments, "--", *pathspecs], accepted=GIT_GREP_NO_MATCH)

    # With -z, each match is PATH NUL LINE NUL TEXT, and a newline ends it.
    findings: list[str] = []
    # A variable stands for a folder by the file of the line, and a file has many lines.
    folders_by_file: dict[str, dict[str, str]] = {}

    # splitlines would also split at a form feed or a vertical tab inside the text.
    for match in output.decode("utf-8", errors="surrogateescape").split("\n"):
        if not match:
            continue
        path, number, text = match.split("\0", 2)
        if path not in folders_by_file:
            folders_by_file[path] = folders_of_variables(options.variables, path)

        if not names_it_alone(
            text, name, indexed_paths, folders_by_file[path], is_dot_after=is_dot_after
        ):
            continue

        findings.append(f"{path}:{number}: names {name}, which this commit {move.what_happens()}")

    return findings


def check_references(options: ReferenceOptions) -> list[str]:
    """Find the files of the index that name a path the commit renames or deletes.

    Parameters
    ----------
    options
        The globs of the files that may name an old path, besides the changelog,
        and the variables of --variable.

    Returns
    -------
    list[str]
        One finding per line that names an old path.
    """
    moves = staged_moves()

    if not moves:
        return []

    # --full-name prints each path from the top, where git ls-files would print it
    # from the current folder, as ../bin/tool.sh.
    indexed_paths = set(git_fields(["ls-files", "--full-name", "-z", ":/"]))
    indexed_names = {PurePosixPath(path).name for path in indexed_paths}
    findings: list[str] = []
    # A line that names the old path also names its file name: it counts once per move.
    seen: set[tuple[str, str]] = set()

    for move in moves:
        has_extension = took_extension(move, indexed_paths)
        names = names_of(
            move,
            indexed_names,
            has_extension=has_extension,
            general_names=options.general_names,
        )
        for name in names:
            findings_of_name = references_to(
                name, move, options, indexed_paths, is_dot_after=not has_extension
            )
            for finding in findings_of_name:
                place = (finding.split(": ", 1)[0], move.old)
                if place not in seen:
                    seen.add(place)
                    findings.append(finding)

    return findings


# endregion References

# region Index


def is_temporary(path: str) -> bool:
    """Tell whether a path names a file that an editor or a merge leaves behind.

    Parameters
    ----------
    path
        A path of the repository.

    Returns
    -------
    bool
        True when its file name matches one of TEMPORARY_PATTERNS.

    Raises
    ------
    ValueError
        When path is empty.
    """
    if not path:
        message = f"path must hold a path, not {path!r}"

        raise ValueError(message)

    name = PurePosixPath(path).name

    return any(fnmatch.fnmatchcase(name, pattern) for pattern in TEMPORARY_PATTERNS)


def check_temporary() -> list[str]:
    """Find the temporary files that the staged commit adds.

    Returns
    -------
    list[str]
        The paths of the temporary files that the commit adds or renames into place.
    """
    # diff.relative = true would leave out each change outside the current folder.
    added = git_fields(
        ["diff", "--cached", "--no-relative", "--name-only", "--diff-filter=AR", "-z"]
    )

    return [path for path in added if is_temporary(path)]


def untracked_paths() -> list[str]:
    """Return the untracked files that git does not ignore.

    Returns
    -------
    list[str]
        Their paths, relative to the top of the repository.
    """
    return git_fields(["ls-files", "--others", "--exclude-standard", "-z", "--", ":/"])


# endregion Index

# region File format


@dataclass(frozen=True, slots=True)
class StagedFile:
    """A file that the commit adds or changes, and the ID of its blob in the index."""

    path: str
    object_id: str


def staged_files(excludes: Sequence[str]) -> list[StagedFile]:
    """Return the files whose bytes the staged commit adds or changes.

    Parameters
    ----------
    excludes
        The globs of the files to leave out, from the top of the repository.

    Returns
    -------
    list[StagedFile]
        Each file and program that the commit adds, copies or changes,
        but no link, no submodule, and no file that only moves or changes its mode.

    Raises
    ------
    ValueError
        When a glob of excludes is empty, which git reads as every file.
    """
    if not all(excludes):
        message = f"excludes must hold globs, not {list(excludes)!r}"

        raise ValueError(message)

    # -M finds renames and no copies, even where diff.renames asks for copies,
    # so a copy comes as a new file, which the check reads.
    # diff.relative = true would leave out each change outside the current folder.
    arguments = [
        *("diff", "--cached", "--no-relative", "--raw", "-z", "--no-abbrev", "-M"),
        "--diff-filter=AMRT",
    ]
    pathspecs = [":(top)", *(f":(top,exclude,glob){glob}" for glob in excludes)]
    fields = git_fields([*arguments, "--", *pathspecs])
    files: list[StagedFile] = []
    position = 0

    while position < len(fields):
        # Each change is ":OLD_MODE NEW_MODE OLD_ID NEW_ID STATUS", then its path;
        # a rename gives the old path first, then the new one.
        _, new_mode, old_id, new_id, status = fields[position].split(" ")
        is_rename = status.startswith("R")
        path = fields[position + 2] if is_rename else fields[position + 1]
        position += 3 if is_rename else 2
        # A move or a new mode keeps the bytes, so the commit changes no line of the file.
        if new_mode in FILE_MODES and old_id != new_id:
            files.append(StagedFile(path, new_id))

    return files


def text_unset_flags(command: Sequence[str], paths: Sequence[str]) -> list[bool]:
    """Ask git check-attr which paths .gitattributes marks -text or binary.

    Parameters
    ----------
    command
        The git command without its paths, as ``check-attr --cached``,
        or ``-C FOLDER check-attr`` for the working tree of another folder.
    paths
        The paths, from the folder where the command runs.

    Returns
    -------
    list[bool]
        For each path, whether its attribute text is unset.

    Raises
    ------
    ValueError
        When command is empty.
    """
    if not command:
        message = f"command must name a git command, not {command!r}"

        raise ValueError(message)

    stdin = "".join(f"{path}\0" for path in paths).encode("utf-8", errors="surrogateescape")
    output = run_git([*command, "-z", "--stdin", "text"], stdin=stdin)

    # With -z, each answer is PATH NUL ATTRIBUTE NUL VALUE NUL, in the order of the paths.
    values = output.decode("utf-8", errors="surrogateescape").split("\0")[2::3]

    return [value == ATTRIBUTE_UNSET for value in values]


def unset_text_paths(paths: Sequence[str]) -> set[str]:
    """Return the paths that .gitattributes of the index marks -text or binary.

    Parameters
    ----------
    paths
        Paths from the top of the repository.

    Returns
    -------
    set[str]
        Those whose attribute text is unset.
    """
    if not paths:
        return set()

    # check-attr reads each path from the current folder, and git diff gives it from the top.
    top = run_git(["rev-parse", "--show-cdup"]).decode("utf-8", errors="surrogateescape").strip()
    flags = text_unset_flags(["check-attr", "--cached"], [f"{top}{path}" for path in paths])

    return {path for path, is_unset in zip(paths, flags, strict=True) if is_unset}


def staged_contents(object_ids: Sequence[str]) -> list[bytes]:
    """Return the bytes of blobs of the index, from one run of git cat-file.

    Parameters
    ----------
    object_ids
        The IDs of the blobs.

    Returns
    -------
    list[bytes]
        The bytes of each blob, in the order of the IDs.

    Raises
    ------
    ValueError
        When an ID is no ID of a git object.
    """
    if not all(OBJECT_ID_PATTERN.fullmatch(object_id) for object_id in object_ids):
        message = f"object_ids must hold IDs of git objects, not {list(object_ids)!r}"

        raise ValueError(message)

    if not object_ids:
        return []

    stdin = "".join(f"{object_id}\n" for object_id in object_ids).encode()
    output = run_git(["cat-file", "--batch"], stdin=stdin)
    contents: list[bytes] = []
    position = 0

    # Each blob comes as "ID TYPE SIZE" and a newline, then its bytes and a newline.
    for _ in object_ids:
        start = output.index(b"\n", position) + 1
        end = start + int(output[position : start - 1].rsplit(b" ", 1)[1])
        contents.append(output[start:end])
        position = end + 1

    return contents


def reason_to_keep(path: str, content: bytes) -> str | None:
    """Tell why a file keeps its bytes, though the format does not hold for them.

    Parameters
    ----------
    path
        The path of the file.
    content
        Its bytes.

    Returns
    -------
    str | None
        The reason, or None for UTF-8 text that the format holds for.
    """
    if BINARY_BYTE_PATTERN.search(content):
        return "it holds bytes that no text holds, as a binary file does"

    # isascii runs in C, and most texts need no decode.
    if not content.isascii():
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            return "it is no UTF-8 text, as UTF-16 or Latin-1"

    return KEPT_EXTENSIONS.get(PurePosixPath(path).suffix.lower())


def lines_phrase(numbers: Sequence[int]) -> str:
    """Name the lines of a fault: one by its number, more by their count and the first.

    Parameters
    ----------
    numbers
        The numbers of the lines, from 1, in their order.

    Returns
    -------
    str
        Such as ``line 4``, or ``12 lines, the first is line 1``.

    Raises
    ------
    ValueError
        When numbers is empty, or holds a number below 1.
    """
    if not numbers or min(numbers) < 1:
        message = f"numbers must hold numbers of lines, from 1, not {list(numbers)!r}"

        raise ValueError(message)

    if len(numbers) == 1:
        return f"line {numbers[0]}"

    return f"{len(numbers)} lines, the first is line {numbers[0]}"


def line_end_faults(lines: Sequence[bytes]) -> list[str]:
    """Find the lines that end with a CR, a space or a tab.

    Parameters
    ----------
    lines
        The lines of a text, without their newlines.

    Returns
    -------
    list[str]
        A fault for the CRs and one for the spaces and the tabs, each with its lines.
    """
    cr_numbers: list[int] = []
    space_numbers: list[int] = []

    for number, line in enumerate(lines, start=1):
        tail = line[len(line.rstrip(LINE_END_SPACE)) :]
        if b"\r" in tail:
            cr_numbers.append(number)
        if b" " in tail or b"\t" in tail:
            space_numbers.append(number)

    faults: list[str] = []

    if cr_numbers:
        faults.append(f"a CR ends {lines_phrase(cr_numbers)}")
    if space_numbers:
        faults.append(f"a space or a tab ends {lines_phrase(space_numbers)}")

    return faults


def is_blank(line: bytes) -> bool:
    """Tell whether a line holds nothing but what the format takes from the end of a line.

    Parameters
    ----------
    line
        A line, without its newline.

    Returns
    -------
    bool
        True for an empty line, or one of spaces, tabs and CRs alone.
    """
    return not line.strip(LINE_END_SPACE)


def ending_faults(lines: Sequence[bytes], *, is_ended: bool) -> list[str]:
    """Find the blank lines at the end of a text, and a last line without its newline.

    Parameters
    ----------
    lines
        The lines of a text, without their newlines.
    is_ended
        Whether a newline ends the last line.

    Returns
    -------
    list[str]
        At most one fault.
    """
    blank_count = sum(1 for _ in itertools.takewhile(is_blank, reversed(lines)))

    if blank_count == 1:
        return ["the file ends with a blank line"]

    if blank_count > 1:
        return [f"the file ends with {blank_count} blank lines"]

    # A blank last line goes as a whole, so only a last line of text needs a newline.
    if lines and not is_ended:
        return ["the last line ends with no newline"]

    return []


def without_bom(content: bytes) -> bytes:
    """Return bytes without the BOMs at their start.

    Parameters
    ----------
    content
        The bytes of a text.

    Returns
    -------
    bytes
        The bytes after the last BOM of the run at the start.
    """
    # A tool that adds a BOM to a file that has one leaves two:
    # a fix that took one alone would leave a file that the check refuses again.
    while content.startswith(BOM):
        content = content[len(BOM) :]

    return content


def format_faults(content: bytes) -> list[str]:
    """Find what a UTF-8 text breaks of the file format.

    Parameters
    ----------
    content
        The bytes of the text.

    Returns
    -------
    list[str]
        Each fault, such as ``a CR ends 12 lines, the first is line 1``; none for an empty file.
    """
    text = without_bom(content)
    has_bom = len(text) < len(content)
    # A newline ends the last line, so the split leaves an empty piece after it.
    lines = text.split(b"\n")
    is_ended = not lines[-1]

    if is_ended:
        lines.pop()

    faults = ["the file starts with a BOM"] if has_bom else []

    if any(mark in text for mark in LINE_END_MARKS) or text.endswith((b" ", b"\t")):
        faults.extend(line_end_faults(lines))

    faults.extend(ending_faults(lines, is_ended=is_ended))

    return faults


def normalized(content: bytes) -> bytes:
    """Return a UTF-8 text in the file format, with no fault that format_faults finds.

    Parameters
    ----------
    content
        The bytes of the text.

    Returns
    -------
    bytes
        The text without a BOM, without a space, a tab or a CR at the end of a line,
        and without blank lines at the end, with a newline after its last line.
    """
    lines = [line.rstrip(LINE_END_SPACE) for line in without_bom(content).split(b"\n")]

    # The split leaves an empty piece after the last newline, which goes with the blank lines.
    while lines and not lines[-1]:
        lines.pop()

    return b"".join(line + b"\n" for line in lines)


def check_file_format(excludes: Sequence[str]) -> list[str]:
    """Find the faults of format in the files that the staged commit adds or changes.

    Parameters
    ----------
    excludes
        The globs of the files to leave out, from the top of the repository.

    Returns
    -------
    list[str]
        One finding per file and fault, as ``PATH: FAULT``.

    Raises
    ------
    ValueError
        When a glob of excludes is empty, which git reads as every file.
    """
    if not all(excludes):
        message = f"excludes must hold globs, not {list(excludes)!r}"

        raise ValueError(message)

    files = staged_files(excludes)
    unset_paths = unset_text_paths([file.path for file in files])
    # .gitattributes keeps such a file byte for byte, so git needs to read no blob of it.
    texts = [file for file in files if file.path not in unset_paths]
    contents = staged_contents([file.object_id for file in texts])
    findings: list[str] = []

    for file, content in zip(texts, contents, strict=True):
        if reason_to_keep(file.path, content) is None:
            findings.extend(f"{file.path}: {fault}" for fault in format_faults(content))

    return findings


def read_named_file(name: str) -> tuple[Path, bytes]:
    """Read a file that the command line names, through its links.

    Parameters
    ----------
    name
        The name of the file, as the command line gives it.

    Returns
    -------
    tuple[Path, bytes]
        The file that the name leads to, and its bytes.

    Raises
    ------
    UsageError
        When the name leads to no file, or to a file that cannot be read.
    ValueError
        When name is empty.
    """
    if not name:
        message = f"name must hold the name of a file, not {name!r}"

        raise ValueError(message)

    # Path.resolve of Python 3.12 and older raises RuntimeError at a loop of links,
    # where realpath leaves the loop to the stat below, which names it.
    target = Path(os.path.realpath(name))

    try:
        mode = target.stat().st_mode
    except FileNotFoundError as error:
        message = f"no such file: {name}"

        raise UsageError(message) from error
    except OSError as error:
        message = f"cannot read {name}: {error.strerror or error}"

        raise UsageError(message) from error

    # A folder, a pipe or a device is no file to bring to the format,
    # and a read of a pipe would wait for a writer forever.
    if not stat.S_ISREG(mode):
        message = f"{name} is no regular file, such as a folder or a pipe"

        raise UsageError(message)

    try:
        return target, target.read_bytes()
    except OSError as error:
        message = f"cannot read {name}: {error.strerror or error}"

        raise UsageError(message) from error


def is_in_a_working_tree(folder: Path) -> bool:
    """Tell whether a folder lies in the working tree of a repository.

    Parameters
    ----------
    folder
        An absolute path.

    Returns
    -------
    bool
        True where a .git stands in the folder or in a folder above it, as git looks upward,
        and the folder lies outside every .git, where git keeps its own files.

    Raises
    ------
    ValueError
        When folder is no absolute path.
    """
    if not folder.is_absolute():
        message = f"folder must be an absolute path, not {folder}"

        raise ValueError(message)

    # Inside .git, as .git/info, git check-attr fails: such a file lies in no working tree.
    if ".git" in folder.parts:
        return False

    return any((parent / ".git").exists() for parent in (folder, *folder.parents))


def unset_text_targets(targets: Sequence[Path]) -> set[Path]:
    """Return the files that .gitattributes of their working tree marks -text or binary.

    Parameters
    ----------
    targets
        Files with their links resolved, in any folder, inside a repository or not.

    Returns
    -------
    set[Path]
        Those whose attribute text is unset.

    Raises
    ------
    ValueError
        When a target is no absolute path.
    """
    if not all(target.is_absolute() for target in targets):
        message = f"targets must hold absolute paths, not {[str(target) for target in targets]!r}"

        raise ValueError(message)

    folders: dict[Path, list[Path]] = {}

    for target in targets:
        folders.setdefault(target.parent, []).append(target)

    unset_targets: set[Path] = set()

    # Each folder may lie in a repository of its own, so git runs in the folder.
    for folder, files in folders.items():
        # Outside a working tree, as outside a repository or inside .git,
        # no .gitattributes holds, and git check-attr fails;
        # inside one, each failure of git counts, so a broken config keeps every file.
        if not is_in_a_working_tree(folder):
            continue
        command = ["-C", str(folder), "check-attr"]
        flags = text_unset_flags(command, [file.name for file in files])
        unset_targets.update(file for file, is_unset in zip(files, flags, strict=True) if is_unset)

    return unset_targets


def fix_file_format(names: Sequence[str]) -> list[str]:
    """Bring files to the format in place, and leave each file that keeps its bytes.

    Every file is read before the first write,
    so a name that leads to no file, or to a file that cannot be read, changes no file.

    Parameters
    ----------
    names
        The names of the files.

    Returns
    -------
    list[str]
        A line for each file that keeps its bytes, with the reason.

    Raises
    ------
    ValueError
        When names is empty, or holds an empty name.
    """
    if not names or not all(names):
        message = f"names must hold names of files, not {list(names)!r}"

        raise ValueError(message)

    files = [read_named_file(name) for name in names]
    unset_targets = unset_text_targets([target for target, _ in files])
    kept: list[str] = []

    for name, (target, content) in zip(names, files, strict=True):
        is_unset = target in unset_targets
        reason = ATTRIBUTE_REASON if is_unset else reason_to_keep(target.name, content)
        if reason is not None:
            kept.append(f"{name} keeps its bytes: {reason}")
            continue
        fixed = normalized(content)
        # A file in the format keeps its time of change, so make and editors see no change.
        if fixed != content:
            write_named_file(name, target, fixed)

    return kept


def write_named_file(name: str, target: Path, content: bytes) -> None:
    """Write the bytes of a file that the command line names, in place.

    Parameters
    ----------
    name
        The name of the file, as the command line gives it, for the message.
    target
        The file that the name leads to.
    content
        The new bytes.

    Raises
    ------
    UsageError
        When the file cannot be written.
    ValueError
        When target is no absolute path.
    """
    if not target.is_absolute():
        message = f"target must be an absolute path, not {target}"

        raise ValueError(message)

    # A write in place keeps the mode, the owner and each hard link of the file.
    try:
        target.write_bytes(content)
    except OSError as error:
        message = f"cannot write {name}: {error.strerror or error}"

        raise UsageError(message) from error


# endregion File format

# region Commands


def write_lines(stream: TextIO, lines: Sequence[str]) -> None:
    """Write lines to a stream, each with its newline.

    Parameters
    ----------
    stream
        stdout for data, stderr for messages.
    lines
        The lines.
    """
    stream.writelines(f"{line}\n" for line in lines)


def report(*lines: str) -> None:
    """Print a message to stderr, each line prefixed with the name of the program.

    Parameters
    ----------
    *lines
        The lines of the message.
    """
    write_lines(sys.stderr, [f"{PROGRAM}: {line}" for line in lines])


def command_trailers(arguments: Sequence[str]) -> int:
    """Check the trailers of the message in a file.

    Parameters
    ----------
    arguments
        The file of the message, alone.

    Returns
    -------
    int
        0, or CC_ERR_TRAILERS when a finding comes up.

    Raises
    ------
    UsageError
        When the command line names no file, or more than one, or a file that cannot be read.
    """
    if len(arguments) != 1:
        message = "trailers takes one file: the message of the commit"

        raise UsageError(message)

    findings = check_trailers(Path(arguments[0]))

    if not findings:
        return 0

    write_lines(sys.stdout, findings)
    report(
        "write each trailer as Key: value, with a key of one word,",
        "go on over lines indented by two spaces, and keep the trailers in one block at the end",
    )

    return CC_ERR_TRAILERS


def message_rules() -> tuple[MessageRule, ...]:
    """Return the rules over the lines of a message, each a command of its name.

    Returns
    -------
    tuple[MessageRule, ...]
        line-length, imperative-mood, blank-line, dashes and line-ends.
    """
    return (
        MessageRule(
            "line-length",
            long_lines,
            CC_ERR_LINE_LENGTH,
            (
                (
                    f"break each line at a pause, so that none is longer than {LINE_LENGTH_LIMIT}"
                    " characters;"
                ),
                "only a line that holds a URL may run past;",
                "commit-checks wrap-message FILE does it for the trailers,",
                "as its hook does first among the hooks of the message",
            ),
        ),
        MessageRule(
            "imperative-mood",
            mood_findings,
            CC_ERR_MOOD,
            (
                "start the subject with a verb in the imperative mood, as Add, Fix or Rename,",
                "never as Added, Adds or Adding",
            ),
        ),
        MessageRule(
            "blank-line",
            blank_line_findings,
            CC_ERR_BLANK_LINE,
            (
                "part the subject from the body with a blank line:",
                "git takes each line up to the first blank one as the subject",
            ),
        ),
        MessageRule(
            "dashes",
            dash_findings,
            CC_ERR_DASHES,
            (
                "write a comma, a colon or a new sentence in place of a dash,",
                "and a straight quote of the keyboard in place of a curly quote or a guillemet",
            ),
        ),
        MessageRule(
            "line-ends",
            line_end_findings,
            CC_ERR_LINE_ENDS,
            (
                "break each such line before its article or possessive,",
                "so that the word stands on the line of its noun;",
                "commit-checks wrap-message FILE does it for the trailers",
            ),
        ),
    )


def command_wrap_message(arguments: Sequence[str]) -> int:
    """Break again, in place, the trailers of the message in a file that break a rule of the lines.

    Parameters
    ----------
    arguments
        The file of the message, alone.

    Returns
    -------
    int
        0, also when it changed the file, since the hooks after it read the new text.

    Raises
    ------
    UsageError
        When the command line names no file, or more than one.
    """
    if len(arguments) != 1:
        message = "wrap-message takes one file: the message of the commit"

        raise UsageError(message)

    wrapped = wrap_message(Path(arguments[0]))

    if wrapped:
        report(f"broke the lines of {', '.join(wrapped)} again, at pauses")

    return 0


def command_add_session_trailer(arguments: Sequence[str]) -> int:
    """Add the Session trailer of the session of Claude Code to the message in a file, in place.

    Parameters
    ----------
    arguments
        The file of the message, alone.

    Returns
    -------
    int
        0, also when it changed the file, and where no session of Claude Code makes the commit.

    Raises
    ------
    UsageError
        When the command line names no file, or more than one.
    """
    if len(arguments) != 1:
        message = "add-session-trailer takes one file: the message of the commit"

        raise UsageError(message)

    session_id = session_id_of(os.environ)

    # The terminal of the user and a commit on GitHub set no such variable.
    if session_id is None:
        return 0

    if add_session_trailer(Path(arguments[0]), session_id):
        report(f"added {SESSION_KEY}: {session_id}")

    return 0


def command_message_rule(rule: MessageRule, arguments: Sequence[str]) -> int:
    """Check the lines of the message in a file against one rule.

    Parameters
    ----------
    rule
        The rule.
    arguments
        The file of the message, alone.

    Returns
    -------
    int
        0, or the code of the rule when a finding comes up.

    Raises
    ------
    UsageError
        When the command line names no file, or more than one, or a file that cannot be read.
    """
    if len(arguments) != 1:
        message = f"{rule.name} takes one file: the message of the commit"

        raise UsageError(message)

    lines = message_lines(read_message(Path(arguments[0])), comments_of_commit())
    findings = rule.find(lines)

    if not findings:
        return 0

    write_lines(sys.stdout, findings)
    report(*rule.advice)

    return rule.status


def split_option(
    command: str, options: Mapping[str, str], arguments: Sequence[str], position: int
) -> tuple[str, str, int]:
    """Return an option of a command, its value, and the position after them.

    Parameters
    ----------
    command
        The name of the command, such as ``references``.
    options
        The options that the command takes, each with what to do when it has no value.
    arguments
        The command line after the name of the command.
    position
        Where the option stands, as ``--name value`` or ``--name=value``.

    Returns
    -------
    tuple[str, str, int]
        The name of the option, its value, and the position of the next option.

    Raises
    ------
    UsageError
        When the option is unknown, or has no value or an empty one.
    ValueError
        When position is no place of arguments.
    """
    if not 0 <= position < len(arguments):
        message = f"position must be a place of arguments, not {position} of {len(arguments)}"

        raise ValueError(message)

    option, has_equals_sign, value = arguments[position].partition("=")

    if option not in options:
        message = f"{command} takes no argument {arguments[position]}"

        raise UsageError(message)

    next_position = position + 1
    if not has_equals_sign and next_position < len(arguments):
        value = arguments[next_position]
        next_position += 1

    # An empty value, as from an unset variable, is a slip of the caller:
    # git reads an empty glob of --exclude as every file, which turned the check off.
    if not value:
        raise UsageError(options[option])

    return option, value, next_position


def parse_variable(argument: str) -> FolderVariable:
    """Parse the value of --variable, as NAME=GLOB.

    Parameters
    ----------
    argument
        The value, such as ``MODULE_DIRECTORY=modules/*``.

    Returns
    -------
    FolderVariable
        The name before the first equals sign, and the glob after it, normalized.

    Raises
    ------
    UsageError
        When the name is no name of a variable,
        or the glob is empty, absolute or out of the repository.
    """
    name, _, written_glob = argument.partition("=")
    # A path from git holds no ./ and no doubled slash, so a glob with them would match nothing.
    folder_glob = posixpath.normpath(written_glob) if written_glob else ""
    is_outside = folder_glob.startswith("/") or folder_glob.split("/")[0] == ".."

    if not VARIABLE_NAME_PATTERN.fullmatch(name) or not folder_glob or is_outside:
        message = (
            "--variable needs NAME=GLOB, the name of a variable and a glob"
            f" from the top of the repository, such as MODULE_DIRECTORY=modules/*, not {argument}"
        )

        raise UsageError(message)

    return FolderVariable(name, folder_glob)


def parse_general_name(argument: str) -> str:
    """Parse the value of --general-name, a file name without a folder.

    Parameters
    ----------
    argument
        The value, such as ``CLAUDE.local.md``.

    Returns
    -------
    str
        The file name.

    Raises
    ------
    UsageError
        When the value holds a slash, or is a dot or two dots.
    """
    if "/" in argument or argument in {".", ".."}:
        message = (
            "--general-name needs a file name, without a slash and other than . or ..,"
            f" such as CLAUDE.local.md, not {argument}"
        )

        raise UsageError(message)

    return argument


def parse_reference_options(arguments: Sequence[str]) -> ReferenceOptions:
    """Parse the options of the references command.

    Parameters
    ----------
    arguments
        The command line after ``references``.

    Returns
    -------
    ReferenceOptions
        The globs of ``--exclude GLOB``, the variables of ``--variable NAME=GLOB``
        and the names of ``--general-name NAME``.
    """
    excludes: list[str] = []
    variables: list[FolderVariable] = []
    general_names: set[str] = set()
    position = 0

    while position < len(arguments):
        option, value, position = split_option(
            "references", REFERENCE_OPTIONS, arguments, position
        )
        if option == "--exclude":
            excludes.append(value)
        elif option == "--general-name":
            general_names.add(parse_general_name(value))
        else:
            variables.append(parse_variable(value))

    return ReferenceOptions(tuple(excludes), tuple(variables), frozenset(general_names))


def command_references(arguments: Sequence[str]) -> int:
    """Check that no file of the index names a path the commit renames or deletes.

    Parameters
    ----------
    arguments
        The options ``--exclude GLOB``, ``--variable NAME=GLOB`` and ``--general-name NAME``.

    Returns
    -------
    int
        0, or CC_ERR_REFERENCES when a finding comes up.
    """
    findings = check_references(parse_reference_options(arguments))

    if not findings:
        return 0

    write_lines(sys.stdout, findings)
    report(
        "point each reference at the new path, or take it out;",
        "to keep an old path, cite a commit that held it, as 1a2b3c4:docs/old.md;",
        "a file that names the old path on purpose goes into --exclude,",
        "a variable of a folder before a path, as ${MODULE_DIRECTORY}/x.py, into --variable,",
        "and a general file name, which a text uses for any such file,"
        " as CLAUDE.local.md, into --general-name,",
        "in the args of the hook in .pre-commit-config.yaml",
    )

    return CC_ERR_REFERENCES


def command_temporary(arguments: Sequence[str]) -> int:
    """Check that the commit adds no temporary file.

    Parameters
    ----------
    arguments
        Nothing.

    Returns
    -------
    int
        0, or CC_ERR_TEMPORARY when the commit adds one.

    Raises
    ------
    UsageError
        When the command line holds anything.
    """
    if arguments:
        message = "temporary takes no argument"

        raise UsageError(message)

    found = check_temporary()

    if not found:
        return 0

    write_lines(sys.stdout, found)
    report(
        "take each one out with git rm --cached -- FILE,",
        "and put its pattern into .gitignore, so git leaves it alone",
    )

    return CC_ERR_TEMPORARY


def command_untracked(arguments: Sequence[str]) -> int:
    """List the untracked files, which the commit leaves out.

    Parameters
    ----------
    arguments
        Nothing.

    Returns
    -------
    int
        Always 0: an untracked file may belong to other work.

    Raises
    ------
    UsageError
        When the command line holds anything.
    """
    if arguments:
        message = "untracked takes no argument"

        raise UsageError(message)

    paths = untracked_paths()
    write_lines(sys.stdout, paths[:UNTRACKED_SHOWN])

    if len(paths) > UNTRACKED_SHOWN:
        # stdout holds paths alone, so the count of the rest is a message.
        report(f"and {len(paths) - UNTRACKED_SHOWN} more untracked files")

    return 0


def parse_file_format_options(arguments: Sequence[str]) -> tuple[str, ...]:
    """Parse the options of the file-format command.

    Parameters
    ----------
    arguments
        The command line after ``file-format``.

    Returns
    -------
    tuple[str, ...]
        The globs of ``--exclude GLOB``.
    """
    excludes: list[str] = []
    position = 0

    while position < len(arguments):
        _, value, position = split_option("file-format", FILE_FORMAT_OPTIONS, arguments, position)
        excludes.append(value)

    return tuple(excludes)


def command_fix_file_format(arguments: Sequence[str]) -> int:
    """Bring the files that the command line names to the format, in place.

    Parameters
    ----------
    arguments
        The command line after ``--fix``: the files, after an optional ``--``.

    Returns
    -------
    int
        0, also when a file keeps its bytes, since its format is its own.

    Raises
    ------
    UsageError
        When the command line names no file, or an empty name.
    """
    names = arguments[1:] if arguments[:1] == ["--"] else arguments

    if not names:
        message = "file-format --fix needs the files to bring to the format"

        raise UsageError(message)

    # An empty name, as from an unset variable, is a slip of the caller.
    if not all(names):
        message = "file-format --fix takes no empty name of a file"

        raise UsageError(message)

    for line in fix_file_format(names):
        report(line)

    return 0


def command_file_format(arguments: Sequence[str]) -> int:
    """Check the format of each file that the commit adds or changes, or fix files.

    Parameters
    ----------
    arguments
        The options ``--exclude GLOB``, or ``--fix`` and the files to bring to the format.

    Returns
    -------
    int
        0, or CC_ERR_FILE_FORMAT when a finding comes up.
    """
    if arguments[:1] == ["--fix"]:
        return command_fix_file_format(arguments[1:])

    findings = check_file_format(parse_file_format_options(arguments))

    if not findings:
        return 0

    write_lines(sys.stdout, findings)
    report(
        "bring each file to the format, as commit-checks file-format --fix FILE... does:",
        "UTF-8 without a BOM, LF line ends, no space or tab at the end of a line,",
        "and a newline after the last line, with no blank line after it;",
        "commit that change of format alone, before the change of the text;",
        "a file that must keep its bytes gets -text in .gitattributes,",
        "or --exclude in the args of the hook in .pre-commit-config.yaml",
    )

    return CC_ERR_FILE_FORMAT


def flush_or_drop(stream: TextIO, devnull: int) -> None:
    """Flush a stream, and point it at /dev/null where its reader has gone.

    Parameters
    ----------
    stream
        stdout or stderr.
    devnull
        A descriptor of /dev/null, open for writing.
    """
    # /dev/null takes what the stream holds,
    # or the flush at the exit of Python would fail again and end the run with 120.
    try:
        stream.flush()
    except BrokenPipeError:
        os.dup2(devnull, stream.fileno())


def end_at_a_closed_pipe() -> int:
    """Give the bytes that a closed pipe refused to /dev/null, so Python exits without a word.

    Returns
    -------
    int
        CLOSED_PIPE_STATUS.
    """
    devnull = os.open(os.devnull, os.O_WRONLY)

    for stream in (sys.stdout, sys.stderr):
        flush_or_drop(stream, devnull)

    return CLOSED_PIPE_STATUS


def open_closed_streams() -> None:
    """Point stdout and stderr at /dev/null where >&- closed them.

    Python makes a closed stream None, and the first write to it would end the run
    with an AttributeError; /dev/null takes what it would get, as Rust gives a program.
    The env of uutils opens /dev/null itself before it starts python3, but that of GNU does not.
    """
    if sys.stdout is None:
        # ruff: ignore[open-file-without-context-manager], the stream lives as long as the run
        sys.stdout = Path(os.devnull).open("w", encoding="utf-8")
    if sys.stderr is None:
        # ruff: ignore[open-file-without-context-manager], the stream lives as long as the run
        sys.stderr = Path(os.devnull).open("w", encoding="utf-8")


def main(arguments: Sequence[str]) -> int:
    """Run the command that the command line names, and end without a traceback at a closed pipe.

    Parameters
    ----------
    arguments
        The command line, without the name of the program.

    Returns
    -------
    int
        The exit status.
    """
    open_closed_streams()

    # git gives a path that is no UTF-8 with surrogates in place of its bytes:
    # stdout writes them back as those bytes, where the locale of the user would fail on them.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="surrogateescape")

    # The reader of stdout or of stderr may stop early, as head does:
    # the docs of signal ask for this catch, under "Note on SIGPIPE".
    try:
        status = run_command(arguments)
        # Python flushes what is left only after main, where no catch reaches.
        sys.stdout.flush()
    except BrokenPipeError:
        return end_at_a_closed_pipe()

    return status


def run_command(arguments: Sequence[str]) -> int:
    """Run the command that the command line names.

    Parameters
    ----------
    arguments
        The command line, without the name of the program.

    Returns
    -------
    int
        The exit status.
    """
    commands: dict[str, Callable[[Sequence[str]], int]] = {
        "wrap-message": command_wrap_message,
        "add-session-trailer": command_add_session_trailer,
        "trailers": command_trailers,
        "references": command_references,
        "temporary": command_temporary,
        "untracked": command_untracked,
        "file-format": command_file_format,
    }
    commands.update(
        (rule.name, functools.partial(command_message_rule, rule)) for rule in message_rules()
    )
    first = arguments[0] if arguments else ""

    if first in {"-h", "--help"}:
        sys.stdout.write(HELP)

        return 0

    if first == "--version":
        sys.stdout.write(f"{PROGRAM} {VERSION}\n")

        return 0

    command = commands.get(first)

    if command is None:
        problem = f"unknown command: {first}" if first else "give a command"
        report(problem, "see: commit-checks --help")

        return CC_ERR_USAGE

    try:
        return command(arguments[1:])
    except UsageError as error:
        report(str(error), "see: commit-checks --help")

        return CC_ERR_USAGE
    except GitError as error:
        report(f"git failed: {error}", error.next_step)

        return CC_ERR_GIT


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

# endregion Commands
