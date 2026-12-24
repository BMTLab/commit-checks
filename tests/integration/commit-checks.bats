#!/usr/bin/env bats
# shellcheck shell=bash

# Test commit-checks in throwaway repositories, as the git hooks of pre-commit run it.

bats_require_minimum_version 1.11.0

# shellcheck source=../helpers/test-helper.bash
source "${BATS_TEST_DIRNAME}/../helpers/test-helper.bash"

# region Setup

#######################################
# Give the test a scratch home and an empty repository, and enter the repository.
#######################################
function setup() {
  # sandbox_setup unsets GIT_EDITOR with every GIT_*, so a commit with an editor is the default;
  # a test without one sets GIT_EDITOR=: as git does.
  sandbox_setup
  make_repository
}

# endregion Setup

# region Helpers

#######################################
# Check that a file holds exactly the bytes given, its newlines at the end too,
# which a read through $(<FILE) would drop.
#
# Arguments:
#   1: The file.
#   2: Its bytes, with the escapes of printf %b.
#######################################
function file_holds() {
  local -r expected="${BATS_TEST_TMPDIR}/expected-bytes"

  printf '%b' "$2" >"${expected}"
  cmp -- "${expected}" "$1"
}

# endregion Helpers

# region Sandbox

@test "git and the script see a scratch home of the test, not the home of the user" {
  # Arrange: the scratch home of setup.

  # Act
  run --separate-stderr printenv HOME XDG_CONFIG_HOME

  # Assert
  ((status == 0))
  [[ "${output}" == "${BATS_TEST_TMPDIR}/home"$'\n'"${BATS_TEST_TMPDIR}/home/.config" ]]
}

@test "no variable of git, of the locale, of color or of a session from the shell reaches a test" {
  # Arrange
  local name
  local -a leaked=()

  # Act
  run --separate-stderr bash -c 'compgen -e'

  # Assert
  ((status == 0))
  for name in "${lines[@]}"; do
    case "${name}" in
      GIT_CONFIG_GLOBAL | GIT_CONFIG_NOSYSTEM) ;;
      GIT_* | LC_* | NO_COLOR | CLAUDE_CODE_SESSION_ID) leaked+=("${name}") ;;
      *) ;;
    esac
  done
  ((${#leaked[@]} == 0))
  [[ "${LANG}" == 'C.UTF-8' && "${TZ}" == 'UTC' ]]
}

# endregion Sandbox

# region Trailers

@test "a message whose trailers git parses passes" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: the parser lost a line' \
    '  at the end of a file.' 'Verified: make check.' 'Co-Authored-By: A <a@example.com>')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a continuation without its indent fails, and names the line" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: the parser lost a line' \
    'at the end of a file.' 'Verified: make check.')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == CC_ERR_TRAILERS))
  [[ "${output}" == 'git takes this line for no trailer: at the end of a file.' ]]
}

@test "a key of two words fails, and names the line" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.' 'Tested on: Ubuntu.' \
    'Verified: make check.')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == CC_ERR_TRAILERS))
  [[ "${output}" == 'git takes this line for no trailer: Tested on: Ubuntu.' ]]
}

@test "a blank line inside the trailers fails" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.' '' 'Verified: make check.')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == CC_ERR_TRAILERS))
  [[ "${output}" == *'a blank line parts this trailer from the last paragraph: Why: a reason.'* ]]
}

@test "a subject alone passes" {
  # Arrange
  local message

  message="$(write_message 'Fix a typo in the README')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == 0))
}

@test "prose with a colon in its last paragraph passes" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'The parser read one line too few,' \
    'so the last one went missing.' 'Note: the old files read fine.')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == 0))
}

@test "comments and the diff of --verbose stay out of the check" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.' \
    '# Please enter the commit message for your changes.' \
    '# ------------------------ >8 ------------------------' 'Broken: line' 'not a trailer')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == 0))
}

@test "the status that git writes under the message in an editor stays out of the check" {
  # Arrange
  local message

  # git writes each file of the status as # and a tab, without a space.
  message="$(write_message 'Fix the parser' '' 'Why: a reason.' 'Verified: make check.' '' \
    '# Please enter the commit message for your changes.' '#' \
    '# Changes to be committed:' $'#\tmodified:   main.py' '#')"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" trailers "${message}"

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

# endregion Trailers

# region Line length

#######################################
# Check that a line of 72 characters passes, however many bytes they take.
#
# Arguments:
#   1: The character that fills the line, such as a or ж.
#######################################
function a_line_of_72_characters_passes() {
  # Arrange
  local line message

  line="$(repeat_character "$1" 72)"
  message="$(write_message 'Fix the parser' '' "${line}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

#######################################
# Check that a line of 73 characters fails, and that the finding names it.
#
# Arguments:
#   1: The character that fills the line, such as a or ж.
#######################################
function a_line_of_73_characters_fails() {
  # Arrange
  local line message

  line="$(repeat_character "$1" 73)"
  message="$(write_message 'Fix the parser' '' "${line}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == CC_ERR_LINE_LENGTH))
  [[ "${output}" == "line 3 has 73 characters: ${line}" ]]
}

# A Cyrillic letter takes two bytes in UTF-8, and still counts as one character.
bats_test_function --description 'a line of 72 Latin letters passes' \
  -- a_line_of_72_characters_passes 'a'
bats_test_function --description 'a line of 72 Cyrillic letters passes' \
  -- a_line_of_72_characters_passes 'ж'
bats_test_function --description 'a line of 73 Latin letters fails, and names the line' \
  -- a_line_of_73_characters_fails 'a'
bats_test_function --description 'a line of 73 Cyrillic letters fails, and names the line' \
  -- a_line_of_73_characters_fails 'ж'

#######################################
# Check that a character which Python takes for a line break, but git does not,
# leaves its line whole, so that the line fails when it is too long.
#
# Arguments:
#   1: The character inside the line, such as a form feed.
#######################################
function a_break_that_git_keeps_leaves_the_line_whole() {
  # Arrange
  local start end line message

  start="$(repeat_character 'a' 60)"
  end="$(repeat_character 'b' 40)"
  line="${start}$1${end}"
  message="$(write_message 'Fix the parser' '' "${line}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == CC_ERR_LINE_LENGTH))
  [[ "${output}" == "line 3 has 101 characters: ${line}" ]]
}

bats_test_function --description 'a form feed inside a line leaves the line whole' \
  -- a_break_that_git_keeps_leaves_the_line_whole $'\f'
bats_test_function --description 'a carriage return inside a line leaves the line whole' \
  -- a_break_that_git_keeps_leaves_the_line_whole $'\r'

@test "a subject of 73 characters fails" {
  # Arrange
  local subject message

  subject="$(repeat_character 'A' 73)"
  message="$(write_message "${subject}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == CC_ERR_LINE_LENGTH))
  [[ "${output}" == "line 1 has 73 characters: ${subject}" ]]
}

@test "each line past the limit is named by its number" {
  # Arrange
  local line message

  line="$(repeat_character 'a' 80)"
  message="$(write_message 'Fix the parser' '' "${line}" 'A short line.' "${line}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == CC_ERR_LINE_LENGTH))
  [[ "${output}" == "line 3 has 80 characters: ${line}"$'\n'"line 5 has 80 characters: ${line}" ]]
}

@test "a line that holds a URL may run past the limit" {
  # Arrange
  local url message

  url='https://github.com/BMTLab/commit-checks/blob/main/README.md#how-it-works-in-full'
  message="$(write_message 'Fix the parser' '' 'Why: the parser lost a line.' "See: ${url}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == 0))
}

@test "the spaces at the end of a line do not count, since git drops them" {
  # Arrange
  local line message

  line="$(repeat_character 'a' 72)"
  message="$(write_message 'Fix the parser' '' "${line}   ")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == 0))
}

@test "a long comment line counts under git commit -m or -F, which keep it" {
  # Arrange
  local comment message

  comment="$(repeat_character 'a' 80)"
  comment="# ${comment}"
  message="$(write_message 'Fix the parser' '' "${comment}")"

  # Act
  run --separate-stderr env GIT_EDITOR=: "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == CC_ERR_LINE_LENGTH))
  [[ "${output}" == "line 3 has 82 characters: ${comment}" ]]
}

@test "commit.cleanup strip drops the comment lines without an editor too" {
  # Arrange
  local long_text message

  long_text="$(repeat_character 'a' 80)"
  message="$(write_message 'Fix the parser' '' "# ${long_text}")"
  git config commit.cleanup strip

  # Act
  run --separate-stderr env GIT_EDITOR=: "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == 0))
}

