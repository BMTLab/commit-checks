# commit-checks

The checks of git hooks that only a commit can make:
the trailers of its message, the length of its lines and the other rules of its lines,
the references to the paths that it renames or deletes,
the format of the files that it adds or changes,
and the files that it adds or leaves out.

[![CI][ci-badge]][ci]

## Features

- The commit-msg hook `wrap-message` breaks the lines of a trailer again, in place,
  where one runs past 72 characters or ends with an article or a possessive,
  so a session may write each trailer on one line.
  A line ends at the end of each sentence, and a longer sentence breaks at its strongest pauses,
  after a comma rather than before a preposition.
  No line breaks after an article, or inside a code span or a quoted text that fits in a line,
  so that `git log --grep` still finds a command or a message that a trailer names.
- The commit-msg hook `add-session-trailer` adds `Session:` and the UUID of the session
  of Claude Code that makes the commit, from `CLAUDE_CODE_SESSION_ID`,
  before the trailers that name a person, so that `git blame` leads to the session,
  and its transcript to the request behind the commit.
  The terminal of the user and a commit on GitHub set no such variable,
  so their commits get no line, and neither do the commits made before the hook.
- The commit-msg hook `trailers` finds each line that looks like a trailer
  but that git does not parse, such as a key of two words,
  a continuation without its indent,
  or a blank line inside the block of trailers.
- The commit-msg hook `line-length` finds each line of the message,
  the subject too, that is longer than 72 characters;
  only a line that holds a URL may run past.
  It counts characters, not bytes, so a Cyrillic letter counts once.
- Four more commit-msg hooks hold the rules of the lines of the message:
  `subject-in-imperative-mood` finds a subject that starts with a word
  that ends with -ed, -ing or -s, as Added or Adds;
  `blank-line-after-subject` finds a body with no blank line after the subject;
  `message-without-dashes-or-curly-quotes` finds an en or em dash, a curly or low quote
  or a guillemet; and `line-ends-without-articles-or-possessives` finds a line
  that ends with an article or a possessive, whose noun would stand on the next line.
  Each reads the lines that git keeps, so the diff of `git commit --verbose` stays out.
- The hook `references` finds each line of the index
  that still names a path that the commit renames or deletes,
  so a move leaves no stale reference behind;
  a changelog may keep the old names,
  and any file may cite an old path from a commit that held it, as `1a2b3c4:docs/old.md`.
- The hook `temporary-files` stops a commit that adds a file
  that an editor, a merge or patch leaves behind,
  such as `notes.orig` or `.main.py.swp`.
- The hook `untracked-files` lists the untracked files
  that the commit leaves out, since the change may need one of them;
  it never stops a commit.
- The hook `file-format` checks each file that the commit adds or changes,
  as the index holds it: UTF-8 without a BOM, LF line ends,
  no space or tab at the end of a line,
  and a newline after the last line, with no blank line after it.
  Only a file that a commit touches has to move to the format,
  so a repository that holds many older files out of it can take the hook at once,
  where a check of the whole working tree would fail.
- `commit-checks file-format --fix FILE...` brings files to that format in place,
  with the same exceptions, so the hook passes a file after it, once the file is staged,
  where `.gitattributes` of the working tree and of the index agree.
- It needs nothing beyond Python and git,
  so pre-commit installs nothing for it,
  and it checks nothing that `make check` can check on the working tree.

## Install

commit-checks needs git 2.28 or newer and Python 3.10 or newer as `python3`.
`make install` links the script into `~/.local/bin` as `commit-checks`,
for a run by hand, as `commit-checks file-format --fix`; the hooks need no install.

A repository takes the hooks in its `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/BMTLab/commit-checks
    rev: v1.7.0
    hooks:
      - id: wrap-message
      - id: add-session-trailer
      - id: trailers
      - id: line-length
      - id: subject-in-imperative-mood
      - id: blank-line-after-subject
      - id: message-without-dashes-or-curly-quotes
      - id: line-ends-without-articles-or-possessives
      - id: references
      - id: temporary-files
      - id: untracked-files
      - id: file-format
```

`wrap-message` and `add-session-trailer` rewrite the file of the message,
so they stand first among the hooks of the message in the config, in that order,
before `committed` or any other one:
pre-commit runs the hooks in the order of the config.
The config also needs `default_install_hook_types: [pre-commit, commit-msg]`,
so that `pre-commit install` sets up the hook of the message too.
`pre-commit autoupdate --freeze` moves `rev` to the newest tag
and pins the commit of that tag, with the tag in a comment.
The path of a local checkout works as `repo` too, pinned to a commit.

