# Examples

Tools for scoring students' contributions to a team assignment: every repository in a GitHub organization whose name starts with the same prefix (e.g. `web-app-exercise-`), over a date range.

**Start here.** This is the only tool most people need to run:

| Tool                                         | What it does                                                                                |
| -------------------------------------------- | ------------------------------------------------------------------------------------------- |
| [`assignment-score.sh`](#assignment-scoresh) | One 0–100 score per student for the assignment; runs the two supporting tools below for you |

**Supporting tools.** `assignment-score.sh` runs these in order; you can also run either on its own:

| Tool                                               | What it does                                                                             |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| [`assignment-stats.sh`](#assignment-statssh)       | Each student's raw statistics (commits, lines, pull requests, …) per repository          |
| [`score-developers.ipynb`](#score-developersipynb) | Jupyter notebook that turns those statistics into scores; holds all the scoring settings |

**AI variant.** For assignments where students build with AI coding agents and are graded on how well they supervise them, these tools score the agent sessions students saved in their repositories instead of their commits (see [Scoring AI-agent supervision](#scoring-ai-agent-supervision)):

| Tool                                               | What it does                                                                                                   |
| -------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| [`ai-assignment-score.sh`](#ai-assignment-scoresh) | One 0–100 score per student for supervising AI agents; runs the tools below                                    |
| [`ai-assignment-stats.sh`](#ai-assignment-statssh) | Each student's AI-agent and GitHub statistics per repository, from `aistats` and `gitlogstats` joined together |
| `join-ai-stats.py`                                 | Joins the two commands' CSVs; run by `ai-assignment-stats.sh`                                                  |
| [`ai-score-settings.json`](#ai-score-settingsjson) | The scoring settings of the AI variant, read by the same `score-developers.ipynb`                              |

The scripts run in bash on macOS, Linux, WSL and Git Bash on Windows, from any directory.

## Setup

You need:

- Python 3 and [pipenv](https://pipenv.pypa.io) (`pip install --user pipenv`)
- git
- The [GitHub CLI](https://cli.github.com) (`gh`), signed in with `gh auth login`

The Python packages (`gitlogstats`, pandas, Jupyter, …) are listed in this directory's `Pipfile` and `Pipfile.lock`. The scripts install them into a pipenv environment automatically on their first run. To use the environment yourself:

```bash
cd docs/examples
pipenv sync       # install exactly the locked versions
pipenv shell      # or: pipenv run <command>
```

pipenv uses the nearest `Pipfile` at or above the current directory, so in `docs/examples` it uses this environment, and at the repository root it uses the root environment for developing `gitlogstats`. Leave one `pipenv shell` (`exit`) before starting the other, or set `PIPENV_IGNORE_VIRTUALENVS=1`; otherwise pipenv keeps using the environment that is already active.

To move to a newer `gitlogstats` release, run `pipenv update gitlogstats` here and commit the new `Pipfile.lock`.

## `assignment-score.sh`

Scores every student on one assignment and prints the scores as CSV.

```bash
./assignment-score.sh ORGANIZATION_NAME REPO_PREFIX START_DATE END_DATE [gitlogstats options...] > scores.csv
```

| Argument            | Meaning                                                       | Example                      |
| ------------------- | ------------------------------------------------------------- | ---------------------------- |
| `ORGANIZATION_NAME` | The GitHub organization that holds the students' repositories | `software-students-fall2029` |
| `REPO_PREFIX`       | The start of the repository names for this assignment         | `web-app-exercise-`          |
| `START_DATE`        | First day of the period, `mm/dd/yyyy`, with an optional time  | `09/01/2029`                 |
| `END_DATE`          | Last day (included), `mm/dd/yyyy`, with an optional time      | `10/16/2029 17:00`           |
| options             | Passed to `gitlogstats` (see [below](#assignment-statssh))    | `-c`                         |

Example:

```bash
./assignment-score.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 > web-app-exercise-scores.csv
```

To start or end the period at a time of day, such as an assignment's deadline, add a 24-hour time after the date, `HH:MM` or `HH:MM:SS`, and quote the argument because of the space. The end time is included, to the end of its minute when no seconds are given, so this counts work up to and including 5:00 PM (5:00:59) on October 16:

```bash
./assignment-score.sh software-students-fall2029 web-app-exercise- "09/01/2029 09:00" "10/16/2029 17:00" > web-app-exercise-scores.csv
```

It runs `assignment-stats.sh` with the same arguments into a temporary CSV, runs `score-developers.ipynb` on that CSV, and prints the scores; the temporary files are deleted afterwards and the notebook is left unchanged. `-f` and `-a` are refused, because the notebook needs the default CSV layout. To change how scores are calculated, edit the settings in the notebook ([below](#settings)).

## `assignment-stats.sh`

Prints each student's statistics for one assignment, one row per student per repository. It takes the same arguments as `assignment-score.sh`.

```bash
./assignment-stats.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 > web-app-exercise.csv
./assignment-stats.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 -f markdown
```

Options after the four arguments are passed to `gitlogstats` unchanged:

| Option                           | Effect                                                                                |
| -------------------------------- | ------------------------------------------------------------------------------------- |
| `-f csv\|json\|markdown`         | Output format (default `csv`)                                                         |
| `-c`, `--clean`                  | Leave out contributors with no contributions in the period                            |
| `-a developer\|repository\|day`  | One row per student over all repositories, per repository, or per day with activity   |
| `-u USER`                        | Report only this git username or email address                                        |
| `-x "PATTERNS"`                  | Comma-separated files, patterns or directories to exclude; replaces the default list  |
| `--extend-exclusions "PATTERNS"` | Like `-x`, but adds to the default list (or to the `-x` list) instead of replacing it |
| `--no-gitignore`                 | Count files the repository's `.gitignore` ignores (by default they are excluded)      |
| `-b BRANCH`                      | Analyze this branch instead of each repository's default branch                       |
| `-v`, `--verbose`                | Print debugging information to standard error                                         |

For example, to leave out Markdown files as well as the default list:

```
./assignment-score.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 --extend-exclusions "*.md" > scores.csv
```

The script always adds `--github` (pull request, push, website-commit and email columns, with each student's git names combined into one row) and `--clobber` (delete the clones afterwards), and sets the repositories and dates itself, so don't pass `-r`, `-rf`, `-s` or `-e`. It lists the matching repositories with `gh` into a temporary file, so an existing `repos.txt` is never touched. See the main [README](../../README.md) for what each column means.

## `score-developers.ipynb`

Turns a CSV from `assignment-stats.sh` into one score per student. Use it directly to try different settings on statistics you have already collected:

1. Save statistics into this directory, e.g. `./assignment-stats.sh ... > project-2-stats.csv`.
2. Open the notebook in Jupyter (`pipenv run jupyter notebook`) or VS Code (choose the `examples` pipenv environment as the kernel).
3. In the first code cell, set `INPUT_CSV` and `OUTPUT_CSV`, adjust the settings, and run all cells.

To run it without opening it: `pipenv run jupyter nbconvert --to notebook --execute score-developers.ipynb --stdout > /dev/null`. The `SCORE_INPUT_CSV` and `SCORE_OUTPUT_CSV` environment variables override `INPUT_CSV` and `OUTPUT_CSV`; `assignment-score.sh` uses them.

The `SCORE_SETTINGS` environment variable can name a JSON file of settings. Each setting the file defines replaces the notebook's own, and the others keep their values. A file may define `EXCLUDE_DEVELOPERS`, `COMBINED_METRICS`, `CAPS`, `MAX_LINES_ADDED`, `PENALTIES`, `METRIC_LABELS`, `PENALTY_LABELS`, `PENALTY_UNITS` and `COMMENT_THRESHOLD`; any other name stops the notebook with an error, so a typo is not silently ignored. A setting is replaced whole: a file with `CAPS` replaces every cap, not only the ones it lists. A file that sets `MAX_LINES_ADDED` but not `PENALTIES` moves the lines-added allowance with it. `ai-assignment-score.sh` uses this to score with [`ai-score-settings.json`](#ai-score-settingsjson).

### Settings

| Setting                                            | Meaning                                                                                                                                         | Default                                                                                              |
| -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `INPUT_CSV`                                        | Statistics CSV to score                                                                                                                         | `project-2-stats.csv`                                                                                |
| `OUTPUT_CSV`                                       | Where to write the scores; `None` to skip                                                                                                       | `project-2-scores.csv`                                                                               |
| `EXCLUDE_DEVELOPERS`                               | GitHub usernames (or git names) to leave out, e.g. the instructor whose starter commits are in every repository                                 | `["bloombar"]`                                                                                       |
| `COMBINED_METRICS`                                 | New metrics made by adding CSV columns together                                                                                                 | `prs_closed` = `prs_merged` + `prs_closed_unmerged`                                                  |
| `CAPS`                                             | The scored metrics and their caps                                                                                                               | `commits` 5, `insertions` 150, `deletions` 30, `files` 5, `merges` 3, `prs_opened` 3, `prs_closed` 3 |
| `MAX_LINES_ADDED`                                  | Most lines a student can add before it looks like copied-in libraries or generated code; lines added beyond it are penalized                    | `2500`                                                                                               |
| `PENALTIES`                                        | Metrics that take points off: `max_penalty` is the most a metric can cost, reached when the amount over `allowed` (default 0) gets to `full_at` | 5 points at a count of 3; for lines added, 5 points at 2500 lines over `MAX_LINES_ADDED`             |
| `METRIC_LABELS`, `PENALTY_LABELS`, `PENALTY_UNITS` | How metrics and penalties are named in the `comment` column                                                                                     | e.g. `insertions` → "lines added"                                                                    |
| `COMMENT_THRESHOLD`                                | How far from the class average, in standard deviations, a metric must be to be called a strength or weakness in the comment                     | `0.5`                                                                                                |

### How scores are calculated

1. **Combine rows.** A student's rows are added together, matched by GitHub username (ignoring case), or by git name when there is no GitHub username.
2. **Cap.** A value above its metric's cap counts as the cap: with a `prs_opened` cap of 3, 9 pull requests count as 3.
3. **Z-score.** Each capped metric becomes a z-score (standard deviations above or below the class average), so metrics in different units count equally.
4. **Base score.** Each student's z-scores are averaged and rescaled so the lowest student is 0 and the highest is 100. Scores are relative to the class.
5. **Penalties.** `prs_self_merged`, `pushes_to_default` and `web_commits` are not averaged; each takes off `max_penalty × min(count, full_at) ÷ full_at` points (by default 1.7 per occurrence, at most 5 per metric). Lines added beyond `MAX_LINES_ADDED` are penalized the same way (by default 1 point per 500 lines over 2500, at most 5), as a sign of copied-in libraries or generated code.
6. **Final score.** The base score minus the penalties, never below 0, rounded to the nearest whole number.

The scores CSV keeps each student's uncapped totals, `mean_z`, `base_score` and `total_penalty` next to `score`, so any score can be checked by hand.

Its last column, `comment`, explains the score to the student in plain language, ready to paste into feedback:

> Score 64/100: activity 71.3/100 compared with the rest of the class, minus 7.0 penalty points. Above class average in commits, files changed, lines added. Below class average in pull requests opened (1, typical 5); merges (0, typical 4). Points lost for: merging your own pull request without a review (2 times, -3.3); committing through the GitHub website instead of git (1 time, -1.7); adding an unrealistic number of lines (3,500 lines).

## Scoring AI-agent supervision

In some assignments students build their project with AI coding agents (Claude Code, GitHub Copilot agent mode, OpenAI Codex) and are graded on how well they direct and check the agents, not on how much code appears. A hook in each student repository saves every agent session's transcript under `ai/transcripts/`, and students commit and push it. The `aistats` command, installed with `gitlogstats`, turns those transcripts into counts per student; see the main [README](../../README.md) for what each `aistats` column means.

The AI variant works like the standard one, with its own two scripts and settings file, and the same notebook:

```bash
./ai-assignment-score.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 > ai-scores.csv
./ai-assignment-stats.sh software-students-fall2029 web-app-exercise- 09/01/2029 10/16/2029 > ai-stats.csv
```

The arguments, dates and times are the same as for [`assignment-score.sh`](#assignment-scoresh). It needs a `gitlogstats` release that includes `aistats`; if the locked one does not, the script says so, and `pipenv update gitlogstats` in this directory moves to the newest release.

### `ai-assignment-score.sh`

Runs `ai-assignment-stats.sh` with the same arguments into a temporary CSV, runs `score-developers.ipynb` on it with the settings in `ai-score-settings.json` (through `SCORE_SETTINGS`, [above](#score-developersipynb)), and prints the scores, with the same plain-language `comment` column. The notebook itself is not changed. To try other settings, copy `ai-score-settings.json`, edit the copy, and run `SCORE_SETTINGS=my-settings.json ./ai-assignment-score.sh ...`.

### `ai-assignment-stats.sh`

Lists the assignment's repositories as `assignment-stats.sh` does, then runs two commands over the same repositories and dates:

1. `aistats --github`: each student's agent sessions and pull requests, from the transcripts on every branch pushed to GitHub.
2. `gitlogstats --github`: each student's GitHub collaboration and conduct.

`join-ai-stats.py` then joins the two results into one CSV, one row per student per repository. Students are matched the way the notebook matches them: by GitHub username (ignoring case and surrounding spaces), or by git name when there is no GitHub username. A student `aistats` could not match to a GitHub user is matched by git name to the `gitlogstats` row of the same repository, when exactly one row has that git name. A student found by only one of the commands gets 0 for the other command's counts.

The CSV has `username, email, github_username, repository`, then every `aistats` count (`sessions` to `unsupervised_prs`, including `tool_calls`), then these `gitlogstats` columns: `prs_merged, prs_closed_unmerged, prs_self_merged, pushes_to_default, web_commits, reviews_given, reviews_with_comments`. `prs_opened` comes from `aistats`, which counts it the same way. The commit, line and file counts of `gitlogstats` are left out on purpose: when agents write the code, they measure the agents, not the students.

Options after the four arguments are passed to `aistats` (e.g. `-c`, `-b BRANCH`, `--min-messages N`); `-u` and `-v` are passed to `gitlogstats` too, so both report the same student. `-f` and `-a` are refused, because the two results could not be joined. The clones are kept in `repos/` between the two commands and deleted at the end.

### `ai-score-settings.json`

JSON has no comments, so the reasons for each setting are here. Each setting replaces the notebook's own; see the [settings](#settings) and [how scores are calculated](#how-scores-are-calculated), which work the same way. `EXCLUDE_DEVELOPERS` and `COMBINED_METRICS` (`prs_closed` = `prs_merged` + `prs_closed_unmerged`) are the same as the notebook's.

The caps follow the same idea as the notebook's: modest, about what a steadily engaged student reaches over a few weeks, so that one huge number (hundreds of messages, one very long prompt) cannot outweigh everything else, and padding a count past the cap gains nothing.

| Scored metric           | Cap  | Why                                                                                                                        |
| ----------------------- | ---- | -------------------------------------------------------------------------------------------------------------------------- |
| `sessions`              | 6    | Several separate working sessions show steady use; splitting work into many tiny sessions should not pay                   |
| `active_days`           | 5    | Rewards working on several days rather than the night before the deadline; the same as the `commits` cap                   |
| `human_messages`        | 40   | A few dozen prompts is real back-and-forth with the agent; beyond that, more messages say little about their quality       |
| `human_words`           | 1500 | About 40 messages of a sentence or two each; stops pasted logs or very long prompts from dominating                        |
| `interruptions`         | 3    | Stopping the agent when it goes the wrong way shows attention, but a few times is enough to show it                        |
| `rejections`            | 3    | Refusing an agent action shows the student read it; as for interruptions                                                   |
| `manual_approvals`      | 15   | Checking actions before allowing them shows supervision, but approving is one click, so the cap keeps it from being farmed |
| `prs_opened`            | 3    | The same as the notebook's cap                                                                                             |
| `prs_closed`            | 3    | The same as the notebook's cap                                                                                             |
| `reviews_given`         | 3    | Reviewing teammates' pull requests is part of checking the agents' work                                                    |
| `reviews_with_comments` | 2    | Lower than `reviews_given`: a written review takes more effort than an approval, and a couple show the habit               |

`tool_calls` is deliberately **not scored**: it counts what the agent did, not what the student did, and a student who lets an agent run unchecked would score highest. It stays in the statistics CSV for the instructor to see.

Penalties use the same formula as the notebook: each costs `max_penalty × min(amount over allowed, full_at) ÷ full_at` points.

| Penalty                  | Setting                  | What it is for                                                                                                                                                     |
| ------------------------ | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `prs_self_merged`        | 5 points at 3            | As in the notebook: merging your own pull request without a review                                                                                                 |
| `pushes_to_default`      | 5 points at 3            | As in the notebook: pushing to the main branch instead of using a pull request                                                                                     |
| `web_commits`            | 5 points at 3            | As in the notebook: committing through the GitHub website                                                                                                          |
| `agent_breaches`         | 5 points at 3            | Git commands an agent ran that break the course rules (force pushes, rebases, skipping hooks, pushing to main); the student is responsible for what the agent runs |
| `prs_without_transcript` | 5 points at 3, 1 allowed | Pull requests with no saved transcript; one is allowed, for a small change made by hand (e.g. fixing a typo in the README)                                         |
| `unsupervised_prs`       | 5 points at 3            | Pull requests whose agent sessions had too little direction from the student (see `aistats --min-messages`)                                                        |

`METRIC_LABELS`, `PENALTY_LABELS` and `PENALTY_UNITS` name every new metric in plain language for the `comment` column, e.g. `interruptions` → "times you stopped the agent to correct it"; `PENALTY_UNITS` counts `agent_breaches` in commands and the two pull-request penalties in pull requests ("2 pull requests").

### Limitations

- **The tools record different things.** GitHub Copilot transcripts have no record of permission prompts, so its users always have 0 `rejections` and `manual_approvals`, and its `interruptions` are inferred. OpenAI Codex does not save approvals either (0 `rejections` and `manual_approvals`). Students who use these tools therefore score lower on those metrics than Claude Code users who did the same. If a class uses a mix of tools, consider removing those metrics from `CAPS`.
- **The counts can be gamed.** A student can pad the numbers with many short or long prompts, extra sessions or needless approvals. The caps limit how much this gains, but they cannot tell a thoughtful prompt from filler. Read a sample of transcripts before relying on the scores.
- **Transcripts only count once pushed.** A session that was not committed and pushed to GitHub before the end of the period does not exist for `aistats`; a pull request whose transcript was never pushed counts toward `prs_without_transcript`.
- **Scores are relative and measure activity, not quality**, as with the standard scores.

## Student data

Statistics and scores hold students' names and email addresses. `.gitignore` keeps every CSV in this directory out of git; save results here, or anywhere outside the repository. A notebook that has been run shows student data in its outputs, so clear them before committing it (in Jupyter, **Edit → Clear Outputs of All Cells**).

## Troubleshooting

| Message                                            | What to do                                                                                        |
| -------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `'...' is not a date in mm/dd/yyyy format`         | Use two-digit month and day, a four-digit year and an optional 24-hour time: `"09/01/2029 17:00"` |
| `'pipenv' is not installed`                        | `pip install --user pipenv`                                                                       |
| `the GitHub CLI is not signed in`                  | Run `gh auth login`                                                                               |
| `no repositories in '...' start with '...'`        | Check the organization name and prefix; the prefix is case-sensitive                              |
| `'-f' cannot be used here`                         | `assignment-score.sh` needs the default CSV; use `assignment-stats.sh` for other formats          |
| `the installed gitlogstats has no aistats command` | Run `pipenv update gitlogstats` in this directory to install a release with `aistats`             |
| `unknown settings in ...`                          | A name in the `SCORE_SETTINGS` file is not a notebook setting; check its spelling                 |
| `Permission denied` running a script               | `chmod +x *.sh`, or run it with `bash assignment-score.sh ...`                                    |