@test "core.commentChar names the comment lines" {
  # Arrange
  local long_text message

  long_text="$(repeat_character 'a' 80)"
  message="$(write_message 'Fix the parser' '' "; ${long_text}" \
    '; ------------------------ >8 ------------------------' "+${long_text}")"
  git config core.commentChar ';'

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == 0))
}

@test "a line that starts with # is text where core.commentChar names another character" {
  # Arrange
  local line message

  line="$(repeat_character 'a' 80)"
  line="# ${line}"
  message="$(write_message 'Fix the parser' '' "${line}")"
  git config core.commentChar ';'

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == CC_ERR_LINE_LENGTH))
  [[ "${output}" == "line 3 has 82 characters: ${line}" ]]
}

@test "comments, the status of git and the diff of --verbose stay out of the length check" {
  # Arrange
  local long_text message

  long_text="$(repeat_character 'a' 80)"
  message="$(write_message 'Fix the parser' '' "# ${long_text}" $'#\trenamed:    '"${long_text}" \
    '# ------------------------ >8 ------------------------' "+${long_text}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" line-length "${message}"

  # Assert
  ((status == 0))
}

# endregion Line length

# region Message rules

# The characters that the rule of dashes refuses, from their bytes,
# so that none of them stands in this file.
readonly EN_DASH=$'\xe2\x80\x93' EM_DASH=$'\xe2\x80\x94' LEFT_GUILLEMET=$'\xc2\xab'

#######################################
# Check that a rule of the lines of a message refuses a message, and names the line.
#
# Arguments:
#   1: The command of the rule.
#   2: The name of its exit code.
#   3: The finding on stdout.
#   4...: The lines of the message.
#######################################
function a_rule_of_the_lines_fails() {
  # Arrange
  local -r command="$1" code_name="$2" expected="$3"
  local message

  message="$(write_message "${@:4}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" "${command}" "${message}"

  # Assert
  ((status == ${!code_name}))
  [[ "${output}" == "${expected}" ]]
}

bats_test_function --description 'a subject that starts with a word in -ed fails' \
  -- a_rule_of_the_lines_fails imperative-mood CC_ERR_MOOD \
  'line 1 starts with Added, no verb in the imperative mood: Added the parser' 'Added the parser'
bats_test_function --description 'a subject that starts with a word in -s fails' \
  -- a_rule_of_the_lines_fails imperative-mood CC_ERR_MOOD \
  'line 1 starts with Adds, no verb in the imperative mood: Adds the parser' 'Adds the parser'
bats_test_function --description 'a subject that starts with a word in -ing fails' \
  -- a_rule_of_the_lines_fails imperative-mood CC_ERR_MOOD \
  'line 1 starts with Adding, no verb in the imperative mood: Adding the parser' 'Adding the parser'
bats_test_function --description 'a body right under the subject fails' \
  -- a_rule_of_the_lines_fails blank-line CC_ERR_BLANK_LINE \
  'line 2 follows the subject with no blank line between them: Why: a reason.' \
  'Fix the parser' 'Why: a reason.'
bats_test_function --description 'an en dash in the message fails, and is named' \
  -- a_rule_of_the_lines_fails dashes CC_ERR_DASHES \
  "line 3 holds the en dash: Why: a reason ${EN_DASH} and more." \
  'Fix the parser' '' "Why: a reason ${EN_DASH} and more."
bats_test_function --description 'a guillemet in the message fails, and is named' \
  -- a_rule_of_the_lines_fails dashes CC_ERR_DASHES \
  "line 3 holds the left-pointing double angle quotation mark: Why: ${LEFT_GUILLEMET}x." \
  'Fix the parser' '' "Why: ${LEFT_GUILLEMET}x."
bats_test_function --description 'a line that ends with an article fails, and names the word' \
  -- a_rule_of_the_lines_fails line-ends CC_ERR_LINE_ENDS \
  'line 3 ends with the: Why: the parser lost the' \
  'Fix the parser' '' 'Why: the parser lost the' '  last line.'
bats_test_function --description 'a line that ends with a possessive fails, and names the word' \
  -- a_rule_of_the_lines_fails line-ends CC_ERR_LINE_ENDS \
  'line 3 ends with its: Why: the parser lost its' \
  'Fix the parser' '' 'Why: the parser lost its' '  last line.'

#######################################
# Check that a rule of the lines of a message passes a message that keeps it.
#
# Arguments:
#   1: The command of the rule.
#   2...: The lines of the message.
#######################################
function a_rule_of_the_lines_passes() {
  # Arrange
  local -r command="$1"
  local message

  message="$(write_message "${@:2}")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" "${command}" "${message}"

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

bats_test_function --description 'a verb whose own ending looks like -ed passes as a subject' \
  -- a_rule_of_the_lines_passes imperative-mood 'Need a test of the parser'
bats_test_function --description 'a verb that ends with -us passes as a subject' \
  -- a_rule_of_the_lines_passes imperative-mood 'Focus the window'
bats_test_function --description 'a blank line after the subject passes' \
  -- a_rule_of_the_lines_passes blank-line 'Fix the parser' '' 'Why: a reason.'
bats_test_function --description 'a subject alone passes the rule of the blank line' \
  -- a_rule_of_the_lines_passes blank-line 'Fix the lexer'
bats_test_function --description 'straight quotes and a hyphen pass' \
  -- a_rule_of_the_lines_passes dashes 'Fix the parser' '' "Why: a \"quote\", 'one' and a-b."
bats_test_function --description 'a capital A at the end of a line passes, since it may be a name' \
  -- a_rule_of_the_lines_passes line-ends 'Fix the parser' '' 'Why: as in plan A'
bats_test_function --description 'her at the end of a line passes, since it may be an object' \
  -- a_rule_of_the_lines_passes line-ends 'Fix the parser' '' 'Why: we ask her'

@test "a comment with a dash passes where git drops the comments" {
  # Arrange: a commit with an editor, the default of setup.
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.' "# a comment ${EM_DASH} dropped")"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" dashes "${message}"

  # Assert
  ((status == 0))
}

@test "a comment with a dash fails under git commit -F, which keeps it" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.' "# a comment ${EM_DASH} kept")"

  # Act
  GIT_EDITOR=: run --separate-stderr "${COMMIT_CHECKS}" dashes "${message}"

  # Assert
  ((status == CC_ERR_DASHES))
}

@test "the diff of git commit --verbose stays out of the rules of the lines" {
  # Arrange: a diff that ends a line with the, and holds an en dash.
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.' \
    '# ------------------------ >8 ------------------------' \
    '+ ends with the' "+ holds ${EN_DASH} a dash")"

  # Act
  # shellcheck disable=SC2016 # The snippet expands its arguments in a shell of its own.
  run --separate-stderr bash -c '"$1" line-ends "$2" && "$1" dashes "$2"' _ "${COMMIT_CHECKS}" "${message}"

  # Assert
  ((status == 0))
}

# endregion Message rules

# region Wrap

# A trailer of one line, as a session may write it, that runs past 72 characters.
readonly LONG_TRAILER='Why: the parser of the configuration lost the last line of a file when the file ended without a newline, so a key at the end went missing.'

@test "wrap-message breaks a long trailer at pauses, and line-length and line-ends then pass" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' "${LONG_TRAILER}" 'Verified: make check.')"

  # Act
  GIT_EDITOR=: run --separate-stderr "${COMMIT_CHECKS}" wrap-message "${message}"

  # Assert
  ((status == 0))
  [[ "${stderr}" == 'commit-checks: broke the lines of Why again, at pauses' ]]
  file_holds "${message}" 'Fix the parser\n\nWhy: the parser of the configuration lost the last line of a file\n  when the file ended without a newline,\n  so a key at the end went missing.\nVerified: make check.\n'
  GIT_EDITOR=: "${COMMIT_CHECKS}" line-length "${message}"
  GIT_EDITOR=: "${COMMIT_CHECKS}" line-ends "${message}"
}

@test "wrap-message leaves a message whose trailers keep the rules as it is, byte for byte" {
  # Arrange
  local message
  local -r copy="${BATS_TEST_TMPDIR}/copy"

  message="$(write_message 'Fix the parser' '' 'Why: a short reason,' '  on two lines.' 'Verified: make check.')"
  cp -- "${message}" "${copy}"

  # Act
  GIT_EDITOR=: run --separate-stderr "${COMMIT_CHECKS}" wrap-message "${message}"

  # Assert
  ((status == 0))
  [[ -z "${stderr}" ]]
  cmp -- "${copy}" "${message}"
}

