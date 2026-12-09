![build](https://github.com/bloombar/gitlogstats/actions/workflows/build.yaml/badge.svg)

# Git Developer Contributions Analysis

This repository contains a command-line tool, `gitlogstats`, written in `python`, to track developers' contributions to one or more Git repositories within a particular time range. GitHub's Insights tools and charts are not extremely useful, and often omit contributors or give misleading statistics.

This script calculates the following, for each developer in each repository:

- number of **commits**
- number of **lines added**
- number of **lines deleted**
- number of **files changed**
- number of **merges** into the analyzed branch

With `--github`, it also reports each developer's GitHub **pull requests** opened, merged, closed without merging and merged by themselves, their **pushes** to the analyzed branch, their commits made on GitHub's **website**, and their **git and GitHub email addresses**. It matches each GitHub account to the developer's git names and combines a developer who committed under several names into one row (see [GitHub statistics](#github-statistics)).

The results can be formatted as `csv`, `json`, or `markdown`.

The companion command `aistats` reports how engaged each developer was in supervising AI coding agents, from the session transcripts saved in their repositories (see [AI agent engagement](#ai-agent-engagement-aistats)).

## Install

`gitlogstats` can be installed with a package manager such as `pip`

e.g. `pip install gitlogstats`, `pip3 install gitlogstats`, depending on your environment.

## Usage

The command `gitlogstats --help` shows the usage instructions:

```
usage: gitlogstats [-h] (-r REPOSITORY | -rf REPOFILE) [-u USER] [-s START]
                   [-e END] [-x EXCLUSIONS] [--extend-exclusions EXCLUSIONS]
                   [--no-gitignore] [-f {csv,json,markdown}] [-b BRANCH] [-v]
                   [-c] [-a {developer,repository,day}] [--github] [--clobber]

options:
  -h, --help            show this help message and exit
  -r REPOSITORY, --repository REPOSITORY
                        the public URL of the repository whose logs to parse
  -rf REPOFILE, --repofile REPOFILE
                        the path to simple text file with a list of repository
                        URLs to parse
  -u USER, --user USER  The git username (or email address) to report. Default
                        is all contributing users
  -s START, --start START
                        Start date in mm/dd/yyyy format, optionally with a
                        24-hour time, e.g. "09/01/2029 09:00". Without a time,
                        the day starts at midnight
  -e END, --end END     End date in mm/dd/yyyy format, optionally with a
                        24-hour time, e.g. "10/16/2029 17:00", which is
                        included. Without a time, the whole day is included
  -x EXCLUSIONS, --exclusions EXCLUSIONS
                        A comma-separated list of files, patterns or
                        directories to exclude, ignoring case, e.g.
                        --exclusions "foo.zip, *.jpg, vendor". Replaces the
                        default list; use "" for no patterns (and --no-
                        gitignore to exclude nothing at all)
  --extend-exclusions EXCLUSIONS
                        A comma-separated list of files, patterns or
                        directories to exclude in addition to the default list
                        (or to the list given with -x), e.g. --extend-
                        exclusions "*.md, docs"
  --no-gitignore        Count files that the repository's .gitignore ignores;
                        by default they are excluded
  -f {csv,json,markdown}, --format {csv,json,markdown}
                        The format in which to output the results
  -b BRANCH, --branch BRANCH
                        The branch to parse, if not the default branch
  -v, --verbose         Whether to output debugging info
  -c, --clean           Remove contributors without any contribuition
  -a {developer,repository,day}, --aggregate {developer,repository,day}
                        Combine the results into one row per developer, summed
                        over all repositories, one row per repository, summed
                        over its contributors, or one row per day with
                        activity, summed over everyone
  --github              Also report GitHub pull requests opened, merged,
                        closed and self-merged per contributor, with their git
                        and GitHub emails, their pushes to the analyzed branch
                        and their commits made on the GitHub website, and
                        match GitHub users to git authors. Needs the GitHub
                        CLI (gh), signed in
  --clobber             Delete the repository clones this run used from the
                        repos/ directory after printing the results (default:
                        keep them for faster later runs)
```

In case `gitlogstats` is not found as a command, even after installing, try `python -m gitlogstats` or `python3 -m gitlogstats` instead.

## Example usage

### Single versus multiple repository analytics

The `-r` and `-rf` flags control whether the script looks at a single repository, or a batch of repositories stored in a simple text file. Each repository is named in the `repository` column by its owner and name, such as `bloombar/gitlogstats` (or the folder above it and its name, for a local path). Since version 1.8.0 this includes the owner, so forks with the same name are never mixed up; earlier versions showed the name alone. If two repositories in one run would still get the same label (for example `alice/proj` on both GitHub and GitLab), each is shown by its URL instead, without any password or token in it.

Output the contributions of all developers to a single repository:

```bash
gitlogstats -r https://github.com/bloombar/gitlogstats.git
```

Output the contributions of all developers to a set of repositories stored in a file named `repos.txt`, one URL per line (see [example file](./repos.txt)). Blank lines and lines starting with `#` are ignored. The results for all repositories are combined into a single table:

```bash
gitlogstats -rf repos.txt
```

### Individual contributor versus all contributors

By default, the statistics of all contributors are calculated. The `-u` flag can be used to limit the analysis to just a single contributor by referencing their git username or email address. The match is exact, so `-u Al` does not include commits by `Alice`.

Output the contributions of only the contributor named `bloombar` to a single repository:

```bash
gitlogstats -u bloombar -r https://github.com/bloombar/gitlogstats.git
```

The same, but to a batch of repositories listed in the `repos.txt` file:

```
gitlogstats -u bloombar -rf repos.txt
```

### Custom date range

By default, contributions from a year ago until today are analyzed. Use the `-s` and `-e` flags to specify a different start and end date, respectively. Both dates are inclusive: all commits made from the start of the start date to the end of the end date (by commit date, in local time) are counted. A date may also carry a time of day, [shown below](#times-of-day).

Output the contributions to a single repository for a specific date range, inclusive.

```bash
gitlogstats -s 11/15/2021 -e 12/15/2021 -r https://github.com/bloombar/gitlogstats.git
```

The same, but to a batch of repositories listed in the `repos.txt` file:

```
gitlogstats -s 11/15/2021 -e 12/15/2021 -rf repos.txt
```

#### Times of day

Add a 24-hour time after a date (`HH:MM` or `HH:MM:SS`, quoted because of the space) to start or end the range at that moment, e.g. at an assignment's deadline. An end time is included, to the end of its minute when no seconds are given, so this counts commits from 9 AM on November 15 up to and including 5:00 PM (5:00:59) on December 15:

```bash
gitlogstats -s "11/15/2021 09:00" -e "12/15/2021 17:00" -rf repos.txt
```

### Excluding files

By default, common generated, dependency and binary files are left out of the analysis:

- package and lock files: `*.json` (so `package.json` and `package-lock.json` too), `*.lock` (so `Pipfile.lock`, `yarn.lock`, `poetry.lock`, `uv.lock`, `Gemfile.lock`, `Cargo.lock` and `composer.lock` too), `Pipfile`, `requirements.txt`, `pnpm-lock.yaml`, `go.sum`
- dependency and build folders: `node_modules`, `.venv`, `venv`, `__pycache__`, `dist`, `build`
- minified and generated web files: `*.min.js`, `*.min.css`, `*.map`
- images: `*.jpg`, `*.jpeg`, `*.png`, `*.gif`, `*.svg`, `*.webp`, `*.ico`, `*.bmp`, `*.tiff`
- documents, data and archives: `*.pdf`, `*.csv`, `*.zip`, `*.gz`, `*.tar`, `*.7z`, `*.rar`, `*.jar`
- fonts and media: `*.woff`, `*.woff2`, `*.ttf`, `*.otf`, `*.mp3`, `*.mp4`, `*.mov`, `*.wav`
- `.DS_Store`

Use `-x` to give your own comma-separated list instead. It replaces the default list rather than adding to it. To keep the defaults and exclude more, use `--extend-exclusions` instead. If the same pattern is given twice (for example in both lists, or once as `vendor` and once as `Vendor/`), it is used once.

Each item can be a file name, a glob pattern or a directory, and is matched in any directory of the repository. A directory name, such as `vendor` or `vendor/`, excludes everything inside it, and a file with that name too. A path such as `docs/*.md` matches only inside directories with that name.

Matching ignores case, so `*.jpg` also excludes `IMG_0001.JPG`, and `vendor` also excludes `Vendor/`.

```
gitlogstats -rf repos.txt -x "*.json, *.lock, vendor, docs/*.md"
```

Exclude Markdown files as well as the defaults:

```
gitlogstats -rf repos.txt --extend-exclusions "*.md"
```

`--extend-exclusions` adds to whatever `-x` gives, so this excludes only Markdown files (and files ignored by `.gitignore`, below):

```
gitlogstats -rf repos.txt -x "" --extend-exclusions "*.md"
```

Excluded files are left out of the commit, line and file counts. A commit that only touches excluded files is not counted at all. Exclusions do not affect the merge count.

#### Files ignored by `.gitignore`

Files that the analyzed branch's `.gitignore` files ignore are excluded too, even if they were committed: for example a `node_modules` or `venv` folder committed before the `.gitignore` that lists it, and the later commit that removes it. git itself decides what is ignored, so `.gitignore` files in subfolders and `!` negations work as usual; your own global ignore file is not used. The `.gitignore` of the branch as it is now applies to the whole date range. This happens whatever `-x` gives; `--verbose` lists the files and folders excluded this way.

Count files ignored by `.gitignore`:

```
gitlogstats -rf repos.txt --no-gitignore
```

Exclude nothing at all:

```
gitlogstats -rf repos.txt -x "" --no-gitignore
```

### Filter Contributors

By default, every contributor in a repository's history is listed, with zeros for those who were inactive in the date range. Use `-c` to show only contributors with activity.

```
gitlogstats -rf repos.txt -c
```

### Totals per developer or per repository

By default there is one row per contributor per repository. Add `-a developer` to get one row per developer with their statistics summed over every repository, or `-a repository` to get one row per repository summed over its contributors.

```
gitlogstats -rf repos.txt -a developer
gitlogstats -rf repos.txt -a repository
```

Developer rows have no `repository` column; instead a `repositories` column counts the repositories the developer was active in during the date range. Repository rows have no username or email columns; a `contributors` column counts the contributors who were active in the repository during the date range. `-u` and `-c` are applied first, so `-u alice -a repository` shows Alice's share of each repository. With `--github`, a developer's rows are combined by GitHub username, so different git names linked to one GitHub account become one row, and their email addresses are listed together. A developer matched to a GitHub account in one repository but not in another (for example a repository not on GitHub) keeps a separate row for each.

### Activity per day

Add `-a day` to get one row per day on which anything happened, summed over every contributor and repository, in date order:

```
gitlogstats -rf repos.txt -a day
```

The columns are `date`, the usual counts, `repositories` (how many repositories had activity that day) and `contributors` (how many developers were active that day; someone active in several repositories counts once, but, as with `-a developer`, someone matched to a GitHub account in one repository and not in another counts twice). Every event is counted on its own day in local time: commits and merges on their commit date and, with `--github`, pull requests on the day they were opened, merged or closed and pushes on the day they were pushed. The days therefore add up to the totals printed without `-a`. Days without activity are left out. Combine with `-u` to see one contributor's days.

### Cloned repositories

Each repository is cloned into a `repos/` directory under the directory you run the command from, and later runs update (`git pull`) the existing clone instead of cloning again, which makes them much faster. Repositories with the same name (such as two forks, `alice/project` and `bob/project`) get separate folders, `repos/project` and `repos/project-2`. Add `--clobber` to delete the clones the run used, once the results have been printed; `repos/` itself is removed too if nothing else is left in it. Clones from other runs are kept, and nothing is deleted if the run fails before printing, so you can inspect it. With `-v`, each deleted path is listed on standard error.

```
gitlogstats -rf repos.txt --clobber
```

`--clobber` is unrelated to `-c/--clean`, which only hides contributors without activity.

### GitHub statistics

Add `--github` to also report each contributor's pull requests, pushes, website commits and email addresses. Nine columns are appended to every output format:

| Column                | Meaning                                                                                                 |
| --------------------- | ------------------------------------------------------------------------------------------------------- |
| `github_username`     | the GitHub account matched to the contributor (never the display name), so you can check the matching   |
| `prs_opened`          | pull requests they opened in the date range, whatever their state now (drafts included)                 |
| `prs_merged`          | pull requests they authored that were merged in the date range, by anyone and in any way (squash too)   |
| `prs_closed_unmerged` | pull requests they authored that were closed without merging in the date range                          |
| `prs_self_merged`     | pull requests they authored and also merged themselves, merged in the date range (also in `prs_merged`) |
| `git_email`           | every distinct author email of the git names combined into the row, sorted alphabetically (ignoring case) and separated by `; `; empty for a GitHub-only row |
| `github_email`        | the public email on the matched GitHub profile; empty when the profile has none (GitHub does not reveal private emails) or no account matched |
| `pushes_to_default`   | times they pushed directly to the analyzed branch (the default branch, or the `-b` branch) in the date range; each push counts once however many commits it carries. Pull request merges, merge-queue merges and creating or deleting branches are not pushes |
| `web_commits`         | their commits counted in `commits` that were made on GitHub's website (committer `GitHub <noreply@github.com>`), such as editing, creating, deleting or uploading a file in the browser; never more than `commits`. The commit GitHub makes when it squash- or rebase-merges a pull request is not counted |
| `reviews_given`       | reviews they submitted in the date range (by submission time) on pull requests written by someone else, whatever the review's verdict (approved, changes requested, commented or dismissed). Reviews not yet submitted (pending) and reviews of their own pull requests are not counted |
| `reviews_with_comments` | the part of `reviews_given` that says something: the review has text, or at least one inline comment on the code. A bare approval with no text is counted in `reviews_given` only; never more than `reviews_given` |

```
gitlogstats -r https://github.com/bloombar/gitlogstats.git --github
```

**Requirements.** Only `--github` needs the [GitHub CLI](https://cli.github.com) (`gh`); without the flag nothing changes and GitHub is never contacted. Install `gh`, then run `gh auth login`. The tool checks this before cloning anything. If it fails, nothing is printed to standard output, the exit status is 1 and one of these messages is printed to standard error:

```
gitlogstats: --github needs the GitHub CLI (gh), which is not installed. Install it from https://cli.github.com and run 'gh auth login', or run without --github.
gitlogstats: --github needs the GitHub CLI (gh) to be signed in. Run 'gh auth login', or run without --github.
```

**Empty versus zero.** A zero means GitHub was asked and the person has none. An empty value (`null` in JSON) means GitHub could not be asked for that repository: it is not on github.com, or the request failed (no network, rate limit, a private repository you cannot see). The git statistics are still reported, the reason is printed to standard error, and the other repositories carry on. A contributor with no GitHub account matched has an empty `github_username` and zero pull requests. A GitHub user who opened pull requests or pushed but has no commits is listed in a row of their own with an empty `username` and zero git statistics. When GitHub could not be asked, `git_email` is still filled in and `github_email` is empty. The emails come from the whole history of the branch, not only from commits in the date range.

**Limits of pushes and website commits.** Pushes come from GitHub's repository activity record, which starts in September 2023: earlier pushes are not counted, however old the date range. A file edited on the website directly on the analyzed branch is recorded by GitHub as a push too, so it counts in both `pushes_to_default` and `web_commits`. Reading it works for any public repository you can see; for a private one you need access to it, and if GitHub refuses, the repository's GitHub columns are empty with the reason on standard error, as above. A push is credited to the GitHub user who pushed it, so a person who only pushes (and has no commits or pull requests in the range) still gets a row of their own. Pushes made while a tag or commit (not a branch) is checked out with `-b` are not counted. Website commits are recognised by GitHub being the committer, so commits made through GitHub's API, for example in the `github.dev` editor, are counted as website commits too, and so is the first commit GitHub creates when a repository is created on the website. Website commits follow `commits`: the same date range, exclusions (`-x`, `--extend-exclusions`, `.gitignore`) and branch, credited to the commit's author and added up when names are combined into one row.

**Limits of reviews.** Reviews come from the same request as the pull requests, so they cost no extra `gh` calls. Only the first 100 reviews of each pull request are read; a pull request with more has the rest left out. A review is credited to the GitHub user who submitted it, so a person who only reviews (and has no commits, pull requests or pushes in the range) still gets a row of their own. A review made by an AI agent through someone's GitHub account is that person's review; a bot account such as `copilot-pull-request-reviewer[bot]` gets a row of its own, as a bot that opens pull requests does. With `-b`, only reviews of pull requests whose base branch is that branch are counted.

**Matching GitHub users to git authors.** Each git author name is compared with the GitHub users active in the repository, trying these in order and stopping at the first that finds exactly one user:

1. **Email.** The email is a GitHub `noreply` address containing the username, GitHub itself links one of the author's commits to an account, or the email is the public email of a GitHub profile.
2. **Username.** The author name, or the part of the email before the `@`, is the GitHub username (ignoring case, and treating spaces, hyphens, underscores and dots as alike). The part before the `@` is skipped when it names a role rather than a person (such as `noreply`, `admin` or `info`), or when several author names in the repository share it (`alex@gmail…` and `alex@school…`), since it could belong to either.
3. **Display name.** The author name is the GitHub profile name (ignoring case, accents, punctuation and word order, so `Grace Hopper` matches `Hopper, Grace`).

If a step finds several users it is skipped as ambiguous and the next is tried. All git names matched to one GitHub user become one row: the `username` is the name with the most commits and the git statistics are added up. Use `-v` to see which step matched each name, the ambiguous and unmatched names, and how many `gh` calls were made. A wrong match can be fixed with a `.mailmap` file.

**How the other options apply.**

- `-s` / `-e`: each pull request count uses its own timestamp (opened, merged or closed), each push its push time, and each review its submission time, against the same inclusive local-time range as commits.
- `-b`: only pull requests (and reviews of pull requests) whose base branch is that branch are counted (without `-b`, all pull requests count), and pushes and website commits are counted on that branch instead of the default branch.
- `-u`: selects the combined row whose author names or emails equal the value exactly, or whose GitHub username equals it ignoring case. The whole combined row is reported, so `-u` with one email address also includes the person's commits under their other names and emails, and a value that matches nobody prints no row.
- `-c`: removes only rows with no git activity, no pull requests, no pushes and no reviews. Email addresses do not count as activity.
- `-x`: has no effect on pull requests, pushes or reviews; it does apply to `web_commits`, which only counts commits that `commits` counts.

### Formatting the results

The results can be formatted as `csv`, `json`, or a `markdown` table. The default is `csv`. Use the `-f` flag to control the output format.

```
gitlogstats -s 11/15/2021 -e 12/15/2021 -rf repos.txt -f markdown
```

### Combinations

Flags can be combined to provide more targeted analysis, e.g. a specific contributor over a specific date range

```
gitlogstats -u bloombar -s 11/15/2021 -e 12/15/2021 -r https://github.com/bloombar/gitlogstats.git -f json
```

The same, but to a batch of repositories listed in the `repos.txt` file:

```
gitlogstats -u bloombar -s 11/15/2021 -e 12/15/2021 -rf repos.txt -f json
```

### Debugging

Use `-v` to print debugging information. It is written to standard error, so the results on standard output can still be redirected to a file or piped to another program.

## AI agent engagement: `aistats`

Installing `gitlogstats` also installs `aistats`, a second command for courses in which students build their project with AI coding agents (Claude Code, GitHub Copilot agent mode in VS Code, OpenAI Codex CLI) and are graded on how well they supervise them. A hook in each student's repository saves a copy of every agent session's transcript under `ai/transcripts/<git username>/<tool>/<session id>--<branch>.jsonl`, with a `.meta.json` file beside it that records the tool, the session id and the student's git name and email. Students commit and push these files. `aistats` reads them and prints counts in the same CSV, JSON or Markdown shape as `gitlogstats`, so the same scoring notebook can use them.

```
aistats -r https://github.com/owner/student-project.git -s 09/01/2029 -e 12/15/2029
aistats -rf repos.txt -a developer -f json
aistats -rf repos.txt -a session -c
aistats -rf repos.txt -g --min-messages 3
```

It clones repositories the same way (`-r` or `-rf`, the `repos/` folder, `--clobber`) and reads the transcripts from **every branch pushed to the remote**, without checking any branch out. A session saved on several branches is counted once, using its most recently saved copy. `-b BRANCH` reads one branch only, `-u` selects one developer by exact git username or email, `-c` removes rows with no human messages, `-f` picks the format and `-v` reports on standard error which files were read, which duplicates were dropped and which files were skipped and why (for example, no readable `.meta.json`). Only events inside `-s`/`-e` (local time, with the optional times of day of `gitlogstats`) are counted.

The default output has one row per developer per repository, with these columns:

| Column | Meaning |
| --- | --- |
| `repository`, `username`, `email` | the repository (`owner/name`), and the developer's git username and email from the meta files; sessions are grouped by exact username across tools |
| `github_username` | the developer's GitHub login with `-g/--github` (see below), otherwise empty; the column is there for the scoring notebook |
| `sessions` | sessions with at least one human message in the date range |
| `active_days` | distinct local days with at least one human message |
| `human_messages`, `human_words` | prompts typed by the human, and the words in them |
| `interruptions` | times the human stopped the agent mid-turn |
| `rejections` | tool calls the human refused |
| `manual_approvals` | tool calls a human approved when asked (not those the settings approve automatically) |
| `tool_calls` | tool calls made by the agents, subagents included |
| `agent_breaches` | shell commands the agents ran that break the course's git conventions: `git push` with `--force`, `-f` or `--force-with-lease`; `git rebase`; `--no-verify` on any git command, or `git commit -n`; setting `core.hooksPath`; and `git push <remote> main` or `master`. They count whether or not they succeeded |

`-a developer` gives one row per developer summed over all repositories (`repository` becomes `repositories`, the number of repositories with activity; a day worked in several repositories counts once in `active_days`). `-a session` gives one row per session, with `repository, username, email, tool, session_id, branches, first_activity, last_activity` and the counts, to help an instructor choose which transcripts to read.

### Pull requests and their transcripts (`-g/--github`)

With `-g` (or `--github`), `aistats` also asks GitHub, through the GitHub CLI (`gh`, installed and signed in, as for `gitlogstats --github`), which pull requests each student opened, and checks whether a transcript covers each one. A pull request is **covered** by a session of the same student that was saved on the pull request's head branch (the branch names the session's meta files list).

- **GitHub usernames.** Students are asked to set `git config user.name` to their GitHub username, so a git user name equal to the login of a pull-request author, reviewer or contributor (ignoring case) is that user. Other names are matched by email, username and display name, as `gitlogstats --github` does. The repository's commit authors are matched too, so a student who saved no transcript is still recognised. Several git names of one GitHub user become one row. `-v` lists every match, ambiguous name and unmatched name.
- **New columns**, after all the others in the default and `-a developer` outputs (summed over repositories with `-a developer`, where a developer is their GitHub user):

| Column | Meaning |
| --- | --- |
| `prs_opened` | the student's pull requests created in the `-s`/`-e` range, in any state (with `-b`, only those into that branch) |
| `prs_without_transcript` | of those, the ones no session of the student covers |
| `unsupervised_prs` | of the covered ones, those whose covering sessions hold, all together, fewer human messages than `--min-messages` (default 2): the agent was given one prompt and left alone. Messages are counted over the whole sessions, not only the date range, since the work on a pull request may have started before it |

- `-a session` gains a `pull_requests` column listing the pull requests each session covers, e.g. `#3; #7`.
- A student who opened pull requests but saved no transcript gets a row named by their GitHub login, with every transcript count 0 and `prs_without_transcript` equal to `prs_opened`. `-c` keeps such rows, since pull requests are activity.
- `-u` also accepts a GitHub login (ignoring case). A student's pull requests are always checked against all of their sessions, even when `-u` picks one of their emails.
- Pull requests by bots, deleted accounts, or logins that match no git identity in the repository are ignored (listed with `-v`).
- If GitHub cannot be read for a repository (not on github.com, rate limit, no access), a message on standard error says why and its GitHub columns are left empty (`null` in JSON). Without `-g`, the output is exactly as before.

Limitations: the match is by branch **name** only. A pull request from a fork has its head branch in the fork, so it counts as covered by a session saved on a branch of the same name in the base repository (for example `main`). A pull request whose fork was deleted has no head branch and is never covered. A session only covers a pull request if its meta file was saved on the head branch, so a student who works on one branch and opens the pull request from another is reported as having no transcript.

### What each tool records

Not every tool records every metric, and a metric a tool does not record counts as 0, so **comparing students who use different tools is not fair**:

| Tool | Human messages | Interruptions | Rejections and manual approvals | Tool calls and breaches |
| --- | --- | --- | --- | --- |
| Claude Code | yes | yes | yes | yes |
| GitHub Copilot (VS Code) | yes | inferred: a turn that never ends, other than the last one | not recorded (0) | yes |
| OpenAI Codex CLI (**experimental**) | yes | yes | not recorded (0) | yes |

The Codex parser was written from the OpenAI Codex source code, not from real transcripts, and has not been checked against real sessions.

### Limitations

- The counts measure **activity, not quality**. A long, careful prompt and a padded one both add to `human_messages` and `human_words`; read the transcripts of the sessions the table points you to (`-a session`) before grading.
- Transcripts are saved by a hook that students run and commit, so a student can omit sessions. The hook also shortens text values longer than 4000 characters, so the words of a very long prompt are understated.
- A student is identified by the git user name in the meta file, matched exactly. A session whose folder name differs from its meta file's user name (for example a teammate's file committed by mistake) is credited to the meta file's user and reported with `-v`.
- `agent_breaches` read the command text only, conservatively: a command built by a script, or run through `$(...)`, is not seen.

## How statistics are counted

- **commits** — non-merge commits authored by the contributor in the date range. Commits that change no files, or only excluded files (`-x`, `--extend-exclusions`, `.gitignore`), are not counted. Merge commits are counted under **merges** instead.
- **insertions** / **deletions** — lines added and removed, as reported by `git log --shortstat`. Binary files add no lines, and merges add none either, so merged work is never counted twice.
- **files** — the number of files each commit changed, summed over the contributor's commits.
- **merges** — merge commits the contributor made directly on the analyzed branch in the date range. The author of a merge commit is the person who merged, so this covers merges made locally and pushed, and pull requests merged on GitHub, GitLab or Bitbucket with a merge commit.

Some merges are not counted:

- Merges that leave no merge commit: fast-forward merges, and pull requests merged with "Squash and merge" or "Rebase and merge". A squash commit counts as an ordinary commit by whoever made it.
- Merges made inside another branch, such as merging `main` into a feature branch with `git pull` or GitHub's "Update branch" button. These keep a branch up to date rather than merge work into it.
- Merges on other branches, unless that branch is analyzed with `-b`.
- Local merges that were never pushed.

A merge made on GitHub uses the person's GitHub profile name and email, which may differ from their local git settings. They can then appear under two names; `--github` combines them into one row (see [Redundant usernames](#redundant-usernames)).

Each commit is credited to its author's name, after applying the repository's `.mailmap` if it has one. Merges are credited the same way. Commit messages are never read, so statistics are the same whether messages are one line, many lines, or empty.

## Development

The package source is in `src/gitlogstats/` and the tests are in `tests/`. Install the development dependencies and run the tests:

```bash
pip install -e ".[dev]"
pytest
```

Python code follows PEP 8 and is formatted with [Black](https://black.readthedocs.io/). The specification is in [docs/SPEC.md](./docs/SPEC.md), and the [project board](https://github.com/users/bloombar/projects/4) is generated from it with `npm run board:derive` and `npm run board:sync` (requires Node and the `gh` CLI).

## Words of caution

### Large numbers of additions or deletions

If a particular contricutor shows a very large number of additions or deletions, typically on the order of many hundreds or thousands, this could be a sign of poor usage of version control.

Most likely, the contributor has failed to update their version control settings to ignore platform or 3rd party code to (i.e. has not updated their `.gitignore` file prior to adding such code), and is therefore tracking additions/deletions of code that is not theirs. The entire contribution for that user during this date range should be ignored in this case until the developer fixes this problem.

### Redundant usernames

The output of the script sometimes lists the same individual contributor under more than one git username. This is most likely due to different username settings for various git and GitHub clients: for example, a merge made on GitHub's website uses the person's GitHub display name, while their own commits use their local `user.name`.

With `--github`, names that belong to the same GitHub account are combined into one row automatically, with their statistics added up (see [GitHub statistics](#github-statistics)). Check the `github_username` and `git_email` columns to see which names were combined. A name GitHub cannot link to any account, for example one whose email is a laptop's default address, keeps a row of its own; add the two names to a `.mailmap` file to combine them.

Without `--github`, or for a repository not on GitHub, add up the rows of a developer who appears under several names yourself, or map the names together in a `.mailmap` file.