## Usage

pre-commit runs the commands while git makes a commit,
and each one also runs by hand:

```bash
commit-checks wrap-message .git/COMMIT_EDITMSG
commit-checks add-session-trailer .git/COMMIT_EDITMSG
commit-checks trailers .git/COMMIT_EDITMSG
commit-checks line-length .git/COMMIT_EDITMSG
commit-checks line-ends .git/COMMIT_EDITMSG
commit-checks references --exclude 'docs/history/*.md'
commit-checks temporary
commit-checks untracked
commit-checks file-format --exclude 'tests/fixtures/**'
commit-checks file-format --fix notes.txt
```

- `wrap-message FILE`: it acts on each trailer that git parses, in the last paragraph,
  whose line runs past 72 characters and holds no URL, or ends with an article or a possessive.
  It reads such a trailer as one line, as git unfolds it:
  each break, with the spaces and tabs at the start of its continued line, as one space.
  Then it breaks the trailer again: each line at most 72 characters,
  and a continued line indented by two spaces.
  A line breaks at a single space only, and always at the end of a sentence.
  Where a sentence needs more lines, it breaks at the strongest pauses that keep the limit:
  after a semicolon or a colon, then after a comma,
  then before a conjunction or a relative pronoun, then before a preposition,
  and at another space only where no pause fits.
  Of two equal pauses, the later one ends the line.
  The widths of the lines do not count, so a line may end long before the limit.
  It never breaks after an article, a possessive or the key.
  A code span or a quoted text stays on one line where it fits;
  a token too long for any line, as a URL, stands alone on its line.
  A trailer whose lines keep the rules keeps its breaks, so a second run changes nothing,
  and so does a trailer whose value ends with an address, as `Co-Authored-By: Name <mail>`:
  GitHub reads one such line for each person.
  The subject, the rest of the body, the comments and the diff below the scissors
  keep every byte, and so does a trailer that git does not parse.
  Two cases still fail a later hook, since no break can mend them:
  a token too long for any line that holds no URL, as a long path,
  and an article as the last word of a trailer.
  It ends with 0, also when it changes the file.
- `add-session-trailer FILE`: where `CLAUDE_CODE_SESSION_ID` holds a UUID in lower case,
  as Claude Code sets it in the shell of each session, it adds `Session: UUID`
  to the last paragraph of the message, in place, where that paragraph holds trailers,
  before the trailers that name a person at its end, `Co-Authored-By` and `Signed-off-by`,
  so that the attribution stays last; a message without trailers gets the line
  as a paragraph of its own.
  A trailer that names the same session keeps the message as it is,
  and a `Session:` of another session stays beside the new one, as after an amend.
  The comments and the diff below the scissors keep every byte.
  It ends with 0, also when it changes the file, and where the variable is unset or holds no UUID.
- `trailers FILE`: every trailer of the message in FILE
  is one that git parses, and no blank line parts the trailers.
  A paragraph of prose may hold a line such as `Note: x`:
  only a paragraph that is mostly trailers counts as the block of trailers.
- `line-length FILE`: no line of the message in FILE,
  the subject included, is longer than 72 characters.
  A line that holds a URL, such as `See: https://...`, may run past.
- `imperative-mood FILE`: the subject, the first line that holds text,
  starts with no word of letters that ends with -ed, -ing or -s,
  apart from a word that ends with -as, -is, -ss or -us, as Focus,
  and from the verbs whose own ending looks alike, as Need, Feed or Bring.
- `blank-line FILE`: the line after the subject is blank.
- `dashes FILE`: no line holds an en or em dash, a curly single or double quote,
  a low quote or a guillemet.
- `line-ends FILE`: no line ends with a, the, an, its, his, their, our, your, my or whose,
  in any letter case but that of a capital A, which may be a name, as in "plan A".
