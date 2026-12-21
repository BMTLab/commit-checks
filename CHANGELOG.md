# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog][keepachangelog],
and this project adheres to [Semantic Versioning][semver].

## [Unreleased]

## [1.7.0] - 2026-12-21

### Added

- `references --general-name NAME`, which the hook `references` takes in its `args`:
  a general file name, which a text uses for any file of that name, as `CLAUDE.local.md`,
  counts only as the end of a longer path. Before, a commit that renamed or deleted
  the last file of such a name failed at each line that named the name alone,
  as a doc that says what Claude Code reads.

### Fixed

- `references` no longer takes a path right after the hash of a commit and a colon,
  as `1a2b3c4:docs/old.md`, for a reference to the old path:
  such a path names the file as that commit holds it,
  so a doc may cite a file that a later commit renames or deletes.

## [1.6.0] - 2026-12-19

### Changed

- `wrap-message` breaks a trailer at its strongest pauses, and no longer evens the widths
  of the lines: a line always ends at the end of a sentence, and a longer sentence breaks
  after a semicolon or a colon first, then after a comma, then before a conjunction
  or a relative pronoun, and then before a preposition.
  Before, each pause counted the same and the most even lines won,
  so a line could break before "of" and pass over a comma a few words earlier.
  An ellipsis and an abbreviation, such as "e.g.", are no pause any more.

## [1.5.0] - 2026-12-09

### Added

- The commit-msg hook `add-session-trailer`, and `commit-checks add-session-trailer FILE`,
  add `Session:` and the UUID of `CLAUDE_CODE_SESSION_ID` to the trailers of the message,
  before `Co-Authored-By` and `Signed-off-by`, where a session of Claude Code makes the commit,
  so that a commit leads to the session that made it.
  It stands after `wrap-message`, before the checks of the message;
  the terminal of the user and GitHub set no such variable, and get no line.

## [1.4.0] - 2026-12-08

### Added

- The commit-msg hooks `subject-in-imperative-mood`, `blank-line-after-subject`,
  `message-without-dashes-or-curly-quotes` and `line-ends-without-articles-or-possessives`,
  and the commands `imperative-mood`, `blank-line`, `dashes` and `line-ends`,
  with the new codes 80, 90, 100 and 110.
  A repository kept these rules before as `pygrep` hooks of its own config;
  the hooks read the lines that git keeps, so the diff of `git commit --verbose` stays out.
- The commit-msg hook `wrap-message`, and `commit-checks wrap-message FILE`,
  break the lines of each trailer again, in place, where one runs past 72 characters
  or ends with an article or a possessive: at a pause first, never after an article,
  and never inside a code span or a quoted text that fits in a line.
  It comes first among the hooks of the message, so a session may write each trailer
  on one line. `line-length` and `line-ends` pass what it writes, apart from a token
  too long for any line that holds no URL, and an article as the last word of a trailer.

## [1.3.0] - 2026-12-08

### Added

- The hook `file-format`, and `commit-checks file-format [--exclude GLOB]...`,
  check each file that the commit adds or changes, as the index holds it:
  UTF-8 without a BOM, LF line ends, no space or tab at the end of a line,
  and a newline after the last line, with no blank line after it.
  A link, a binary file, a file that is no UTF-8 text,
  a `.bat`, `.cmd`, `.ps1`, `.diff` or `.patch` file,
  a file that `.gitattributes` marks `-text` or `binary`,
  and a file that only moves or changes its mode keep their bytes.
  It ends with the new code `CC_ERR_FILE_FORMAT` (70).
- `commit-checks file-format --fix [--] FILE...` brings files to that format in place,
  with the exceptions of the hook, so the hook passes a file after it, once the file is staged,
  where `.gitattributes` of the working tree and of the index agree.
  A file that keeps its bytes stays as it is, and a line on stderr says why.

### Fixed

- Run from a folder of the repository, the hook `references` read the paths
  that `git grep` and `git ls-files` printed from that folder, as `../README.md`,
  against the paths of the commit from the top, so a file that took an extension,
  as `bin/tool.sh` for `bin/tool`, failed as a mention of its old path,
  and a glob of `--variable` with a `*` matched no folder.
  Now git prints every path from the top.
- With `diff.relative = true` in the config of git, the hooks `references`
  and `temporary-files` saw only the changes of the current folder,
  so a run from a folder of the repository passed a commit that they would refuse.
  Now they read the whole index from any folder.
- The hook `references` read `~/.claude/settings.json`,
  and the same path after `$HOME/`, `${HOME}/` or `$(HOME)/`,
  as a mention of `.claude/settings.json` at the root of the repository,
  so a commit that deleted that file failed at each mention of the settings of the user.
  Now such a path names a file of the home,
  unless `--variable HOME=GLOB` names the folder that mirrors the home.
- A run whose reader of stdout or of stderr stopped early, as `head` does,
  ended with 120 and a line of Python on stderr.
  Now it ends with 141, the status of a closed pipe, without a word.
- A run whose stdout or stderr was closed, as after `>&-`, ended with an `AttributeError`
  and code 1 at its first write there, under the `env` of GNU or under `python3` itself.
  Now that stream writes to `/dev/null`, and the run ends with its own code.
- `commit-checks temporary`, `untracked` and `references` ended with a traceback and code 1
  at a file whose path is no UTF-8, under a UTF-8 locale such as `en_US.UTF-8`.
  Now the finding names the path by its bytes.

