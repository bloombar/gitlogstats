#!/usr/bin/env bash
#
# Score how well every student supervised AI coding agents on one
# assignment: collect the statistics with ai-assignment-stats.sh into a
# temporary CSV, then run the score-developers.ipynb notebook on it with the
# settings in ai-score-settings.json, and print the scores as CSV.
#
# Usage:
#   ./ai-assignment-score.sh ORGANIZATION_NAME REPO_PREFIX START_DATE END_DATE [aistats options...]
#
# Example:
#   ./ai-assignment-score.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 > ai-scores.csv
#
# The arguments are the same as ai-assignment-stats.sh's and are passed to it
# unchanged (it refuses -f and -a). The scores go to standard output;
# progress messages go to standard error. The scoring settings (caps,
# penalties, labels) are in ai-score-settings.json; each one it defines
# replaces the notebook's own, and the notebook itself is not changed.
# Set SCORE_SETTINGS to another JSON file to use other settings.
#
# Requires what ai-assignment-stats.sh requires.

set -euo pipefail

usage() {
  echo "usage: $(basename "$0") ORGANIZATION_NAME REPO_PREFIX START_DATE END_DATE [aistats options...]" >&2
  echo "example: $(basename "$0") software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 > ai-scores.csv" >&2
}

if [ "$#" -lt 4 ]; then
  usage
  exit 2
fi

# the companion files live next to this script, wherever it is run from
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
STATS_SCRIPT="$SCRIPT_DIR/ai-assignment-stats.sh"
NOTEBOOK="$SCRIPT_DIR/score-developers.ipynb"
SETTINGS="${SCORE_SETTINGS:-$SCRIPT_DIR/ai-score-settings.json}"
for file in "$STATS_SCRIPT" "$NOTEBOOK" "$SETTINGS"; do
  if [ ! -f "$file" ]; then
    echo "error: '$file' not found; keep it next to $(basename "$0")" >&2
    exit 1
  fi
done
# the notebook runs in another directory, so the settings path must be absolute
SETTINGS=$(cd "$(dirname "$SETTINGS")" && pwd)/$(basename "$SETTINGS")

# everything intermediate goes in a temporary directory, deleted when the
# script ends, even after an error
WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/ai-assignment-score.XXXXXX")
trap 'rm -rf "$WORK_DIR"' EXIT
STATS_CSV="$WORK_DIR/stats.csv"
SCORES_CSV="$WORK_DIR/scores.csv"

# 1. statistics: ai-assignment-stats.sh checks the arguments and tools,
# installs gitlogstats and prints the joined CSV, saved to the temporary file
bash "$STATS_SCRIPT" "$@" >"$STATS_CSV"

# 2. scores: run the notebook on the statistics with the AI settings, in the
# pipenv environment ai-assignment-stats.sh just set up. The executed copy of
# the notebook is written to the temporary directory, so the original is left
# unchanged.
export PIPENV_PIPFILE="$SCRIPT_DIR/Pipfile"
export PIPENV_IGNORE_VIRTUALENVS=1
export PIPENV_VERBOSITY=-1
echo "Scoring with $SETTINGS..." >&2
SCORE_INPUT_CSV="$STATS_CSV" SCORE_OUTPUT_CSV="$SCORES_CSV" SCORE_SETTINGS="$SETTINGS" \
  pipenv run python -m nbconvert --to notebook --execute "$NOTEBOOK" \
  --output-dir "$WORK_DIR" --output executed.ipynb --log-level WARN >&2

cat "$SCORES_CSV"