@test "wrap-message keeps a byte that is no UTF-8 in the subject" {
  # Arrange
  local -r message="${BATS_TEST_TMPDIR}/COMMIT_EDITMSG"

  printf 'Fix caf\xe9\n\n%s\n' "${LONG_TRAILER}" >"${message}"

  # Act
  GIT_EDITOR=: run --separate-stderr "${COMMIT_CHECKS}" wrap-message "${message}"

  # Assert
  ((status == 0))
  file_holds "${message}" 'Fix caf\xe9\n\nWhy: the parser of the configuration lost the last line of a file\n  when the file ended without a newline,\n  so a key at the end went missing.\n'
}

@test "a commit-msg hook of git with wrap-message first commits the trailers broken again" {
  # Arrange: a hook of git that wraps the message, then checks its lines, as pre-commit runs them.
  local -r hook="${REPOSITORY}/.git/hooks/commit-msg"
  local message
  local committed

  # shellcheck disable=SC2016 # The hook expands its own arguments when git runs it.
  printf '#!/bin/sh\nset -e\n"$0.wrap" wrap-message "$1"\n"$0.wrap" line-length "$1"\n"$0.wrap" line-ends "$1"\n' >"${hook}"
  ln -s -- "${COMMIT_CHECKS}" "${hook}.wrap"
  chmod +x -- "${hook}"
  printf 'readme\n' >README.md
  git add -- README.md
  message="$(write_message 'Add the readme' '' "${LONG_TRAILER}")"

  # Act
  run --separate-stderr git commit -q -F "${message}"

  # Assert
  ((status == 0))
  committed="$(git log -1 --format=%B)"
  [[ "${committed}" == $'Add the readme\n\nWhy: the parser of the configuration lost the last line of a file\n  when the file ended without a newline,\n  so a key at the end went missing.' ]]
}

@test "wrap-message ends with CC_ERR_USAGE at a message file that it cannot write" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' "${LONG_TRAILER}")"
  chmod 444 -- "${message}"

  # Act
  GIT_EDITOR=: run --separate-stderr "${COMMIT_CHECKS}" wrap-message "${message}"

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr_lines[0]}" == "commit-checks: cannot write the message file ${message}: Permission denied" ]]
}

# endregion Wrap

# region Session

# The UUIDs of two sessions of Claude Code, as the variable of the shell of an agent holds them.
readonly SESSION_ID='6a3cc73a-b5d0-468d-b6a3-bd8e4847ba6a'
readonly SECOND_SESSION_ID='0b238743-681a-4129-8c6d-1216dd29416e'
readonly AUTHOR='Co-Authored-By: Claude <noreply@anthropic.com>'

#######################################
# Make a commit-msg hook of git that adds the trailer, then checks the trailers,
# as pre-commit runs them.
#
# Globals:
#   REPOSITORY: The repository of the test.
#######################################
function install_session_hook() {
  local -r hook="${REPOSITORY}/.git/hooks/commit-msg"

  # shellcheck disable=SC2016 # The hook expands its own arguments when git runs it.
  printf '#!/bin/sh\nset -e\n"$0.checks" add-session-trailer "$1"\n"$0.checks" trailers "$1"\n' >"${hook}"
  ln -s -- "${COMMIT_CHECKS}" "${hook}.checks"
  chmod +x -- "${hook}"
}

@test "add-session-trailer adds Session before Co-Authored-By where a session of Claude Code commits" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.' "${AUTHOR}")"

  # Act
  CLAUDE_CODE_SESSION_ID="${SESSION_ID}" GIT_EDITOR=: run --separate-stderr \
    "${COMMIT_CHECKS}" add-session-trailer "${message}"

  # Assert
  ((status == 0))
  [[ "${stderr}" == "commit-checks: added Session: ${SESSION_ID}" ]]
  file_holds "${message}" "Fix the parser\n\nWhy: a reason.\nSession: ${SESSION_ID}\n${AUTHOR}\n"
}

#######################################
# Check that add-session-trailer leaves a message as it is, byte for byte,
# where no session of Claude Code makes the commit.
#
# Arguments:
#   1: The value of CLAUDE_CODE_SESSION_ID, or unset for none.
#######################################
function no_session_leaves_the_message_as_it_is() {
  # Arrange
  local message
  local -r copy="${BATS_TEST_TMPDIR}/copy"

  message="$(write_message 'Fix the parser' '' 'Why: a reason.')"
  cp -- "${message}" "${copy}"
  if [[ "$1" != 'unset' ]]; then
    export CLAUDE_CODE_SESSION_ID="$1"
  fi

  # Act
  GIT_EDITOR=: run --separate-stderr "${COMMIT_CHECKS}" add-session-trailer "${message}"

  # Assert
  ((status == 0))
  [[ -z "${stderr}" ]]
  cmp -- "${copy}" "${message}"
}

bats_test_function --description 'add-session-trailer leaves the message as it is where the variable is unset' \
  -- no_session_leaves_the_message_as_it_is unset
bats_test_function --description 'add-session-trailer leaves the message as it is where the variable holds no UUID' \
  -- no_session_leaves_the_message_as_it_is 'local_f169a4b6-55e7-4de2-a986-5823412e226d'

@test "a commit-msg hook of git with add-session-trailer commits the Session of the session" {
  # Arrange
  local message
  local committed
  local session

  install_session_hook
  printf 'readme\n' >README.md
  git add -- README.md
  message="$(write_message 'Add the readme' '' 'Why: a reason.' "${AUTHOR}")"

  # Act
  CLAUDE_CODE_SESSION_ID="${SESSION_ID}" run --separate-stderr git commit -q -F "${message}"

  # Assert
  ((status == 0))
  committed="$(git log -1 --format=%B)"
  [[ "${committed}" == $'Add the readme\n\nWhy: a reason.\nSession: '"${SESSION_ID}"$'\n'"${AUTHOR}" ]]
  session="$(git log -1 --format='%(trailers:key=Session,valueonly)')"
  [[ "${session}" == "${SESSION_ID}" ]]
}

@test "an amend of a second session keeps the Session of the first and adds its own" {
  # Arrange: a commit of the first session.
  local message
  local committed

  install_session_hook
  printf 'readme\n' >README.md
  git add -- README.md
  message="$(write_message 'Add the readme' '' 'Why: a reason.' "${AUTHOR}")"
  CLAUDE_CODE_SESSION_ID="${SESSION_ID}" git commit -q -F "${message}"

  # Act
  CLAUDE_CODE_SESSION_ID="${SECOND_SESSION_ID}" run --separate-stderr git commit -q --amend --no-edit

  # Assert
  ((status == 0))
  committed="$(git log -1 --format=%B)"
  [[ "${committed}" == $'Add the readme\n\nWhy: a reason.\nSession: '"${SESSION_ID}"$'\nSession: '"${SECOND_SESSION_ID}"$'\n'"${AUTHOR}" ]]
}

@test "add-session-trailer ends with CC_ERR_USAGE at a message file that it cannot write" {
  # Arrange
  local message

  message="$(write_message 'Fix the parser' '' 'Why: a reason.')"
  chmod 444 -- "${message}"

  # Act
  CLAUDE_CODE_SESSION_ID="${SESSION_ID}" GIT_EDITOR=: run --separate-stderr \
    "${COMMIT_CHECKS}" add-session-trailer "${message}"

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr_lines[0]}" == "commit-checks: cannot write the message file ${message}: Permission denied" ]]
}

# endregion Session

# region References

@test "a reference to a renamed file fails, and names the file and the line" {
  # Arrange
  commit_files 'rules/agents.md' 'The rules.' 'README.md' $'# Notes\n\nSee rules/agents.md.'
  git mv -- rules/agents.md rules/machines.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:3: names rules/agents.md, which this commit renames to rules/machines.md' ]]
}

@test "a reference to a deleted file fails" {
  # Arrange
  commit_files 'docs/old.md' 'Old text.' 'README.md' 'Read old.md first.'
  git rm -q -- docs/old.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:1: names old.md, which this commit deletes' ]]
}

@test "a commit without a rename or a deletion passes" {
  # Arrange
  commit_files 'README.md' 'See notes.md.' 'notes.md' 'Notes.'
  printf 'More notes.\n' >>notes.md
  git add -- notes.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a name that another file still has counts only as the full path" {
  # Arrange
  commit_files 'README.md' 'See sub/README.md, or the README.md of each folder.' \
    'sub/README.md' 'Sub.' 'other/README.md' 'Other.'
  git rm -q -- sub/README.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:1: names sub/README.md, which this commit deletes' ]]
}