## [1.2.0] - 2026-12-06

### Added

- `commit-checks references --variable NAME=GLOB` names a variable that stands for a folder,
  as `MODULE_DIRECTORY=modules/*`, so a mention such as `"${MODULE_DIRECTORY}/scripts/x.py"`
  in `modules/m/tests/x.bats` names `modules/m/scripts/x.py`.
  Before, the hook read it as a mention of `scripts/x.py` after a move of that file
  into `modules/m/scripts/`, and the only way out was `--exclude` of the whole file.

### Fixed

- `commit-checks references --exclude=` with an empty glob,
  as from an unset variable, left every file out of the search,
  so the hook passed each commit. Now an option with an empty value
  ends with `CC_ERR_USAGE` (10).
- The hook `references` read `"${ROOT}/modules/tool/home/tool.sh"`
  as a mention of `home/tool.sh`, after `git mv home/tool.sh modules/tool/home/tool.sh`,
  since only the whole path before the name could be a path of the index.
  Now a path of the index may start after any slash of the mention,
  as after a variable of the root or the folder above the repository;
  `"${ROOT}/home/tool.sh"` still names the old one.

## [1.1.4] - 2026-11-28

### Fixed

- The hook `references` read each mention of `modules/tool/home/tool.sh`
  as a mention of `home/tool.sh`, after `git mv home/tool.sh modules/tool/home/tool.sh`,
  since a slash may stand before a name. Now a name that ends a longer path
  of the index is a mention of that other file; a longer path that the index
  does not hold, as `project/home/tool.sh`, still names the old one.

## [1.1.3] - 2026-11-01

### Fixed

- The hook `references` read each mention of `bin/tool.sh`
  as a mention of `bin/tool`, after `git mv bin/tool bin/tool.sh`,
  and each mention of `tool` as a stale one.
  Now a file that takes an extension keeps its file name,
  which an install may still link as a command,
  and its old path counts only where no dot follows it.

## [1.1.2] - 2026-10-26

### Fixed

- `commit-checks trailers` and `line-length`, and so their hooks,
  ended with a Python traceback and code 1
  when the message file was missing, a folder, or closed to the user.
  Now they end with `CC_ERR_USAGE` (10) and name the file.

## [1.1.1] - 2026-10-26

### Changed

- `untracked` counts the files past the first 20 on stderr, not on stdout,
  so that stdout holds paths alone.

### Fixed

- The hooks `line-length` and `trailers` ended a line of the message
  at a carriage return, a form feed or another character
  that Python takes for a line break, where git does not:
  a long line with a form feed in it passed `line-length`.
  Now a line ends at a newline alone, as in git.
- The hooks `line-length` and `trailers` skipped every line
  that starts with `#`, also in a message of `git commit -m` or `-F`,
  where git keeps such a line: a long line there passed.
  Now they skip a comment line only where git drops it:
  when the commit opens an editor, or under `commit.cleanup` set to `strip`.
- The hooks took `#` for the comment character
  even where `core.commentChar` or `core.commentString` names another one.
  Now they read it from the git config.
- A check said to run commit-checks inside a git repository
  also when git was missing or hung.
  Now each failure of git names its own next step.

## [1.1.0] - 2026-10-25

### Added

- The commit-msg hook `line-length` and the command `commit-checks line-length`:
  no line of the message, the subject included, is longer than 72 characters,
  and only a line that holds a URL may run past.
  It counts characters, not bytes,
  and skips the comments and the diff of `git commit --verbose`.

### Fixed

- The hook `trailers` failed on a message with trailers
  that was written in an editor:
  it took the files that git lists under the message, after `#` and a tab,
  for lines of the message.
  Now every line that starts with `#` counts as a comment,
  as it does for git in an editor.

## [1.0.1] - 2026-10-25

### Fixed

- The hooks ran only under Python 3.14.
  An older `python3` stopped at once: 3.12 and 3.13 with a `NameError`
  on the annotations, and 3.11 and older with a `SyntaxError`.
  They now run under Python 3.10 or newer,
  and `make check` runs the tests under 3.10 too.

## [1.0.0] - 2026-10-24

### Added

- The hooks `trailers`, `references`, `temporary-files` and `untracked-files`
  for pre-commit, and the command `commit-checks`, which runs them by hand too.

[keepachangelog]: https://keepachangelog.com/en/1.1.0/
[semver]: https://semver.org/spec/v2.0.0.html
[Unreleased]: https://github.com/BMTLab/commit-checks/compare/v1.7.0...HEAD
[1.7.0]: https://github.com/BMTLab/commit-checks/compare/v1.6.0...v1.7.0
[1.6.0]: https://github.com/BMTLab/commit-checks/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/BMTLab/commit-checks/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/BMTLab/commit-checks/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/BMTLab/commit-checks/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/BMTLab/commit-checks/compare/v1.1.4...v1.2.0
[1.1.4]: https://github.com/BMTLab/commit-checks/compare/v1.1.3...v1.1.4
[1.1.3]: https://github.com/BMTLab/commit-checks/compare/v1.1.2...v1.1.3
[1.1.2]: https://github.com/BMTLab/commit-checks/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/BMTLab/commit-checks/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/BMTLab/commit-checks/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/BMTLab/commit-checks/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/BMTLab/commit-checks/releases/tag/v1.0.0