- `references [--exclude GLOB]... [--variable NAME=GLOB]... [--general-name NAME]...`:
  no file of the index names a path
  that the commit renames or deletes, by its path,
  or by its file name when no other file of the index has that name.
  Where the index holds the old path with an extension, as `bin/tool.sh` for `bin/tool`,
  the file name stays in use, as the command that an install links,
  and the old path counts only where no dot follows it.
  A mention that ends a longer path of the index, as `modules/tool/home/tool.sh`
  after a move of `home/tool.sh` there, names that other file,
  also where that path starts after a slash of the mention,
  as in `${ROOT}/modules/tool/home/tool.sh` or `project/modules/tool/home/tool.sh`.
  A longer path that holds no path of the index, as `project/home/tool.sh`
  or `${ROOT}/home/tool.sh`, names the old one.
  `CHANGELOG.md` may name the old paths, and each `--exclude`
  leaves out more files, by a glob from the top of the repository.
  A path right after the hash of a commit and a colon, as `1a2b3c4:docs/old.md`,
  names the file as that commit holds it, so it is no reference to the old path.
  The hash is a whole word of 7 to 40 hex digits in lower case, or of the 64 of SHA-256.
  A path after `HEAD:`, `HEAD~1:` or a branch still counts,
  since these move on to commits without the path.
  A path after a tag counts too,
  since a tag looks like any other word before a colon, as in `host:docs/old.md`.
  Each `--variable` names a variable that stands for a folder,
  where a mention starts with it, as `${NAME}/`, `$NAME/`, `$(NAME)/` or `{NAME}/`.
  Each part of GLOB up to its last wildcard takes the folder at its place above the file,
  and the parts after it stay as written:
  with `--variable 'MODULE_DIRECTORY=modules/*'`,
  `${MODULE_DIRECTORY}/scripts/x.py` in `modules/m/tests/x.bats` names `modules/m/scripts/x.py`,
  so it passes after a move of `scripts/x.py` there.
  A variable that no `--variable` names may stand for the root,
  so `${ROOT}/scripts/x.py` still names `scripts/x.py`.
  A path after `~/`, `$HOME/`, `${HOME}/` or `$(HOME)/` names a file of the home,
  so `~/.claude/settings.json` names no file of the repository;
  `--variable HOME=GLOB` names the folder of the repository that mirrors the home,
  as `HOME=.` for a repository whose root is a home.
  `--variable` only lets a mention pass, and finds none:
  after a move of `modules/m/scripts/x.py` to `scripts/x.py`,
  the hook looks for the old path as text, so it misses `${MODULE_DIRECTORY}/scripts/x.py`.
  Each `--general-name` names a general file name, which a text uses for any file of that name,
  as `CLAUDE.local.md`, `SKILL.md` or `README.md`:
  after the rename or the deletion of the last file of that name,
  the hook still looks for a longer path that ends with it, as `docs/CLAUDE.local.md`,
  but not for the name alone, so a file of that name at the top is no longer looked for.
- `temporary`: the commit adds no file named like
  `*.orig`, `*.rej`, `*.bak`, `*.swp`, `*.swo`, `*~`, `.#*`, `#*#`, `*.tmp`,
  `.DS_Store` or `Thumbs.db`.
- `untracked`: the untracked files that git does not ignore, one per line;
  past the first 20, a line on stderr counts the rest.
- `file-format [--exclude GLOB]...`: each file that the commit adds, copies or changes
  is UTF-8 without a BOM, with LF line ends, no space, tab or CR at the end of a line,
  and a newline after its last line, with no blank line after it; an empty file passes.
  A tab at the start of a line, a form feed, and a CR inside a line stay.
  A file keeps its bytes when it is a link or a submodule,
  holds a byte that no text holds, such as NUL,
  is no UTF-8 text, such as UTF-16 or Latin-1,
  ends with `.bat`, `.cmd`, `.ps1`, `.diff` or `.patch` in any letter case,
  or has `-text` or `binary` in `.gitattributes`;
  a file that only moves or changes its mode keeps its bytes too.
  Each `--exclude` leaves out more files, by a glob from the top of the repository.
  A finding names the file and the fault, and the count of its lines with the first one,
  so a file of CRLF line ends takes one line:
  `notes.txt: a CR ends 12 lines, the first is line 1`.
- `file-format --fix [--] FILE...`: brings each FILE to the format, in place:
  it drops the BOM, the spaces, tabs and CRs at the ends of lines,
  and the blank lines at the end, and ends the last line with a newline.
  A file that the hook leaves alone keeps its bytes, and a line on stderr says why;
  `.gitattributes` counts as the working tree of the file holds it, in any repository,
  and a file outside a repository has no attributes.
  A link stays, and the file that it points at changes.
  It reads every file before it writes one, so a name that leads to no file changes no file,
  and a file in the format keeps its time of change.

Each finding is a line on stdout, and the lines on stderr say what to do.

## Exit codes