@test "a general name of a deleted file counts only as its whole path" {
  # Arrange: the last CLAUDE.local.md, which a doc names as the file that a tool reads.
  commit_files 'app/CLAUDE.local.md' 'Notes.' \
    'README.md' $'Claude Code reads CLAUDE.local.md beside CLAUDE.md.\nSee app/CLAUDE.local.md.'
  git rm -q -- app/CLAUDE.local.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references --general-name CLAUDE.local.md

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:2: names app/CLAUDE.local.md, which this commit deletes' ]]
}

@test "a general name of a deleted file at the top is no reference" {
  # Arrange
  commit_files 'CLAUDE.local.md' 'Notes.' 'README.md' 'Claude Code reads CLAUDE.local.md.'
  git rm -q -- CLAUDE.local.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references --general-name CLAUDE.local.md

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "without --general-name, the file name of the last file of that name is a reference" {
  # Arrange
  commit_files 'app/CLAUDE.local.md' 'Notes.' 'README.md' 'Claude Code reads CLAUDE.local.md.'
  git rm -q -- app/CLAUDE.local.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:1: names CLAUDE.local.md, which this commit deletes' ]]
}

@test "a longer name that holds the old one is no reference" {
  # Arrange
  commit_files 'old.md' 'Old.' 'README.md' 'See my-old.md and old.mdx.'
  git rm -q -- old.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
}

@test "a new path that ends with the old one is no reference to it" {
  # Arrange: a move of home/tool.sh into the home of a module, which the README names.
  commit_files 'home/tool.sh' 'Tool.' 'README.md' 'Run home/tool.sh.'
  mkdir -p -- modules/tool/home
  git mv -- home/tool.sh modules/tool/home/tool.sh
  printf '%s\n' 'Run modules/tool/home/tool.sh.' >README.md
  git add -- README.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a longer path that the index does not hold still names the old one" {
  # Arrange: the old path, seen from the folder above the repository.
  commit_files 'home/tool.sh' 'Tool.' 'README.md' 'Run project/home/tool.sh.'
  mkdir -p -- modules/tool/home
  git mv -- home/tool.sh modules/tool/home/tool.sh

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:1: names home/tool.sh, which this commit renames to modules/tool/home/tool.sh' ]]
}

# Regression: a move into a module failed at "${REPOSITORY_ROOT}/modules/NAME/scripts/x.py".
# shellcheck disable=SC2016 # The test file names the variable as text, which never expands.
@test "a new path after a variable of the root is no reference to the old one" {
  # Arrange: a move of scripts/x.py into a module, which a test names from the root.
  commit_files 'scripts/x.py' 'X.' 'tests/x.bats' 'run "${ROOT}/scripts/x.py"'
  mkdir -p -- modules/m/scripts
  git mv -- scripts/x.py modules/m/scripts/x.py
  printf '%s\n' 'run "${ROOT}/modules/m/scripts/x.py"' >tests/x.bats
  git add -- tests/x.bats

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

# shellcheck disable=SC2016 # The test file names the variable as text, which never expands.
@test "the old path after a variable of the root still names the old one" {
  # Arrange
  commit_files 'scripts/x.py' 'X.' 'tests/x.bats' 'run "${ROOT}/scripts/x.py"'
  mkdir -p -- modules/m/scripts
  git mv -- scripts/x.py modules/m/scripts/x.py

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'tests/x.bats:1: names scripts/x.py, which this commit renames to modules/m/scripts/x.py' ]]
}

# shellcheck disable=SC2016 # The test file names the variable as text, which never expands.
@test "a path after a variable of --variable counts from the folder that the variable stands for" {
  # Arrange: a move of scripts/x.py into module m, whose test names it from the module.
  commit_files 'scripts/x.py' 'X.' 'modules/m/tests/x.bats' 'run "${ROOT}/scripts/x.py"'
  mkdir -p -- modules/m/scripts
  git mv -- scripts/x.py modules/m/scripts/x.py
  printf '%s\n' 'run "${MODULE_DIRECTORY}/scripts/x.py"' >modules/m/tests/x.bats
  git add -- modules/m/tests/x.bats

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references --variable 'MODULE_DIRECTORY=modules/*'

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

# shellcheck disable=SC2016 # The test file names the variable as text, which never expands.
@test "without --variable, the old path after a variable names the old one" {
  # Arrange
  commit_files 'scripts/x.py' 'X.' 'modules/m/tests/x.bats' 'run "${ROOT}/scripts/x.py"'
  mkdir -p -- modules/m/scripts
  git mv -- scripts/x.py modules/m/scripts/x.py
  printf '%s\n' 'run "${MODULE_DIRECTORY}/scripts/x.py"' >modules/m/tests/x.bats
  git add -- modules/m/tests/x.bats

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'modules/m/tests/x.bats:1: names scripts/x.py, which this commit renames to modules/m/scripts/x.py' ]]
}

# shellcheck disable=SC2016 # The test file names the variable as text, which never expands.
@test "a variable that --variable leaves out still names the old path in a file of the module" {
  # Arrange: the line that a move into a module leaves behind when nobody changes it.
  commit_files 'scripts/x.py' 'X.' 'tests/x.bats' 'run "${ROOT}/scripts/x.py"'
  mkdir -p -- modules/m/scripts modules/m/tests
  git mv -- scripts/x.py modules/m/scripts/x.py
  git mv -- tests/x.bats modules/m/tests/x.bats

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references --variable 'MODULE_DIRECTORY=modules/*'

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'modules/m/tests/x.bats:1: names scripts/x.py, which this commit renames to modules/m/scripts/x.py' ]]
}

#######################################
# Check that a path after a mark of the home names a file of the home,
# so the deletion of the file of the same path at the root of the repository passes.
#
# Arguments:
#   1: The line that names the file of the home.
#######################################
function a_path_of_the_home_is_no_reference() {
  # Arrange
  commit_files '.claude/settings.json' '{}' 'README.md' "$1"
  git rm -q -- .claude/settings.json

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

# Regression: references read ~/.claude/settings.json as the deleted file of the root.
# shellcheck disable=SC2016 # The line of the test holds the backticks of Markdown, which never run.
bats_test_function --description 'a path after ~/ names a file of the home, not one of the root' \
  -- a_path_of_the_home_is_no_reference 'In `~/.claude/settings.json`, for both events'
# shellcheck disable=SC2016 # The line of the test names HOME as text, which never expands.
bats_test_function --description 'a path after the variable HOME of the shell names a file of the home' \
  -- a_path_of_the_home_is_no_reference 'cat "$HOME/.claude/settings.json"'
# shellcheck disable=SC2016 # The line of the test names HOME as text, which never expands.
bats_test_function --description 'a path after the variable HOME in braces names a file of the home' \
  -- a_path_of_the_home_is_no_reference 'cat "${HOME}/.claude/settings.json"'
# shellcheck disable=SC2016 # The line of the test names HOME as text, which never expands.
bats_test_function --description 'a path after the variable HOME of make names a file of the home' \
  -- a_path_of_the_home_is_no_reference 'cat $(HOME)/.claude/settings.json'

# shellcheck disable=SC2016 # The line of the test holds the backticks of Markdown, which never run.
@test "the deleted path without a mark of the home still names the file of the root" {
  # Arrange: a line in the form that a CLAUDE.md gives a file of its repository.
  commit_files '.claude/settings.json' '{}' \
    'CLAUDE.md' '- `.claude/settings.json`: the plugin settings of a session here'
  git rm -q -- .claude/settings.json

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'CLAUDE.md:1: names .claude/settings.json, which this commit deletes' ]]
}

# shellcheck disable=SC2016 # The line of the test holds the backticks of Markdown, which never run.
@test "--variable HOME=. makes a path after ~/ name the file of the root again" {
  # Arrange: a repository whose root is a home.
  commit_files '.bashrc' 'alias ll=ls' 'README.md' 'Edit `~/.bashrc`.'
  git rm -q -- .bashrc

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references --variable 'HOME=.'

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:1: names .bashrc, which this commit deletes' ]]
}

@test "a file that takes an extension keeps its name, and its new path is no reference to the old one" {
  # Arrange
  commit_files 'bin/tool' 'Tool.' 'README.md' 'Run tool, or edit bin/tool.sh.'
  git mv -- bin/tool bin/tool.sh

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "the old path of a file that took an extension still counts where no dot follows it" {
  # Arrange
  commit_files 'bin/tool' 'Tool.' 'README.md' 'Edit (bin/tool) first.'
  git mv -- bin/tool bin/tool.sh

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'README.md:1: names bin/tool, which this commit renames to bin/tool.sh' ]]
}

