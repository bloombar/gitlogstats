#!/usr/bin/env bash
#
# Report how every student supervised AI coding agents on one assignment: all
# repositories in a GitHub organization whose names start with a given
# prefix, over a date range. Works in bash on macOS, Linux, other Unix
# systems, WSL and Git Bash.
#
# Usage:
#   ./ai-assignment-stats.sh ORGANIZATION_NAME REPO_PREFIX START_DATE END_DATE [aistats options...]
#
# Example:
#   ./ai-assignment-stats.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 > ai-stats.csv
#   ./ai-assignment-stats.sh software-students-fall2029 web-app-exercise- "09/01/2029 09:00" "10/16/2029 17:00" > ai-stats.csv
#
# It runs two commands over the same repositories and dates and joins their
# results into one CSV, one row per student per repository:
#   - aistats --github: the students' AI-agent sessions, from the transcripts
#     saved under ai/transcripts/ in each repository, and their pull requests;
#   - gitlogstats --github: their GitHub collaboration and conduct (pull
#     requests merged or closed, self-merges, pushes to the default branch,
#     website commits, reviews). Its commit, line and file counts are left
#     out: when agents write the code, those counts measure the agents.
# The join is done by join-ai-stats.py, next to this script.
#
# Dates are mm/dd/yyyy and both days are included, optionally followed by a
# 24-hour time (HH:MM or HH:MM:SS, quoted because of the space); see
# assignment-stats.sh. Any options after the four arguments are passed to
# aistats unchanged (e.g. -c, -b BRANCH, --min-messages 3); -u and -v are
# passed to gitlogstats too. -f and -a are refused, because the two CSVs
# could not be joined. The results go to standard output; progress messages
# go to standard error.
#
# Requires: Python 3, pipenv, git, and the GitHub CLI (gh), signed in with
# `gh auth login`. gitlogstats, which installs the aistats command, is
# installed automatically in the pipenv environment defined by the Pipfile and
# Pipfile.lock next to this script.

set -euo pipefail

usage() {
  echo "usage: $(basename "$0") ORGANIZATION_NAME REPO_PREFIX START_DATE END_DATE [aistats options...]" >&2
  echo "example: $(basename "$0") software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029" >&2
  echo "    or:   $(basename "$0") software-students-fall2029 web-app-exercise- \"09/01/2029 09:00\" \"10/16/2029 17:00\"" >&2
}

if [ "$#" -lt 4 ]; then
  usage
  exit 2
fi

# retrieve command-line arguments
ORGANIZATION_NAME=$1
REPO_PREFIX=$2
START_DATE=$3
END_DATE=$4
shift 4 # anything left is passed to aistats

# check the dates' shape before doing any work; the tools check that they
# are real dates and times, and that the start is not after the end
DATE_PATTERN='^[0-9]{2}/[0-9]{2}/[0-9]{4}( [0-9]{2}:[0-9]{2}(:[0-9]{2})?)?$'
for date in "$START_DATE" "$END_DATE"; do
  if ! [[ "$date" =~ $DATE_PATTERN ]]; then
    echo "error: '$date' is not a date in mm/dd/yyyy format, optionally followed by a time in HH:MM or HH:MM:SS format" >&2
    usage
    exit 2
  fi
done

# the options go to aistats; the ones that change the CSV's shape are
# refused, and -u (one student) and -v (debugging output) are also given to
# gitlogstats, so both tools report the same student in the same way
GITLOGSTATS_OPTIONS=()
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
  arg=${args[i]}
  case "$arg" in
  -f* | --format* | -a* | --aggregate*)
    echo "error: '$arg' cannot be used here; the join needs the default CSV output" >&2
    exit 2
    ;;
  -u | --user)
    if [ $((i + 1)) -lt ${#args[@]} ]; then
      GITLOGSTATS_OPTIONS+=("$arg" "${args[i + 1]}")
    fi
    ;;
  -u?* | --user=*) GITLOGSTATS_OPTIONS+=("$arg") ;;
  -v | --verbose) GITLOGSTATS_OPTIONS+=("$arg") ;;
  esac
done

for tool in git gh pipenv; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "error: '$tool' is not installed" >&2
    exit 1
  fi
done

if ! gh auth status >/dev/null 2>&1; then
  echo "error: the GitHub CLI is not signed in; run 'gh auth login' first" >&2
  exit 1
fi

# the companion file lives next to this script, wherever it is run from
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
JOIN_SCRIPT="$SCRIPT_DIR/join-ai-stats.py"
if [ ! -f "$JOIN_SCRIPT" ]; then
  echo "error: '$JOIN_SCRIPT' not found; keep it next to $(basename "$0")" >&2
  exit 1
fi

# both tools run in the pipenv environment defined by the Pipfile next to
# this script, as in assignment-stats.sh
export PIPENV_PIPFILE="$SCRIPT_DIR/Pipfile"
export PIPENV_IGNORE_VIRTUALENVS=1
export PIPENV_VERBOSITY=-1
echo "Setting up the Python environment from $PIPENV_PIPFILE..." >&2
if ! pipenv sync >&2; then
  echo "error: could not set up the Python environment with pipenv" >&2
  exit 1
fi
if ! pipenv run aistats --help >/dev/null 2>&1; then
  echo "error: the installed gitlogstats has no aistats command; run 'pipenv update gitlogstats' in $SCRIPT_DIR" >&2
  exit 1
fi

# everything intermediate goes in a temporary directory, deleted when the
# script ends, even after an error
WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/ai-assignment-stats.XXXXXX")
trap 'rm -rf "$WORK_DIR"' EXIT
REPOS_FILE="$WORK_DIR/repos.txt"
AI_CSV="$WORK_DIR/aistats.csv"
GIT_CSV="$WORK_DIR/gitlogstats.csv"

# the prefix is read by gh's built-in jq from an environment variable, so it
# needs no quoting and jq does not have to be installed
REPO_PREFIX="$REPO_PREFIX" gh repo list "$ORGANIZATION_NAME" --limit 1000 \
  --json name,url \
  --jq '.[] | select(.name | startswith(env.REPO_PREFIX)) | .url' >"$REPOS_FILE"

count=$(grep -c . "$REPOS_FILE" || true)
if [ "$count" -eq 0 ]; then
  echo "error: no repositories in '$ORGANIZATION_NAME' start with '$REPO_PREFIX'" >&2
  exit 1
fi

# 1. AI-agent sessions. The clones are kept in repos/ for gitlogstats, which
# reuses them and deletes them afterwards (--clobber).
echo "Reading AI transcripts in $count repositories from $START_DATE to $END_DATE..." >&2
pipenv run aistats -rf "$REPOS_FILE" -s "$START_DATE" -e "$END_DATE" \
  --github "$@" >"$AI_CSV"

# 2. GitHub collaboration and conduct, over the same repositories and dates
echo "Reading GitHub activity in the same repositories..." >&2
pipenv run python -m gitlogstats -rf "$REPOS_FILE" -s "$START_DATE" -e "$END_DATE" \
  --github --reviews --clobber ${GITLOGSTATS_OPTIONS[@]+"${GITLOGSTATS_OPTIONS[@]}"} >"$GIT_CSV"

# 3. one row per student per repository
echo "Joining the results..." >&2
pipenv run python "$JOIN_SCRIPT" "$AI_CSV" "$GIT_CSV"