| Code  | Name                 | Meaning                                                         |
| ----- | -------------------- | --------------------------------------------------------------- |
| `0`   | success              | no finding                                                      |
| `10`  | `CC_ERR_USAGE`       | a wrong command line, or a file that it cannot read or write    |
| `20`  | `CC_ERR_TRAILERS`    | a line that looks like a trailer is none that git parses        |
| `30`  | `CC_ERR_REFERENCES`  | a file names a path that the commit renames or deletes          |
| `40`  | `CC_ERR_TEMPORARY`   | the commit adds a temporary file                                |
| `50`  | `CC_ERR_GIT`         | git failed, such as outside a repository                        |
| `60`  | `CC_ERR_LINE_LENGTH` | a line of the message is longer than 72 characters              |
| `70`  | `CC_ERR_FILE_FORMAT` | a file that the commit adds or changes breaks the file format   |
| `80`  | `CC_ERR_MOOD`        | the subject starts with no verb in the imperative mood          |
| `90`  | `CC_ERR_BLANK_LINE`  | no blank line parts the subject from the body                   |
| `100` | `CC_ERR_DASHES`      | a line of the message holds a dash or a curly quote             |
| `110` | `CC_ERR_LINE_ENDS`   | a line of the message ends with an article or a possessive      |
| `141` | closed pipe          | the reader of stdout or of stderr stopped early, as `head` does |

## How it works

`trailers`, `line-length` and the four rules of the lines drop the lines that git drops:
the diff of `git commit --verbose`, and the comments of the message.
A comment starts with `#`,
or with `core.commentChar` where the git config sets it,
and git drops the comments when the commit opens an editor,
or when `commit.cleanup` is `strip`.
`git commit -m` and `-F` keep them, and tell the hook so by `GIT_EDITOR=:`,
so the checks read those lines as text.
With `core.commentChar` set to `auto`, the hooks take `#`.
Run by hand, as `pre-commit run --hook-stage commit-msg`,
a message counts as one from an editor.
`trailers` then compares the last paragraph with the trailers
that `git interpret-trailers --parse` reads from it,
and `line-length` counts the characters of each line,
without the spaces at its end, which git drops too.
The four rules of the lines were patterns of `pygrep` in the config of each repository before;
on the messages that `git log --all` gives in the 32 repositories of the maintainer,
2922 after the duplicates on 2026-12-08, they refuse the same messages as the patterns,
which differ only where `pygrep` reads a line that git drops or keeps another way:
the diff of `--verbose`, which holds no `#`, and a comment that `-m` or `-F` keeps.
The other commands read the index, which holds what the commit adds:
`git diff --cached` gives the renames and the deletions,
and `git grep --cached` finds the old paths in the files that the commit keeps.
A directory that moves counts file by file,
so a reference to the directory itself stays unchecked.
`file-format` reads the index as well:
`git diff --cached --raw` names each file that the commit adds or changes, with its blob,
`git check-attr --cached` reads `.gitattributes` as the commit holds it,
and one run of `git cat-file --batch` gives the bytes of every blob.
So the working tree changes nothing,
such as a file that `core.autocrlf` gives CRLF line ends at checkout.
A byte that no text holds is a control byte of ASCII
other than BEL, BS, the tab, LF, VT, FF, CR and ESC, as `file` reads text.
`file-format --fix` takes its rules and its exceptions from the same functions as the hook,
so `--fix` removes each fault that the hook finds,
where `.gitattributes` of the working tree and of the index agree.
`add-session-trailer` takes the last paragraph for trailers by the same count as `trailers`:
at least as many lines of trailers as other lines.
So a block that git cannot parse still takes the line, and the finding of `trailers` stays.

## Development

```bash
make check    # the linters, the formats and the tests, as CI runs them
make hooks    # installs the git hooks of this repository, once per clone
```

The unit tests check the functions of the script under pytest and hypothesis.
The integration tests run the script in throwaway repositories
under `BATS_TEST_TMPDIR`, with a git config of their own.
`make check` runs the integration tests twice: with the `python3` of the machine,
and through `make test-floor` with Python 3.10, which uv brings,
since a hook runs under the `python3` of each machine that commits.
uv also brings ruff, mypy, ShellCheck, shfmt, pre-commit,
actionlint and zizmor, at the versions of `uv.lock`;
bats and [rumdl](https://rumdl.dev) come from PATH.
CI runs `make check` on GitHub for each push and pull request.

## License

MIT, see [LICENSE](LICENSE).

[ci-badge]: https://github.com/BMTLab/commit-checks/actions/workflows/ci.yml/badge.svg
[ci]: https://github.com/BMTLab/commit-checks/actions/workflows/ci.yml