@test "a deleted link beside its file with an extension leaves its name to that file" {
  # Arrange: a command bin/tool, a link to bin/tool.sh, which the commit takes away.
  mkdir -p -- bin
  ln -s -- tool.sh bin/tool
  git add -- bin/tool
  commit_files 'bin/tool.sh' 'Tool.' 'README.md' 'Run tool.'
  git rm -q -- bin/tool

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

# Regression: from a folder, git grep printed ../README.md, and references read it from the top,
# so a file that took an extension failed as a mention of its old path.
@test "from a folder, a file that takes an extension keeps its name in references" {
  # Arrange
  commit_files 'bin/tool' 'Tool.' 'README.md' 'Run bin/tool.sh.'
  git mv -- bin/tool bin/tool.sh
  mkdir -- folder
  cd -- folder || return

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

# Regression: from a folder, --variable matched no folder of ../modules/m/tests/x.bats,
# so a path after its variable passed as a path of the home.
# shellcheck disable=SC2016 # The test file names the variable as text, which never expands.
@test "from a folder, a path after a variable of --variable still names the old path" {
  # Arrange
  commit_files 'modules/m/home/.toolrc' 'Settings.' \
    'modules/m/tests/x.bats' 'cat "${HOME}/.toolrc"'
  git mv -- modules/m/home/.toolrc modules/m/home/.toolconf
  mkdir -- folder
  cd -- folder || return

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references --variable 'HOME=modules/*/home'

  # Assert
  ((status == CC_ERR_REFERENCES))
  [[ "${output}" == 'modules/m/tests/x.bats:1: names .toolrc, which this commit renames to modules/m/home/.toolconf' ]]
}

# Regression: references took 1a2b3c4:docs/old.md, which cites the commit that held the file,
# for a reference to the deleted docs/old.md.
@test "a deleted path after the hash of a commit and a colon is no reference" {
  # Arrange: no other file has the name, so the hook looks for the path and for the name alone.
  commit_files 'docs/old.md' 'Old text.' 'README.md' 'Raw: 1a2b3c4:docs/old.md.'
  git rm -q -- docs/old.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "CHANGELOG.md may name the old path" {
  # Arrange
  commit_files 'old.md' 'Old.' 'CHANGELOG.md' 'Renamed old.md to new.md.'
  git mv -- old.md new.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references

  # Assert
  ((status == 0))
}

@test "--exclude leaves a file out of the search" {
  # Arrange
  commit_files 'old.md' 'Old.' 'docs/history.md' 'Once there was old.md.'
  git rm -q -- old.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" references --exclude 'docs/*.md'

  # Assert
  ((status == 0))
}

# endregion References

# region Temporary and untracked files

#######################################
# Check that a commit which adds a temporary file fails, and names it.
#
# Arguments:
#   1: The name of the file, such as notes.orig.
#######################################
function a_temporary_file_fails() {
  # Arrange
  local -r name="$1"

  commit_files 'README.md' 'Readme.'
  printf 'left behind\n' >"${name}"
  git add -f -- "${name}"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" temporary

  # Assert
  ((status == CC_ERR_TEMPORARY))
  [[ "${output}" == "${name}" ]]
}

for temporary_name in notes.orig fix.rej config.bak .notes.md.swp notes.md~; do
  bats_test_function --description "a commit that adds ${temporary_name} fails" \
    -- a_temporary_file_fails "${temporary_name}"
done

@test "a commit of ordinary files passes the temporary check" {
  # Arrange
  commit_files 'README.md' 'Readme.'
  printf 'code\n' >main.sh
  git add -- main.sh

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" temporary

  # Assert
  ((status == 0))
}

# Regression: a path that is no UTF-8 ended temporary with a traceback and code 1.
@test "a finding names a path that is no UTF-8 by its bytes, under a UTF-8 locale" {
  # Arrange
  local name

  printf -v name 'caf\xe9.orig'
  printf 'left behind\n' >"${name}"
  git add -f -- "${name}"

  # Act
  run --separate-stderr env LC_ALL=en_US.UTF-8 "${COMMIT_CHECKS}" temporary

  # Assert
  ((status == CC_ERR_TEMPORARY))
  [[ "${output}" == "${name}" ]]
}

@test "untracked lists the files that the commit leaves out, and passes" {
  # Arrange
  commit_files 'README.md' 'Readme.'
  printf 'draft\n' >draft.md

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" untracked

  # Assert
  ((status == 0))
  [[ "${output}" == 'draft.md' ]]
}

@test "untracked leaves out the files that .gitignore names" {
  # Arrange
  commit_files '.gitignore' '*.log'
  printf 'noise\n' >build.log

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" untracked

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "past the first 20 untracked files, a line on stderr counts the rest" {
  # Arrange
  local number

  commit_files 'README.md' 'Readme.'

  for number in {1..22}; do
    printf 'draft\n' >"draft-${number}.md"
  done

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" untracked

  # Assert
  ((status == 0))
  ((${#lines[@]} == 20))
  [[ "${stderr}" == 'commit-checks: and 2 more untracked files' ]]
}

# endregion Temporary and untracked files

# region File format

#######################################
# Check that a commit which adds a file out of the format fails, and names the fault.
#
# Arguments:
#   1: The bytes of the file, with the escapes of printf %b.
#   2: The finding on stdout.
#######################################
function a_fault_of_format_fails() {
  # Arrange
  printf '%b' "$1" >notes.txt
  git add -- notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  [[ "${output}" == "notes.txt: $2" ]]
}

bats_test_function --description 'a file that starts with a BOM fails' \
  -- a_fault_of_format_fails '\xef\xbb\xbfalpha\n' 'the file starts with a BOM'
bats_test_function --description 'a CRLF line end fails, and names its line' \
  -- a_fault_of_format_fails 'alpha\nbeta\r\n' 'a CR ends line 2'
bats_test_function --description 'a space at the end of a line fails, and names its line' \
  -- a_fault_of_format_fails 'alpha \nbeta\n' 'a space or a tab ends line 1'
bats_test_function --description 'a tab at the end of a line fails, and names its line' \
  -- a_fault_of_format_fails 'alpha\nbeta\t\n' 'a space or a tab ends line 2'
bats_test_function --description 'a last line without its newline fails' \
  -- a_fault_of_format_fails 'alpha\nbeta' 'the last line ends with no newline'
bats_test_function --description 'a blank line after the last line fails' \
  -- a_fault_of_format_fails 'alpha\n\n' 'the file ends with a blank line'
bats_test_function --description 'blank lines after the last line fail, and the finding counts them' \
  -- a_fault_of_format_fails 'alpha\n\n\n' 'the file ends with 2 blank lines'
bats_test_function --description 'a CRLF file fails on one line, with the count of its lines' \
  -- a_fault_of_format_fails 'alpha\r\nbeta\r\ngamma\r\n' 'a CR ends 3 lines, the first is line 1'

@test "each fault of each file stands on a line of its own, and stderr says what to do" {
  # Arrange
  printf '\xef\xbb\xbfalpha \n' >a.md
  printf 'beta' >b.txt
  printf 'gamma\n' >c.txt
  git add -- a.md b.txt c.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  ((${#lines[@]} == 3))
  [[ "${lines[0]}" == 'a.md: the file starts with a BOM' ]]
  [[ "${lines[1]}" == 'a.md: a space or a tab ends line 1' ]]
  [[ "${lines[2]}" == 'b.txt: the last line ends with no newline' ]]
  [[ "${stderr}" == *'as commit-checks file-format --fix FILE... does:'* ]]
  [[ "${stderr}" == *'commit that change of format alone, before the change of the text;'* ]]
  [[ "${stderr}" == *'a file that must keep its bytes gets -text in .gitattributes,'* ]]
}

@test "a file in the format passes, with a tab at the start of a line and a CR inside one" {
  # Arrange
  printf 'alpha\n\tbeta\ngamma\rdelta\n' >notes.txt
  git add -- notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

#######################################
# Check that a file which must keep its bytes passes, though they break the format.
#
# Arguments:
#   1: The name of the file.
#   2: Its bytes, with the escapes of printf %b.
#######################################
function a_file_that_keeps_its_bytes_passes() {
  # Arrange
  printf '%b' "$2" >"$1"
  git add -- "$1"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

bats_test_function --description 'a .bat file keeps its CRLF' \
  -- a_file_that_keeps_its_bytes_passes 'start.bat' 'echo off\r\n'
bats_test_function --description 'a .cmd file keeps its CRLF' \
  -- a_file_that_keeps_its_bytes_passes 'start.cmd' 'echo off\r\n'
bats_test_function --description 'a .BAT file in capitals keeps its CRLF' \
  -- a_file_that_keeps_its_bytes_passes 'START.BAT' 'echo off\r\n'
bats_test_function --description 'a .ps1 file keeps its BOM' \
  -- a_file_that_keeps_its_bytes_passes 'setup.ps1' '\xef\xbb\xbfWrite-Host\r\n'
bats_test_function --description 'a .patch file keeps the spaces at the ends of its lines' \
  -- a_file_that_keeps_its_bytes_passes 'fix.patch' ' context \n'
bats_test_function --description 'a .diff file keeps the spaces at the ends of its lines' \
  -- a_file_that_keeps_its_bytes_passes 'fix.diff' ' context \n'
bats_test_function --description 'a UTF-16 file keeps its bytes' \
  -- a_file_that_keeps_its_bytes_passes 'utf16.txt' '\xff\xfea\x00\r\x00\n\x00'
bats_test_function --description 'a Latin-1 file keeps its bytes' \
  -- a_file_that_keeps_its_bytes_passes 'latin1.txt' 'caf\xe9  \r\n'
bats_test_function --description 'a binary file keeps its bytes' \
  -- a_file_that_keeps_its_bytes_passes 'blob.bin' '\x00\x01\x02'
bats_test_function --description 'an empty file passes' \
  -- a_file_that_keeps_its_bytes_passes 'empty.txt' ''

#######################################
# Check that a file which .gitattributes keeps byte for byte passes.
#
# Arguments:
#   1: The attribute, such as -text.
#######################################
function a_file_that_gitattributes_keeps_passes() {
  # Arrange
  commit_files '.gitattributes' "*.xml $1"
  printf '<points>\r\n</points>\r\n' >positions.xml
  git add -- positions.xml

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

for attribute in -text binary; do
  bats_test_function --description "a file that .gitattributes marks ${attribute} keeps its bytes" \
    -- a_file_that_gitattributes_keeps_passes "${attribute}"
done

@test "the attributes come from the index, so a .gitattributes that is not staged keeps no file" {
  # Arrange
  printf '*.xml -text\n' >.gitattributes
  printf '<points>\r\n' >positions.xml
  git add -- positions.xml

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  [[ "${output}" == 'positions.xml: a CR ends line 1' ]]
}

@test "from a folder of the repository, the attributes still find the file from the top" {
  # Arrange
  commit_files '.gitattributes' '/data/positions.xml -text'
  mkdir -- data folder
  printf '<points>\r\n' >data/positions.xml
  git add -- data/positions.xml
  cd -- folder

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a link passes, though the path that it holds ends with no newline" {
  # Arrange
  printf 'alpha\n' >target.txt
  ln -s -- target.txt link.txt
  git add -- target.txt link.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a file that only the working tree breaks passes, since the index holds the commit" {
  # Arrange
  printf 'alpha\n' >notes.txt
  git add -- notes.txt
  printf 'alpha\r\n' >notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a file that only the index breaks fails, though the working tree is in the format" {
  # Arrange
  printf 'alpha\r\n' >notes.txt
  git add -- notes.txt
  printf 'alpha\n' >notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  [[ "${output}" == 'notes.txt: a CR ends line 1' ]]
}

@test "a commit that touches no file out of the format passes in a repository of many" {
  # Arrange
  local number

  for number in {1..5}; do
    printf 'old\r\nline  \n\n' >"old-${number}.txt"
  done
  printf 'readme\n' >README.md
  git add -- old-*.txt README.md
  git commit -q -m 'Keep files out of the format'
  printf 'more\n' >>README.md
  printf 'new\n' >new.txt
  git add -- README.md new.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a change to a file that was out of the format fails" {
  # Arrange
  printf 'old\r\n' >notes.txt
  git add -- notes.txt
  git commit -q -m 'Keep a file out of the format'
  printf 'new\r\n' >>notes.txt
  git add -- notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  [[ "${output}" == 'notes.txt: a CR ends 2 lines, the first is line 1' ]]
}

@test "a move of a file out of the format passes, since the commit keeps its bytes" {
  # Arrange
  printf 'old\r\n' >old.txt
  git add -- old.txt
  git commit -q -m 'Keep a file out of the format'
  git mv -- old.txt new.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a move with a change of a file out of the format fails at its new path" {
  # Arrange
  printf 'alpha\r\nbeta\r\ngamma\r\ndelta\r\n' >old.txt
  git add -- old.txt
  git commit -q -m 'Keep a file out of the format'
  git mv -- old.txt new.txt
  printf 'epsilon\r\n' >>new.txt
  git add -- new.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  [[ "${output}" == 'new.txt: a CR ends 5 lines, the first is line 1' ]]
}

@test "a new mode alone passes, since the commit keeps the bytes" {
  # Arrange
  printf 'echo old\r\n' >tool.sh
  git add -- tool.sh
  git commit -q -m 'Keep a file out of the format'
  git update-index --chmod=+x -- tool.sh

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a deletion of a file out of the format passes" {
  # Arrange
  printf 'old\r\n' >old.txt
  git add -- old.txt
  git commit -q -m 'Keep a file out of the format'
  git rm -q -- old.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "--exclude leaves a file out of the format check" {
  # Arrange
  mkdir -- fixtures
  printf 'alpha\r\n' >fixtures/crlf.txt
  git add -- fixtures/crlf.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --exclude 'fixtures/**'

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

@test "a copy of the bytes of another file is a new file, though diff.renames asks for copies" {
  # Arrange
  printf 'alpha\r\nbeta\r\ngamma\r\n' >old.txt
  git add -- old.txt
  git commit -q -m 'Keep a file out of the format'
  git config diff.renames copies
  cp -- old.txt copy.txt
  printf 'delta\r\n' >>old.txt
  git add -- old.txt copy.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  ((${#lines[@]} == 2))
  [[ "${lines[0]}" == 'copy.txt: a CR ends 3 lines, the first is line 1' ]]
}

@test "a finding of format names a path that is no UTF-8 by its bytes" {
  # Arrange
  local name

  printf -v name 'caf\xe9.txt'
  printf 'alpha\r\n' >"${name}"
  git add -- "${name}"

  # Act
  run --separate-stderr env LC_ALL=en_US.UTF-8 "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == CC_ERR_FILE_FORMAT))
  [[ "${output}" == "${name}: a CR ends line 1" ]]
}

# endregion File format

# region File format --fix

#######################################
# Check that --fix brings a file with one kind of fault to the format, and keeps the rest.
#
# Arguments:
#   1: The bytes of the file, with the escapes of printf %b.
#   2: The bytes that the file keeps, in the same form.
#######################################
function a_fault_of_format_goes_with_fix() {
  # Arrange
  local -r expected="${BATS_TEST_TMPDIR}/expected.txt"

  printf '%b' "$1" >notes.txt
  printf '%b' "$2" >"${expected}"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix notes.txt

  # Assert
  ((status == 0))
  [[ -z "${stderr}" ]]
  cmp -- "${expected}" notes.txt
}

bats_test_function --description '--fix drops the BOM' \
  -- a_fault_of_format_goes_with_fix '\xef\xbb\xbfalpha\n' 'alpha\n'
bats_test_function --description '--fix drops the CR at the end of a line' \
  -- a_fault_of_format_goes_with_fix 'alpha\r\nbeta\r\n' 'alpha\nbeta\n'
bats_test_function --description '--fix drops the spaces and the tabs at the end of a line' \
  -- a_fault_of_format_goes_with_fix 'alpha \t\n   \nbeta\n' 'alpha\n\nbeta\n'
bats_test_function --description '--fix ends the last line with a newline' \
  -- a_fault_of_format_goes_with_fix 'alpha\nbeta' 'alpha\nbeta\n'
bats_test_function --description '--fix drops the blank lines at the end' \
  -- a_fault_of_format_goes_with_fix 'alpha\n\nbeta\n\n  \n\n' 'alpha\n\nbeta\n'
bats_test_function --description '--fix keeps a CR inside a line, a form feed and a tab at the start' \
  -- a_fault_of_format_goes_with_fix '\talpha\rbeta\x0c\n' '\talpha\rbeta\x0c\n'
bats_test_function --description '--fix brings a file of one letter to the format' \
  -- a_fault_of_format_goes_with_fix 'a' 'a\n'

@test "a file that --fix brings to the format passes the check once it is staged" {
  # Arrange
  printf '\xef\xbb\xbfalpha \r\nbeta\t\n\n' >notes.txt
  git add -- notes.txt
  "${COMMIT_CHECKS}" file-format --fix notes.txt
  git add -- notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format

  # Assert
  ((status == 0))
  [[ -z "${output}" ]]
}

#######################################
# Check that --fix leaves a file that keeps its bytes as it is, and says why.
#
# Arguments:
#   1: The name of the file.
#   2: Its bytes, with the escapes of printf %b.
#   3: The reason that --fix gives.
#######################################
function a_file_that_keeps_its_bytes_stays_with_fix() {
  # Arrange
  local -r copy="${BATS_TEST_TMPDIR}/copy"

  printf '%b' "$2" >"$1"
  cp -- "$1" "${copy}"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix "$1"

  # Assert
  ((status == 0))
  [[ "${stderr}" == "commit-checks: $1 keeps its bytes: $3" ]]
  cmp -- "${copy}" "$1"
}

bats_test_function --description '--fix leaves a .bat file with its CRLF' \
  -- a_file_that_keeps_its_bytes_stays_with_fix 'start.bat' 'echo off\r\n' 'cmd.exe needs its CRLF'
bats_test_function --description '--fix leaves a .ps1 file with its BOM' \
  -- a_file_that_keeps_its_bytes_stays_with_fix 'setup.ps1' '\xef\xbb\xbfWrite-Host\r\n' \
  'Windows PowerShell 5.1 may need its BOM'
bats_test_function --description '--fix leaves a patch with its spaces' \
  -- a_file_that_keeps_its_bytes_stays_with_fix 'fix.patch' ' context \n' \
  'a patch needs the spaces at the ends of its lines'
bats_test_function --description '--fix leaves a UTF-16 file as it is' \
  -- a_file_that_keeps_its_bytes_stays_with_fix 'utf16.txt' '\xff\xfea\x00\r\x00\n\x00' \
  'it holds bytes that no text holds, as a binary file does'
bats_test_function --description '--fix leaves a Latin-1 file as it is' \
  -- a_file_that_keeps_its_bytes_stays_with_fix 'latin1.txt' 'caf\xe9  \r\n' \
  'it is no UTF-8 text, as UTF-16 or Latin-1'

@test "--fix leaves a file that .gitattributes of the working tree marks -text" {
  # Arrange
  printf '*.xml -text\n' >.gitattributes
  printf '<points>\r\n' >positions.xml

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix positions.xml

  # Assert
  ((status == 0))
  [[ "${stderr}" == 'commit-checks: positions.xml keeps its bytes: .gitattributes marks it -text or binary' ]]
  file_holds positions.xml '<points>\r\n'
}

@test "--fix reads .gitattributes of the repository of each file, from any folder" {
  # Arrange
  local -r other="${BATS_TEST_TMPDIR}/other"

  git init -q -- "${other}"
  printf '*.xml -text\n' >"${other}/.gitattributes"
  printf '<points>\r\n' >"${other}/positions.xml"
  printf 'alpha\r\n' >notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix "${other}/positions.xml" notes.txt

  # Assert
  ((status == 0))
  [[ "${stderr}" == *'positions.xml keeps its bytes: .gitattributes marks it -text or binary' ]]
  file_holds "${other}/positions.xml" '<points>\r\n'
  file_holds notes.txt 'alpha\n'
}

@test "--fix brings a file outside any repository to the format" {
  # Arrange
  local -r outside="${BATS_TEST_TMPDIR}/outside"

  mkdir -- "${outside}"
  printf 'alpha\r\n' >"${outside}/notes.txt"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix "${outside}/notes.txt"

  # Assert
  ((status == 0))
  file_holds "${outside}/notes.txt" 'alpha\n'
}

@test "--fix changes the file of a link, and the link stays" {
  # Arrange
  printf 'alpha\r\n' >target.txt
  ln -s -- target.txt link.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix link.txt

  # Assert
  ((status == 0))
  [[ -L link.txt ]]
  file_holds target.txt 'alpha\n'
}

@test "--fix takes the extension from the file that a link points at" {
  # Arrange
  printf 'echo off\r\n' >run.bat
  ln -s -- run.bat run.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix run.txt

  # Assert
  ((status == 0))
  [[ "${stderr}" == 'commit-checks: run.txt keeps its bytes: cmd.exe needs its CRLF' ]]
  file_holds run.bat 'echo off\r\n'
}

@test "--fix leaves the time of change of a file in the format" {
  # Arrange
  local before after

  printf 'alpha\n' >notes.txt
  touch -d @978307200 notes.txt
  before="$(stat -c %Y notes.txt)"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix notes.txt

  # Assert
  ((status == 0))
  after="$(stat -c %Y notes.txt)"
  [[ "${after}" == "${before}" ]]
}

@test "--fix ends with CC_ERR_USAGE at a file that it cannot read, and changes no file" {
  # Arrange
  printf 'alpha\r\n' >notes.txt
  printf 'beta\r\n' >closed.txt
  chmod 000 closed.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix notes.txt closed.txt

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr_lines[0]}" == 'commit-checks: cannot read closed.txt: Permission denied' ]]
  file_holds notes.txt 'alpha\r\n'
}

@test "--fix ends with CC_ERR_USAGE at a file that it cannot write, which keeps its bytes" {
  # Arrange
  printf 'alpha\r\n' >notes.txt
  chmod 444 notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix notes.txt

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr_lines[0]}" == 'commit-checks: cannot write notes.txt: Permission denied' ]]
  file_holds notes.txt 'alpha\r\n'
}

@test "--fix ends with CC_ERR_USAGE at a loop of links, and names it" {
  # Arrange
  ln -s -- loop.txt loop.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix loop.txt

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr_lines[0]}" == 'commit-checks: cannot read loop.txt: Too many levels of symbolic links' ]]
}

@test "--fix ends with CC_ERR_GIT where git fails in the repository of a file, and keeps it" {
  # Arrange
  printf '*.xml -text\n' >.gitattributes
  printf '<points>\r\n' >positions.xml
  printf '[core\n' >>.git/config

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix positions.xml

  # Assert
  ((status == CC_ERR_GIT))
  file_holds positions.xml '<points>\r\n'
}

# Regression: --fix ended with CC_ERR_GIT at a file inside .git, which lies in no working tree.
@test "--fix brings a file inside .git to the format, since no .gitattributes holds there" {
  # Arrange
  printf 'alpha \n' >.git/info/exclude

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix -- .git/info/exclude

  # Assert
  ((status == 0))
  file_holds .git/info/exclude 'alpha\n'
}

# Regression: --fix said "no such file" for a pipe, a folder or a device, which exists.
@test "--fix names a pipe as no regular file, and never waits to read it" {
  # Arrange
  mkfifo -- pipe

  # Act
  run --separate-stderr timeout 10 "${COMMIT_CHECKS}" file-format --fix pipe

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr_lines[0]}" == 'commit-checks: pipe is no regular file, such as a folder or a pipe' ]]
}

@test "--fix changes no file when one name leads to no file" {
  # Arrange
  printf 'alpha\r\n' >notes.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix notes.txt missing.txt

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr_lines[0]}" == 'commit-checks: no such file: missing.txt' ]]
  file_holds notes.txt 'alpha\r\n'
}

@test "--fix brings a file whose name starts with a dash to the format after --" {
  # Arrange
  printf 'alpha  \n' >./-x.txt

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" file-format --fix -- -x.txt

  # Assert
  ((status == 0))
  file_holds ./-x.txt 'alpha\n'
}

# endregion File format --fix

# region Error model

#######################################
# Check that a wrong command line ends with CC_ERR_USAGE, and says what is wrong.
#
# Arguments:
#   1: A part of the message on stderr.
#   2...: The command line.
#######################################
function a_wrong_command_line_ends_with_usage() {
  # Arrange
  local -r expected="$1"
  local -ar command_line=("${@:2}")

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" "${command_line[@]}"

  # Assert
  ((status == CC_ERR_USAGE))
  [[ "${stderr}" == *"${expected}"* ]]
}

bats_test_function --description 'an unknown command ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'unknown command: lint' lint
bats_test_function --description 'trailers without a file ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'trailers takes one file' trailers
bats_test_function --description 'wrap-message without a file ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'wrap-message takes one file' wrap-message
bats_test_function --description 'wrap-message with a message file that is missing ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'cannot read the message file missing-message' wrap-message missing-message
bats_test_function --description 'add-session-trailer without a file ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'add-session-trailer takes one file' add-session-trailer
bats_test_function --description 'line-length without a file ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'line-length takes one file' line-length
bats_test_function --description '--exclude without a glob ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--exclude needs a glob' references --exclude
# Regression: an empty --exclude left every file out of the search, and the hook passed.
bats_test_function --description '--exclude with an empty glob ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--exclude needs a glob' references --exclude=
bats_test_function --description '--exclude with an empty glob after a space ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--exclude needs a glob' references --exclude ''
bats_test_function --description '--variable without a value ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--variable needs NAME=GLOB' references --variable
bats_test_function --description '--variable without a glob ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--variable needs NAME=GLOB' references --variable=MODULE_DIRECTORY
bats_test_function --description '--general-name without a value ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--general-name needs a file name' references --general-name
bats_test_function --description '--general-name with a folder ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--general-name needs a file name, without a slash' references --general-name=docs/CLAUDE.local.md
bats_test_function --description '--general-name with two dots ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'other than . or ..' references --general-name ..
bats_test_function --description 'trailers with a message file that is missing ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'cannot read the message file missing-message' trailers missing-message
bats_test_function --description 'line-length with a message file that is missing ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'cannot read the message file missing-message' line-length missing-message
bats_test_function --description 'trailers with a folder for its message file ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'cannot read the message file .' trailers .
bats_test_function --description 'line-length with a folder for its message file ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'cannot read the message file .' line-length .
bats_test_function --description 'file-format with a file but no option ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'file-format takes no argument README.md' file-format README.md
bats_test_function --description 'file-format --exclude without a glob ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--exclude needs a glob' file-format --exclude
bats_test_function --description 'file-format --exclude with an empty glob ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '--exclude needs a glob' file-format --exclude=
bats_test_function --description 'file-format --fix without a file ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'file-format --fix needs the files' file-format --fix
bats_test_function --description 'file-format --fix with a folder ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage '. is no regular file, such as a folder or a pipe' file-format --fix .
bats_test_function --description 'file-format --fix with an empty name ends with CC_ERR_USAGE' \
  -- a_wrong_command_line_ends_with_usage 'file-format --fix takes no empty name' file-format --fix '' notes.txt

#######################################
# Check that a check of the index sees the whole commit from a folder of the repository,
# though diff.relative asks git diff for that folder alone.
#
# Arguments:
#   1: The command.
#   2: The name of its exit code for a finding.
#######################################
function a_check_of_the_index_sees_the_whole_commit_under_diff_relative() {
  # Arrange: a deleted file that README.md names, and a temporary file with a CR.
  local -r code_name="$2"

  commit_files 'README.md' 'See old.md.' 'old.md' 'Old.'
  git rm -q -- old.md
  printf 'left behind\r\n' >notes.orig
  git add -f -- notes.orig
  git config diff.relative true
  mkdir -- folder
  cd -- folder || return

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" "$1"

  # Assert
  ((status == ${!code_name}))
}

# Regression: from a folder under diff.relative, references, temporary and file-format
# saw the changes of that folder alone, and passed.
for command_and_code in 'file-format CC_ERR_FILE_FORMAT' 'references CC_ERR_REFERENCES' \
  'temporary CC_ERR_TEMPORARY'; do
  read -r check_command check_code <<<"${command_and_code}"
  bats_test_function --description "${check_command} sees the whole commit from a folder under diff.relative" \
    -- a_check_of_the_index_sees_the_whole_commit_under_diff_relative "${check_command}" "${check_code}"
done

@test "outside a repository, a check ends with CC_ERR_GIT" {
  # Arrange
  cd -- "${BATS_TEST_TMPDIR}" || return
  rm -rf -- "${REPOSITORY}"

  # Act
  run --separate-stderr "${COMMIT_CHECKS}" untracked

  # Assert
  ((status == CC_ERR_GIT))
  [[ "${stderr}" == *'run commit-checks inside a git repository'* ]]
}

@test "without git on PATH, a check ends with CC_ERR_GIT and says to install git" {
  # Arrange
  local python_path

  python_path="$(command -v python3)"
  ln -s -- "${python_path}" "${FAKE_BIN}/python3"

  # Act
  run --separate-stderr env PATH="${FAKE_BIN}" "${COMMIT_CHECKS}" untracked

  # Assert
  ((status == CC_ERR_GIT))
  [[ "${stderr}" == $'commit-checks: git failed: git is not on PATH\ncommit-checks: install git, or put it on PATH' ]]
}

#######################################
# Check that a run whose reader of one stream has ended ends with 141, the status of a closed pipe,
# and writes no traceback.
#
# Arguments:
#   1: The stream that goes to the closed pipe: 1 for stdout, 2 for stderr.
#   2...: The command line of commit-checks.
#######################################
function a_closed_pipe_ends_the_run_with_141() {
  # Arrange: a pipe whose reader has ended, as head ends.
  local pipe

  # The wait makes sure that the reader is gone before the run.
  # Under load, bash may have dropped the reader from its processes by then:
  # wait then gives 127 and a line on stderr, and the reader is gone all the same.
  # shellcheck disable=SC2312 # Nobody needs the status of true.
  exec {pipe}> >(true)
  wait "$!" 2>/dev/null || true

  # Act
  # shellcheck disable=SC2016 # The snippet expands its arguments in a shell of its own.
  run --separate-stderr bash -c '
    if [[ "$2" == 1 ]]; then "$1" "${@:4}" >&"$3"; else "$1" "${@:4}" 2>&"$3"; fi
  ' _ "${COMMIT_CHECKS}" "$1" "${pipe}" "${@:2}"

  # Assert
  ((status == 141))
  [[ -z "${stderr}" ]]
}

# Regression: a reader that stopped early ended the run with 120 and a line of Python on stderr.
bats_test_function --description 'a reader of stdout that stops early ends the run with 141, without a word' \
  -- a_closed_pipe_ends_the_run_with_141 1 --help
bats_test_function --description 'a reader of stderr that stops early ends the run with 141, without a word' \
  -- a_closed_pipe_ends_the_run_with_141 2 lint

# Regression: a write to a closed stdout ended the run with an AttributeError and code 1.
# The test runs python3 itself, as the env of GNU does: the env of uutils opens /dev/null
# for each closed stream before it starts python3, so the shebang alone would hide the fault.
@test "a run whose stdout is closed ends with its own code, without a traceback" {
  # Arrange
  printf 'left behind\n' >notes.orig
  git add -f -- notes.orig

  # Act
  # shellcheck disable=SC2016 # The snippet expands its arguments in a shell of its own.
  run --separate-stderr bash -c 'python3 -I "$1" temporary >&-' _ "${COMMIT_CHECKS}"

  # Assert
  ((status == CC_ERR_TEMPORARY))
  [[ "${stderr}" != *Traceback* ]]
}

@test "a run whose stderr is closed ends with its own code" {
  # Arrange: a command line that ends with a message on stderr.

  # Act
  # shellcheck disable=SC2016 # The snippet expands its arguments in a shell of its own.
  run --separate-stderr bash -c 'python3 -I "$1" lint 2>&-' _ "${COMMIT_CHECKS}"

  # Assert
  ((status == CC_ERR_USAGE))
}

@test "every exit code stands in the card, the help and the README" {
  # Arrange
  local name value help_text help_pattern
  local -a violations=()

  help_text="$("${COMMIT_CHECKS}" --help)"

  # Act
  for name in "${EXIT_CODE_NAMES[@]}"; do
    value="${!name}"
    if ! grep -qE "^  ${value} ${name}[,.]$" "${COMMIT_CHECKS}"; then
      violations+=("${name}: missing from the card")
    fi
    # A code of three digits takes one space before its name, so the names stand in a column.
    help_pattern="[[:space:]]${value} +${name}:"
    if [[ ! "${help_text}" =~ ${help_pattern} ]]; then
      violations+=("${name}: missing from --help")
    fi
    if ! grep -qE "^\| +\`${value}\` +\| +\`${name}\` +\|" "${PROJECT_ROOT}/README.md"; then
      violations+=("${name}: missing from the table of README.md")
    fi
  done

  # Assert
  if ((${#violations[@]} > 0)); then
    printf '%s\n' "${violations[@]}" >&2

    return 1
  fi
}

# endregion Error model

### End
