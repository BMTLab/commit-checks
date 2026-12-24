# commit-checks

commit-checks gives git hooks the checks that only a commit can make:
the trailers of the message and the length of its lines,
the references to the paths it moves, the format of the files it adds or changes,
and the files it adds or leaves out.
pre-commit runs it from `.pre-commit-hooks.yaml`, in the repositories that take its hooks.

Published: yes, on `github.com/BMTLab/commit-checks`.
No tracked file names a private repository, a path, a host or a program
that only the machine of the maintainer has.

## Map

- `commit-checks.py`: the one script.
- `.pre-commit-hooks.yaml`: the hooks that a repository takes by their ids.
- `tests/integration/commit-checks.bats`: the tests of the script,
  in throwaway repositories that `tests/helpers/test-helper.bash` makes under `BATS_TEST_TMPDIR`.
- `tests/unit/`: the tests of its functions, under pytest and hypothesis:
  a rule that holds for every input, such as how the lines of a message are kept,
  gets a property test there.
- `pyproject.toml`, `uv.lock`, `.python-version`: the tools of `make check`
  and of the hooks, their settings and their versions; there is no package.
- `Makefile`: every task; `make help` lists them.
- `.github/workflows/ci.yml`: the CI, which runs `make check` on GitHub;
  `.github/dependabot.yml` moves the pins of `uv.lock`, the hooks and the actions.

## Before and after a change

- Run `make check`: it must be green before you start and after you finish.
  `uv run pytest tests/unit -k NAME` runs the unit tests whose names match NAME,
  and `bats tests/integration/commit-checks.bats --filter NAME` those of the whole script.
- A check belongs here only when nothing but a commit can show it:
  the message, or the index against HEAD.
  What holds for the working tree, such as a linter, belongs in `make check`
  of the repository that wants it.
- A new hook gets its id in `.pre-commit-hooks.yaml`,
  its command in the script, a test, and a line in the README.
- The README keeps its order: Features, Install, Usage, Exit codes,
  How it works, Development and License.

## The code

- The code keeps to Python 3.10 and to the standard library, since a hook runs
  under the `python3` of each machine that commits, and a commit never waits for an install:
  ruff and mypy check it as 3.10, and `make test-floor` runs the bats tests there.
- git runs through `run_git` alone, with an argv list and a timeout,
  and its output is read as bytes.
- A value from the command line ends with `UsageError` before it reaches a function,
  whose own check raises `ValueError`, such as for a place outside a line.
- `file-format --fix` and `wrap-message` are the commands that change files:
  every other command reads the index or the message and changes nothing.
- `wrap-message` breaks a line only where `break_kind` lets it.
  `break_kind` takes the test of `line-ends` itself, so the hooks after it pass what it wrote,
  apart from two cases that no break can mend:
  a token too long for any line that holds no URL, as a long path, which `line-length` refuses,
  and an article or a possessive as the last word of a trailer, which `line-ends` refuses.
- The card, `--help` and the README list every exit code:
  10 for usage, 50 for git, and one code for each check in the other tens,
  and a test checks each `CC_ERR_*` there.
  141 is the status of a closed pipe, as when `head` stops reading,
  and stands in the three lists by hand, since it is no ten.

## Releases

- `VERSION` in the script and the CHANGELOG move together,
  under `## [Unreleased]` until a release.
- A release dates the section of its version, as `## [1.0.0] - 2026-10-24`,
  and the signed tag `vX.Y.Z` sits on that commit.
- A session of the maintainer pushes `main` and releases a new version without asking:
  `make check` passes first, and the review of the change agrees.
- Other repositories pin a release by the SHA of its tag,
  as `pre-commit autoupdate --freeze` writes it,
  so a change reaches them only when they move their `rev`.
  After a release, each repository of the maintainer that pins these hooks moves it
  in a commit of its own, with this command:

  ```bash
  pre-commit autoupdate --freeze --repo https://github.com/BMTLab/commit-checks
  ```
