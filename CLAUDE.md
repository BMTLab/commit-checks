# Working in this repository

commit-checks gives git hooks the checks that only a commit can make:
the trailers of the message and the length of its lines,
the references to the paths it moves, the format of the files it adds or changes,
and the files it adds or leaves out.
pre-commit runs it from `.pre-commit-hooks.yaml`,
in the repositories that take its hooks.

## Map

- `commit-checks.py`: the one script, in regions: Constants, Errors, git,
  Message, Trailers, Line length, Message rules, Wrap, References, Index, File format
  and Commands.
- `.pre-commit-hooks.yaml`: the hooks that a repository takes by their ids.
- `tests/integration/commit-checks.bats`: the tests of the script,
  in throwaway repositories that `tests/helpers/test-helper.bash` makes.
- `tests/unit/`: the tests of its functions, under pytest and hypothesis.
- `pyproject.toml`, `uv.lock`, `.python-version`: the tools of `make check`
  and of the hooks, their settings and their versions; there is no package.
- `Makefile`: every task; `make help` lists them.
- `.github/workflows/ci.yml`: the CI, which runs `make check` on GitHub;
  `.github/dependabot.yml` moves the pins of `uv.lock`, the hooks and the actions.
- `.pre-commit-config.yaml`, `committed.toml`: the git hooks of `make hooks`,
  which check only what a commit adds and its message.

## Before and after a change

- Run `make check`: it must be green before you start and after you finish.
- A check belongs here only when nothing but a commit can show it:
  the message, or the index against HEAD.
  What holds for the working tree, such as a linter, belongs in `make check`
  of the repository that wants it.
- A new hook gets its id in `.pre-commit-hooks.yaml`,
  its command in the script, a test, and a line in the README.
- Other repositories pin a release by the SHA of its tag,
  as `pre-commit autoupdate --freeze` writes it,
  so a change reaches them only when they move their `rev`.

## Language and punctuation

- Text, comments and messages are in simple English:
  one idea in each sentence, common words, and the active voice.
- A comment says why, or what the code does not show at a glance.
- No em dash, no en dash, no curly quotes and no guillemets:
  rumdl finds the dashes and the curly quotes in the Markdown files,
  and a hook finds all of them in the message of a commit.
- The README keeps its order: Features, Install, Usage, Exit codes,
  How it works, Development and License.

## Python

- The code keeps to Python 3.10, since a hook runs
  under the `python3` of each machine that commits:
  ruff and mypy check it as 3.10, and `make test-floor` runs the tests there.
- The standard library only, so a commit never waits for an install.
- git runs through `run_git` alone, with an argv list and a timeout,
  and its output is read as bytes.
- A failure that the script expects ends with its code and a message,
  and anything else shows its traceback.
- Each function checks the values of its arguments first, such as an empty name
  or a place outside a line, and raises `ValueError` with the argument and its value;
  a value from the command line ends with `UsageError` before it reaches one.
- `file-format --fix` and `wrap-message` are the commands that change files:
  every other command reads the index or the message and changes nothing.
- `wrap-message` breaks a line only where `break_kind` lets it,
  which takes the test of `line-ends` itself, so the hooks after it pass what it wrote,
  apart from two cases that no break can mend: a token too long for any line
  that holds no URL, as a long path, which `line-length` refuses,
  and an article or a possessive as the last word of a trailer, which `line-ends` refuses.

## Exit codes

The card, `--help` and the README list every code:
10 for usage, 50 for git, and one code for each check in the other tens,
and a test checks each `CC_ERR_*` there.
A new code takes the next free ten.
141 is the status of a closed pipe, as when `head` stops reading,
and stands in the three lists by hand, since it is no ten.

## Tests

- One rule per test, named as a sentence,
  in the sections Arrange, Act and Assert.
- A rule that holds for every input,
  such as how the lines of a message are kept,
  gets a property test of hypothesis in `tests/unit`.
- Each test makes its repository under `BATS_TEST_TMPDIR`,
  with a git config of its own, so the config of the machine changes nothing.

## Versions and git

- `VERSION` in the script and the CHANGELOG move together,
  under `## [Unreleased]` until a release.
- A release dates the section of its version, as `## [1.0.0] - 2026-10-24`,
  and the signed tag `vX.Y.Z` sits on that commit,
  in `github.com/BMTLab/commit-checks`, where other repositories take the hooks.
- One branch, `main`, and every commit is signed.
- A commit message has a subject in the imperative mood,
  of at most 72 characters, and a body of git trailers,
  such as `Why:`, `Rejected:` and `Verified:`.
  The hooks of `make hooks` check the subject, the trailers
  and the length of each line.
- Nothing is pushed without the word of the user.
