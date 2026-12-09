# gitlogstats — Specification

`gitlogstats` is a command-line tool, written in Python, that reports each developer's contributions to one or more Git repositories within a date range. It exists because GitHub's Insights charts often omit contributors or give misleading statistics; `gitlogstats` reads the git history directly instead.

This document describes what the tool does today and what is planned. Each requirement carries a **Status** (`Done`, `In Progress` or `Todo`), and the project board is generated from this file (`npm run board:derive`, then `npm run board:sync`).

## 1. Overview

- **Users:** instructors, team leads and developers who run the tool in a terminal against public (or locally accessible) repositories, typically a batch of student or team repositories.
- **Input:** one repository URL, or a text file listing many.
- **Output:** one row per contributor per repository with commits, lines inserted, lines deleted and files changed — as CSV, JSON or a Markdown table, written to standard output. A second command, `aistats` (section 7), reports engagement with AI coding agents from transcripts saved in the repositories.
- **Platform:** Python 3.7+, with `git` installed and on the `PATH`. Distributed on PyPI as `gitlogstats`.

## 2. Requirements

### 1. Repository Selection

#### REPO-1 Single repository

`-r/--repository <url>` analyzes one repository. Any URL or path that `git clone` accepts works, including HTTPS, SSH (`git@host:user/repo.git`) and local paths. Exactly one of `-r` or `-rf` is required.

**Status:** Done

#### REPO-2 Repository list file

`-rf/--repofile <path>` analyzes every repository listed in a plain text file, one URL per line. Surrounding whitespace is ignored, as are blank lines and lines starting with `#`.

**Status:** Done

#### REPO-3 Local clone cache

Repositories are cloned into a `repos/` directory under the current working directory, in a folder named the way `git clone` names it (the last path segment, minus a trailing `.git`; dots in the name are kept), or a numbered variant of it when another repository has that name (REPO-6). On later runs the existing clone is updated with `git pull` instead of being cloned again. `--clobber` removes the clones after the run (REPO-5).

**Status:** Done

#### REPO-4 Branch selection

`-b/--branch <name>` checks out the given branch before statistics are computed. Without `-b`, the repository's default branch is used — including when an earlier run left the cached clone on another branch. With `--github`, it also limits which pull requests are counted to those whose base branch is that branch (CLI-3).

**Status:** Done

#### REPO-5 Remove clones after the run

`--clobber` deletes the clones this run used from the `repos/` directory (REPO-3) once the results have been printed, and then removes `repos/` itself if nothing else is left in it. Clones in `repos/` that this run did not use are kept. It is off by default, so clones are kept and reused by later runs. If the run fails before the results are printed, nothing is deleted, so the clones can be inspected. Only directories inside `repos/` are deleted; a symbolic link in place of a clone is removed without following it. If `repos/` is itself a symbolic link to another directory, the clones are deleted from that directory and the link is kept. A clone that cannot be fully deleted (e.g. it contains a folder the user cannot open) is reported on standard error and the remaining clones are still deleted; the exit status stays 0, since the results were printed. Read-only files that git writes inside a clone (as on Windows) are deleted too. With `-v`, each deleted path is printed to standard error. The name follows build tools such as Rake, where `clean` removes intermediate files and `clobber` also removes caches; it is unrelated to `-c/--clean` (FILT-4).

**Status:** Done

#### REPO-6 Repositories with the same name

Repositories whose names are the same (e.g. two forks, `alice/project` and `bob/project`, or two local paths ending in `project`) are each cloned and analyzed separately, never one in place of the other, in one run or across runs. A clone in `repos/` is reused only for the repository it was cloned from (its `origin` URL equals the URL given, or, for a local path, leads to the same folder); a folder in `repos/` that is not a clone, or has no `origin`, is left untouched. The first repository with a name uses `repos/<name>` (REPO-3), so existing clones are still reused; a different repository with the same name uses the first free folder among `repos/<name>-2`, `repos/<name>-3`, and so on, checked the same way. The `repository` column tells them apart by owner (OUT-8).

**Status:** Done

### 2. Contribution Statistics

#### STAT-1 Commit count

For each contributor, the number of non-merge commits they authored in the date range. Merge commits are counted separately (STAT-7), not as commits. Commits that change no files (empty commits) and commits that only touch excluded files (FILT-3, FILT-8) are not counted. The count does not depend on git's history simplification: commits are never hidden because of how the exclusions interact with merges.

**Status:** Done

#### STAT-2 Lines inserted and deleted

For each contributor, the sum of lines inserted and lines deleted across their commits, as reported by `git log --shortstat`. Binary files add no lines. Merge commits add no lines, so work merged from a branch is never counted twice.

**Status:** Done

#### STAT-3 Files changed

For each contributor, the sum over their commits of the number of files each commit changed, as reported by `git log --shortstat` (binary files and renames included).

**Status:** Done

#### STAT-4 Exact author attribution

Each commit is credited to exactly one contributor: the commit's author name. Names that are prefixes of each other (`Al`, `Alice`), or that contain spaces, quotes, brackets or other symbols, are kept apart and counted correctly. The per-contributor totals for a repository add up to the repository's totals.

**Status:** Done

#### STAT-5 Statistics independent of commit messages

Statistics are correct whatever the commit messages contain: single-line, multi-line (with or without a blank line after the subject), empty, non-English, or text that looks like `git log` output (e.g. `commit abc123` or `3 files changed`). Commit messages are never read; each commit's author and change summary come from a machine-readable `git log` format.

**Status:** Done

#### STAT-6 Mailmap identities

Author names are taken after applying the repository's `.mailmap`, so a developer who committed under several names or email addresses can be reported as one contributor when the repository maps them.

**Status:** Done

#### STAT-7 Merge count

For each contributor, the number of merge commits they authored directly on the analyzed branch (its first-parent line) in the date range, reported in a `merges` column. The author of a merge commit is the person who merged, so this covers merges made locally and pushed, and pull requests merged on GitHub, GitLab or Bitbucket with a merge commit, where the hosting service is only the committer. Octopus merges count once. Not counted: fast-forward, squash and rebase merges (no merge commit exists); merges made inside other branches, such as merging the main branch into a feature branch to update it; merges on branches other than the analyzed one; and local merges that were never pushed. File exclusions (FILT-3) do not affect merges. Merges are not counted as commits and add no lines or files.

**Status:** Done

#### STAT-8 Pull requests opened

With `--github` (CLI-3), for each contributor, the number of pull requests they authored on GitHub whose creation time (`created_at`) falls in the date range, whatever their state now (open, merged or closed; drafts included). Reported in a `prs_opened` column.

**Status:** Done

#### STAT-9 Pull requests merged

With `--github`, for each contributor, the number of pull requests they authored that were merged (`merged_at` set) in the date range, whoever merged them. Reported in a `prs_merged` column. Unlike merges (STAT-7), this counts squash and rebase merges too, since GitHub records them as merged pull requests.

**Status:** Done

#### STAT-10 Pull requests closed without merging

With `--github`, for each contributor, the number of pull requests they authored that were closed without being merged (`state` closed and `merged_at` not set), with a closing time (`closed_at`) in the date range. Reported in a `prs_closed_unmerged` column.

**Status:** Done

#### STAT-11 Matching GitHub users to git authors

With `--github`, each pull-request author (a GitHub username) is matched to the git identities (author name and email) in the repository's history. Each git identity is tried against the GitHub users active in that repository (pull-request authors and the accounts GitHub links to its commits), tier by tier, stopping at the first tier that finds exactly one GitHub user:

1. **Email.** The email is a GitHub `noreply` address (`12345+login@users.noreply.github.com` or `login@users.noreply.github.com`); or GitHub links one of the identity's commits to an account (the commit's `author.login`, which covers private emails GitHub knows but does not publish); or the email equals a candidate's public profile email (case-insensitive).
2. **Username.** The author name, or the email's local part (before `@`), equals a candidate's GitHub username, ignoring case and treating spaces, hyphens, underscores and dots as the same (`Ada Lovelace` matches `Ada-Lovelace`). An email local part is not used when it names a role rather than a person (such as `noreply`, `admin` or `info`), or when it is shared by several author names in the repository (`alex@gmail…` and `alex@school…`), since it could belong to either.
3. **Display name.** The author name equals a candidate's GitHub display name, ignoring case, accents, repeated spaces and punctuation, and word order (`Grace Hopper` matches `Hopper, Grace`).
4. **No match.** A GitHub user matched by no git identity is reported in a row of its own, with an empty `username`, its pull-request statistics and zero git statistics.

If a tier finds several GitHub users for one identity, that tier is skipped as ambiguous and the next is tried; ambiguous and unmatched identities are listed with `-v`. All git identities matched to the same GitHub user are combined into one row: the `username` is the matched author name with the most commits (ties broken alphabetically), and the git statistics are summed. A git identity matched to no GitHub user keeps its own row with an empty `github_username` and zero pull-request statistics. Every row carries the matched GitHub username (never the display name) in a `github_username` column, so matches can be checked and corrected by hand, e.g. with a `.mailmap` (STAT-6).

**Status:** Done

#### STAT-12 Self-merged pull requests

With `--github`, for each contributor, the number of pull requests they authored and also merged themselves (the GitHub user who merged the pull request is its author, ignoring case), with a merge time (`merged_at`) in the date range. Reported in a `prs_self_merged` column, appended after `prs_closed_unmerged`. Every self-merged pull request is also counted in `prs_merged` (STAT-9), so `prs_self_merged` is never larger than `prs_merged`. A merged pull request whose merger GitHub does not report (e.g. a deleted account) is not counted as self-merged. `-b` and `-s/-e` apply as for `prs_merged`.

**Status:** Done

#### STAT-13 Contributor email addresses

With `--github`, every row also reports the contributor's email addresses in two columns appended after `prs_self_merged`: `git_email` lists every distinct author email of the git identities combined into the row (STAT-11), sorted alphabetically (ignoring case) and separated by `; `, and is empty for a GitHub-only row; `github_email` is the public email on the matched GitHub user's profile, and is empty when the profile has none (GitHub does not reveal private emails) or the row has no GitHub user. Emails come from the whole history of the analyzed branch, like the contributor list, not only from commits in the date range. When GitHub statistics are unavailable for a repository (CLI-3), `git_email` is still filled in and `github_email` is empty (`null` in JSON). Without `--github`, neither column appears.

**Status:** Done

#### STAT-14 Pushes to the analyzed branch

With `--github`, for each contributor, the number of times they pushed directly to the analyzed branch (the default branch, or the `-b` branch) in the date range, reported in a `pushes_to_default` column appended after `github_email`. Pushes come from GitHub's repository activity record (`repos/{owner}/{repo}/activity`), which names the GitHub user who pushed: activity types `push` and `force_push` count; pull-request merges, merge-queue merges and branch creation or deletion do not. One push counts once however many commits it carries. Each push is filtered by its own timestamp, using the same inclusive local-time range as FILT-1, and credited to the row of the GitHub user who pushed (STAT-11); a GitHub user with pushes but no other row gets a GitHub-only row. GitHub's activity record does not go back before September 2023, so older pushes are not counted. Without `-b`, the branch is the default branch; if the clone is on no branch (a tag or commit was checked out), no pushes are counted. GitHub lets anyone who can see a public repository read its activity record; a private repository needs access to it.

**Status:** Done

#### STAT-15 Commits made on the GitHub website

With `--github`, for each contributor, how many of their commits counted in `commits` (STAT-1: same date range, exclusions and branch, merges excluded) were made on GitHub's website rather than in a local clone, reported in a `web_commits` column appended after `pushes_to_default`, so `web_commits` is never larger than `commits`. A commit counts when GitHub created it — its committer is `GitHub <noreply@github.com>` — and it is not the result of merging a pull request: a commit GitHub created when squash- or rebase-merging a pull request is not a website commit. Such a commit is the merge commit GitHub names for a merged pull request, or was committed within 2 seconds of one (the other commits of a rebase merge); GitHub commits the result a few seconds before it marks the pull request merged, so the pull request's merge time is used only when GitHub names no merge commit. A named merge commit committed more than a minute before or after the merge time is the pull request's own head commit, which reached the branch another way, so that pull request excludes nothing. A commit GitHub created when a repository was created on the website (a root commit) counts like any other. Such commits are typically file edits, creations, deletions and uploads made in the browser; commits made through GitHub's API (e.g. `github.dev`) look the same and are counted too. Website commits are credited to the commit's author, like `commits`, and summed when identities are combined (STAT-11). When GitHub statistics are unavailable for a repository (CLI-3), `pushes_to_default` and `web_commits` are empty (`null` in JSON).

**Status:** Done

#### STAT-16 Pull request reviews given

With `--github`, for each contributor, how many reviews they gave on other people's pull requests, reported in a `reviews_given` column, and how many of those said something, in a `reviews_with_comments` column, appended after `web_commits`. A bare approval is weaker evidence of engagement than a review that explains or questions something, so the two are kept apart. A review counts in `reviews_given` when it was submitted (a review still pending, which only its writer can see, never counts), its submission time (`submittedAt`) is in the date range, and the pull request was written by someone else (the reviewer is not the pull request's author, ignoring case; GitHub lets authors leave comment reviews on their own pull requests, which are not reviews given). Every verdict counts: approved, changes requested, commented and dismissed. `reviews_with_comments` is the part of `reviews_given` whose text is not blank (spaces and line breaks only do not count) or which has at least one inline comment on the code, so it is never larger than `reviews_given`. `-b` applies as for pull requests: only reviews of pull requests whose base branch is the analyzed branch count, and without `-b` every pull request counts. Reviews are filtered by their own timestamp, using the same inclusive local-time range as FILT-1, and with `-a day` a review is counted on the local day it was submitted. A review is credited to the GitHub user who submitted it (STAT-11), so a reviewer with no commits, pull requests or pushes gets a GitHub-only row of their own; a review by a deleted account is credited to `ghost`, and a bot reviewer to its login with `[bot]`, as for pull request authors. Reviews are read in the same request as the pull requests (STAT-8), so they cost no extra API calls, but only the first 100 reviews of each pull request are read; the rest are not counted. The pull requests from `fetch_pull_requests` also carry their number and head branch name, for matching them to other records. When GitHub statistics are unavailable for a repository (CLI-3), both columns are empty (`null` in JSON).

**Status:** Done

### 3. Filtering

#### FILT-1 Date range

`-s/--start` and `-e/--end` (format `mm/dd/yyyy`) limit the analysis to commits whose commit date falls between the start of the start date and the end of the end date, inclusive, in local time; with a time of day after a date, the range starts or ends at that moment instead (FILT-9). Defaults: one year ago until today. The output records the requested start and end dates on every row. With `--github`, each pull request and push count is filtered by its own timestamp in the same range (CLI-3).

**Status:** Done

#### FILT-2 Single contributor

`-u/--user <name>` reports only the contributor whose author name or email address matches exactly. Without `-u`, every contributor in the repository's history is reported. With `--github`, it selects the combined row, and a value may also be the GitHub username (ignoring case); see CLI-3.

**Status:** Done

#### FILT-3 File exclusions

`-x/--exclusions` takes a comma-separated list of file names, glob patterns or directories to leave out of the analysis, matched in any directory and ignoring case (FILT-5). A directory name (`vendor` or `vendor/`) excludes everything inside it, and a path pattern (`docs/*.md`) matches inside directories of that name. Surrounding spaces and empty items are ignored. The list replaces the default list (FILT-7), and `-x ""` excludes no patterns; `--extend-exclusions` adds to the list instead (FILT-6). Files ignored by the repository's `.gitignore` are excluded as well, whatever `-x` gives (FILT-8). Exclusions apply to commits, lines and files, but not to merges (STAT-7).

**Status:** Done

#### FILT-4 Remove inactive contributors

By default, contributors with no activity in the date range are listed with zeros. `-c/--clean` removes them. With `--github`, only rows with neither git, pull-request nor push activity are removed (CLI-3).

**Status:** Done

#### FILT-5 Case-insensitive exclusions

File exclusions (FILT-3) ignore the case of file and directory names, so `*.jpg` also excludes `IMG_0001.JPG` and `Photo.Jpg`, `package.json` also excludes `Package.JSON`, and `vendor` also excludes `Vendor/`. This applies to the default list and to patterns given with `-x`, on every operating system, whether or not the file system itself is case-sensitive.

**Status:** Done

#### FILT-6 Extend the default exclusions

`--extend-exclusions` takes a comma-separated list in the same form as `-x/--exclusions` (FILT-3) and adds it to the exclusions instead of replacing them, so `--extend-exclusions "*.md"` excludes Markdown files as well as the default list. Combined with `-x`, it adds to the list given with `-x`: `-x "" --extend-exclusions "*.md"` excludes only Markdown files (and `.gitignore`d files, FILT-8). Surrounding spaces and empty items are ignored, and an empty list adds nothing. The option has no short form.

**Status:** Done

#### FILT-7 Default exclusion list

Unless `-x` is given, these common generated, dependency and binary files are excluded:

- package and lock files: `*.json` (which covers `package.json` and `package-lock.json`), `*.lock` (which covers `Pipfile.lock`, `yarn.lock`, `poetry.lock`, `uv.lock`, `Gemfile.lock`, `Cargo.lock` and `composer.lock`), `Pipfile`, `requirements.txt`, `pnpm-lock.yaml`, `go.sum`
- dependency and build folders: `node_modules`, `.venv`, `venv`, `__pycache__`, `dist`, `build`
- minified and generated web files: `*.min.js`, `*.min.css`, `*.map`
- images: `*.jpg`, `*.jpeg`, `*.png`, `*.gif`, `*.svg`, `*.webp`, `*.ico`, `*.bmp`, `*.tiff`
- documents, data and archives: `*.pdf`, `*.csv`, `*.zip`, `*.gz`, `*.tar`, `*.7z`, `*.rar`, `*.jar`
- fonts and media: `*.woff`, `*.woff2`, `*.ttf`, `*.otf`, `*.mp3`, `*.mp4`, `*.mov`, `*.wav`
- `.DS_Store`

The list has no entry that another entry already covers. Like every exclusion, a folder name such as `build` also matches a file of that name. Before the patterns are used, the combined list from the defaults or `-x` and from `--extend-exclusions` is cleaned of duplicates, compared ignoring case and a trailing `/`, so `-x "*.json" --extend-exclusions "*.JSON, vendor, vendor/"` passes each pattern to git once.

**Status:** Done

#### FILT-8 Exclude files ignored by .gitignore

Files that the analyzed branch's `.gitignore` files ignore are excluded too, even though they were committed (for example a `node_modules` folder committed before the `.gitignore` that lists it, or removed in a later commit). The rules are git's own, applied by `git check-ignore`: `.gitignore` files in subfolders, `!` negations and folder patterns behave as in git, and the user's global ignore file (`core.excludesFile`) is not used. The `.gitignore` files are those of the analyzed branch as checked out, so a file is excluded for the whole date range if the branch ignores it now. Only files not already excluded by a pattern are checked, so nothing is excluded twice, and a folder is excluded as a whole when every file in it that changed in the date range is ignored. This applies whatever `-x` and `--extend-exclusions` give; `--no-gitignore` turns it off, and `-x "" --no-gitignore` excludes nothing at all. `--verbose` lists the paths excluded this way.

**Status:** Done

#### FILT-9 Times of day in the date range

`-s/--start` and `-e/--end` (FILT-1) also accept a 24-hour time after the date, separated by a space: `mm/dd/yyyy HH:MM` or `mm/dd/yyyy HH:MM:SS` (e.g. `-e "10/16/2029 17:00"`, quoted in the shell because of the space). The range then starts at the start time and ends at the end time, both included and in local time. Each value covers everything up to the end of its last stated unit: a start time begins at its first second, an end time `HH:MM` includes that whole minute (`17:00` includes a commit at `17:00:59`), and `HH:MM:SS` ends at exactly that second. A value without a time keeps its FILT-1 meaning, so a time may be given on one side only. The time applies to everything the range filters: commits and merges, and with `--github` pull requests and pushes (CLI-3); with `-a day` (OUT-7) the first and last days count only what happened within the times. Hours run from `00` to `23`; 12-hour times (`5pm`) and other separators (`T`) are rejected, and so is a start after the end on the same day (CLI-2). The `start_date` and `end_date` columns record the values as given, time included.

**Status:** Done

### 4. Output

#### OUT-1 CSV output

`-f csv` (the default) prints a header row followed by one row per contributor per repository, with fields `username, repository, start_date, end_date, commits, insertions, deletions, files, merges`. New fields are added at the end so existing column positions do not change. Values containing commas, quotes or line breaks are quoted. The header is printed even when there are no rows, and the output ends with a single newline. With `--github`, the columns `github_username, prs_opened, prs_merged, prs_closed_unmerged, prs_self_merged, git_email, github_email, pushes_to_default, web_commits, reviews_given, reviews_with_comments` are appended, and are in the header even when there are no rows (CLI-3).

**Status:** Done

#### OUT-2 JSON output

`-f json` prints a single JSON array of objects with the same fields, valid JSON even when several repositories are analyzed.

**Status:** Done

#### OUT-3 Markdown output

`-f markdown` prints a Markdown table with the same columns. Pipe characters in values are escaped so they do not split cells.

**Status:** Done

#### OUT-4 One combined result across repositories

When several repositories are analyzed, the results are printed once, after all repositories are processed, as a single CSV table, JSON array or Markdown table.

**Status:** Done

#### OUT-5 Verbose diagnostics

`-v/--verbose` prints debugging information (directories, the git commands run, contributors found) to standard error, so standard output stays machine-readable. With `--github`, it also prints how each author name was matched to a GitHub user, the ambiguous and unmatched names, and the number of `gh` API calls made for each repository (CLI-3).

**Status:** Done

#### OUT-6 Aggregated results

`-a/--aggregate developer` prints one row per developer, summed over every repository analyzed, instead of one row per contributor per repository. Its columns are `username, start_date, end_date, commits, insertions, deletions, files, merges, repositories`, where `repositories` is the number of repositories in which the developer has any activity in the date range (a non-zero count, git or GitHub, as for `-c`); there is no `repository` column. With `--github`, the columns `github_username, prs_opened, prs_merged, prs_closed_unmerged, prs_self_merged, git_email, github_email, pushes_to_default, web_commits, reviews_given, reviews_with_comments` follow. Rows are combined when they share a GitHub username (ignoring case), or, for rows without one, the same git `username` exactly; a developer matched to a GitHub user in one repository but not in another is reported as two rows. `username` is the git username of the developer's row with the most commits (ties alphabetical, as in STAT-11), `github_username` the first non-empty one among the developer's rows, and `git_email` and `github_email` list every distinct email of the combined rows, sorted alphabetically (ignoring case) and separated by `; `.

`-a/--aggregate repository` prints one row per repository, summed over its contributors. Its columns are `repository, start_date, end_date, commits, insertions, deletions, files, merges, contributors`, where `contributors` is the number of its contributors with any activity in the date range; with `--github`, `prs_opened, prs_merged, prs_closed_unmerged, prs_self_merged, pushes_to_default, web_commits, reviews_given, reviews_with_comments` follow. There are no `username`, `github_username`, `git_email` or `github_email` columns.

In both modes every count is the sum of the combined rows, so each total equals the sum of the rows printed without `--aggregate`. A GitHub count is empty (`null` in JSON) only when it is empty in every combined row (CLI-3). Aggregation is applied after `-u` and `-c`, so it combines only the rows those options keep. Rows are sorted by `username` (or `github_username`, for a developer with no git username) or by `repository`, ignoring case. The aggregated columns are printed in every output format, and in the CSV header even when there are no rows. Without `-a`, the output is unchanged.

**Status:** Done

#### OUT-7 Results by day

`-a/--aggregate day` prints one row per day on which anything was counted, summed over every contributor and repository analyzed, in date order. Its columns are `date, commits, insertions, deletions, files, merges, repositories, contributors`, where `date` is the day in `mm/dd/yyyy` format, `repositories` is the number of repositories with any activity that day and `contributors` the number of developers with any activity that day (a developer is identified as in OUT-6, so one person active in several repositories counts once, while one matched to a GitHub user in one repository but not in another counts twice). With `--github`, the columns `prs_opened, prs_merged, prs_closed_unmerged, prs_self_merged, pushes_to_default, web_commits, reviews_given, reviews_with_comments` follow. There are no `username`, `repository`, `start_date`, `end_date`, `github_username`, `git_email` or `github_email` columns.

Each event is counted on the day it happened, in local time, the same way FILT-1 limits the date range: a commit, merge or website commit on its commit date; a pull request as opened on the day it was created, as merged (and self-merged) on the day it was merged, and as closed without merging on the day it was closed; a push on the day it was pushed. So the day totals add up to the totals printed without `-a`. Days without any activity are left out. `-u` limits the counts to that contributor (as in CLI-3 with `--github`); `-c` changes nothing, since inactive contributors add nothing to a day. A GitHub count is empty (`null` in JSON) only when no repository with activity that day could be asked about (CLI-3). The columns are printed in the CSV header even when there are no rows.

**Status:** Done

#### OUT-8 Repository owner in the repository column

The `repository` column names each repository as `<owner>/<name>`: `<name>` as `git clone` names its folder (REPO-3), and `<owner>` the path segment before it in the URL, never its host or user name (`bloombar/gitlogstats` for `https://github.com/bloombar/gitlogstats.git` or `git@github.com:bloombar/gitlogstats.git`; `projects/myrepo` for the local path `/home/user/projects/myrepo`). A URL or path with no segment before the name (other than `.` or `..`) is labelled `<name>` alone. Two different repositories analyzed in one run never share a label: if they would (e.g. `https://github.com/alice/proj` and `https://gitlab.com/alice/proj`, or the same repository given as two different URLs), each of them is labelled with its URL as given instead, leaving out any user name and password (`https://user:token@host/...` is shown as `https://host/...`). Clashes are found among all the repositories analyzed, whichever rows `-u` and `-c` keep. Because every repository has its own label, `-a repository` gives each its own row, and the `repositories` counts of `-a developer` and `-a day` count each separately (OUT-6, OUT-7). The label is the same in every output format and with or without `--github`.

**Status:** Done

### 5. Command-Line Interface

#### CLI-1 Help and usage

`gitlogstats --help` lists every option with a short description.

**Status:** Done

#### CLI-2 Input validation

Invalid dates and times, and a start date (and time, FILT-9) after the end date, are rejected with a usage error and exit status 2 instead of a stack trace.

**Status:** Done

#### CLI-3 GitHub pull-request statistics

`--github` adds GitHub pull-request statistics (STAT-8 to STAT-12), contributor emails (STAT-13), pushes to the analyzed branch (STAT-14), website commits (STAT-15) and reviews given (STAT-16) for repositories hosted on github.com, appending the columns `github_username, prs_opened, prs_merged, prs_closed_unmerged, prs_self_merged, git_email, github_email, pushes_to_default, web_commits, reviews_given, reviews_with_comments` to every output format. Without `--github`, the output and behaviour are unchanged, GitHub is never contacted and the GitHub CLI (`gh`) is not needed. With `--github`, the GitHub API is called through `gh api`, so `gh` must be installed and signed in. This is checked before any repository is cloned; if it fails, nothing is printed to standard output, the tool exits with status 1, and one plain message on standard error says why and what to do — no stack trace:

- `gh` not found: `gitlogstats: --github needs the GitHub CLI (gh), which is not installed. Install it from https://cli.github.com and run 'gh auth login', or run without --github.`
- `gh` not signed in (`gh auth status` fails): `gitlogstats: --github needs the GitHub CLI (gh) to be signed in. Run 'gh auth login', or run without --github.`

The other options apply to pull requests as follows: `-s/-e` filter each count by its own timestamp, using the same inclusive local-time range as FILT-1; `-u` selects the combined row whose author names, emails or GitHub username match exactly (the username ignoring case); `-b` counts only pull requests whose base branch is that branch, and without `-b` every pull request counts; `-c` removes only rows with neither git, pull-request, push nor review activity; `-x` does not apply to pull requests or pushes (it limits which commits count as website commits, as it does for `commits`); `-b` also selects the branch whose pushes are counted. For a repository not on github.com, or when GitHub cannot be reached for one repository (no network, rate limit, private repository without access), the git statistics are still reported, the GitHub columns (including `github_email`, `pushes_to_default`, `web_commits`, `reviews_given` and `reviews_with_comments`) are empty (`null` in JSON) rather than zero while `git_email` is still filled in (STAT-13), and the reason is printed to standard error.

**Status:** Done

### 6. Packaging & Quality

#### PKG-1 Installable package

The tool installs with `pip install gitlogstats`, which provides a `gitlogstats` command. It can also be run as `python -m gitlogstats`.

**Status:** Done

#### PKG-2 Continuous integration and release

GitHub Actions builds the package on Python 3.9 and 3.11 for every pull request into `master` and every push to `master`. It publishes to PyPI only when a pull request is merged into `master` and the build of the merged code passes; pushes to other branches publish nothing. A merge whose version is already on PyPI (no version bump) skips the upload instead of failing.

**Status:** Done

#### PKG-3 Automated tests

Unit tests cover parsing and formatting, and integration tests build real git repositories to check the statistics across commit-message shapes, kinds of change, author names, date boundaries, exclusions and the command-line options. Run with `pytest`.

**Status:** Done

#### PKG-4 Run tests in CI

The CI workflow runs the Python test suite (`pytest`) on every pull request into `master` and every push to `master`, and on the merged code before a release; a failing test stops the release.

**Status:** Done

### 7. AI Agent Engagement

`aistats` is a second command, installed with `gitlogstats`, for courses in which students build their project with AI coding agents (Claude Code, GitHub Copilot agent mode in VS Code, OpenAI Codex CLI) and are graded on how well they supervise them. A hook in each student's repository saves a copy of every agent session's transcript under `ai/transcripts/`, and students commit and push it. `aistats` turns those transcripts into per-student counts in the same table shapes as `gitlogstats`, so the same scoring tools can use them. The counts measure activity, not the quality of supervision.

#### AI-1 Read saved transcripts from repositories

`aistats` clones the repositories given with `-r` or `-rf` into the `repos/` folder, reuses and updates earlier clones, and deletes them with `--clobber`, exactly as `gitlogstats` does (REPO-1, REPO-2, REPO-3, REPO-5, REPO-6). It then reads the saved transcripts from **every branch pushed to the remote** (`refs/remotes/origin/*`), not only the default branch; `-b BRANCH` restricts the reading to one branch, and a branch that is not on the remote is an error. Files are read with git itself, at any depth under `ai/transcripts/` (the hook saves them as `ai/transcripts/<git username>/<tool>/<session id>--<branch>.jsonl`), and no branch is checked out. Each transcript has a `.meta.json` beside it, which is authoritative: it gives the tool, the session id and the student's git identity (`git_user_name`, `git_user_email`), whatever the folder is called. A transcript without a readable meta file, or with an unknown tool, is skipped; a line that is not JSON is skipped; neither stops the run. With `-v`, `aistats` reports on standard error each repository and file read, each duplicate dropped (AI-7), each file skipped and why, and each file whose student folder does not match its meta file's git user name (for example a student who committed a teammate's file), which is credited to the user in its meta file. A repository that cannot be cloned or updated is reported on standard error, without any credentials in its URL, and the run goes on with the others and ends with exit status 1.

**Status:** Done

#### AI-2 Claude Code transcripts

Claude Code transcripts are JSONL records with a `type`, a `timestamp`, `isSidechain` (true for a subagent) and `isMeta`. A **human message** is a `user` record that is not a subagent's, not `isMeta`, holds no tool result, and whose text, after removing `<system-reminder>` spans, is not empty and does not start with `<task-notification>`, `<local-command-stdout>`, `<local-command-caveat>`, `[Request interrupted by user`, `This session is being continued from a previous conversation` or `Stop hook feedback:`. A slash command is one human message whose words are those of its `<command-args>`. A prompt typed while the agent was busy (an `attachment` record with `queued_command` and `commandMode` `prompt`, at the attachment's own time) is a human message too, but a queued `task-notification` is not. An **interruption** is a user record that is not `isMeta` and starts with `[Request interrupted by user`. A **rejection** is a tool result saying `The user doesn't want to proceed with this tool use`, or a `permissionDecision` of `reject` from a source starting with `user`; each tool call counts once whichever signal shows it. A **manual approval** is a `permissionDecision` of `accept` whose source starts with `user` and whose `reasonType` is not `rule` (`config` means the settings approved it automatically, and `reasonType` `rule` that a saved rule, such as an earlier "always allow", did; a refusal is likewise counted only when not by a rule). A **tool call** is each `tool_use` block of an assistant record, subagents included, counted once per tool call id; shell commands (AI-6) are those of the `Bash` tool.

**Status:** Done

#### AI-3 GitHub Copilot transcripts

GitHub Copilot agent mode in VS Code writes an event stream of records `{type, data, id, parentId, timestamp}`. A **human message** is a `user.message` whose `data.content` is not blank. A **tool call** is a `tool.execution_start`; shell commands (AI-6) are those of `run_in_terminal`, whose arguments may be an object or JSON text. The transcript does not say when a person stopped the agent, so an **interruption** is an inference: an `assistant.turn_start` whose turn never gets an `assistant.turn_end`, other than the last turn of the transcript, which may still have been running when it was saved. Rejections and manual approvals are not recorded, so they are 0.

**Status:** Done

#### AI-4 OpenAI Codex transcripts (experimental)

**Experimental:** this parser was written from the OpenAI Codex source (`codex-rs/protocol` and `codex-rs/rollout`), not from sample transcripts, and has not been checked against real sessions. A Codex rollout is JSONL of `{timestamp, type, payload}`. A **human message** is an `event_msg` of type `user_message`, or an `item_completed` event whose item is a user message; only when a file has neither are the model's `response_item` messages of role `user` read instead, leaving out injected context (`<environment_context>`, `<user_instructions>`, `<permissions instructions>`, `# AGENTS.md instructions`, `<user_shell_command>`); the two forms are never both counted. An **interruption** is a `turn_aborted` event with reason `interrupted`. A **tool call** is a `response_item` of type `function_call`, `custom_tool_call` or `local_shell_call`; shell commands (AI-6) are those of the shell functions (`shell`, `exec_command`, `shell_command`, `container.exec`) and of `local_shell_call`. Approval events are not saved, so rejections and manual approvals are 0. Records of an unknown shape are skipped.

**Status:** Done

#### AI-5 Engagement statistics

For each developer, `aistats` reports `sessions` (sessions with at least one human message in the date range), `active_days` (distinct local days with a human message), `human_messages`, `human_words` (whitespace-separated words in them), `interruptions` (times the human stopped the agent mid-turn), `rejections` (tool calls the human refused), `manual_approvals` (tool calls a human approved when asked), `tool_calls` (tool calls by the agents, subagents included) and `agent_breaches` (AI-6). Only events whose timestamp is in the `-s/--start` to `-e/--end` range count, with the same inclusive local-time meaning as FILT-1 and FILT-9 (timestamps are stored in UTC and converted to the local time zone, as `git log` does). A developer is the git user name in the meta files, matched exactly, across all tools and branches. Where a tool does not record a metric the count is 0, so the metrics are **not equally available** across tools, which makes comparing students who use different tools unfair:

| Tool | human messages | interruptions | rejections, manual approvals | tool calls | breaches |
| --- | --- | --- | --- | --- | --- |
| Claude Code | recorded | recorded | recorded | recorded | recorded |
| GitHub Copilot | recorded | inferred from unfinished turns | not recorded (0) | recorded | recorded |
| OpenAI Codex (experimental) | recorded | recorded | not recorded (0) | recorded | recorded |

Counts measure how much a student did, not how well. Messages can be padded and a long prompt is not a good one.

**Status:** Done

#### AI-6 Agent convention breaches

`agent_breaches` counts the shell commands the agents ran that break the course's git conventions, whether or not the command succeeded: `git push` with `--force`, `-f` (also in a cluster such as `-fu`), `--force-with-lease` or a `+` refspec; `git rebase`; any git command with `--no-verify`, and `git commit` with `-n` (also in a cluster such as `-an`, but not as the value of `-m`); `git config` that sets `core.hooksPath` (reading or unsetting it is not a breach), also `git -c core.hooksPath=...`; and `git push <remote> main` or `master` (also `HEAD:main` and `refs/heads/main`). A command is split into its simple commands at `&&`, `||`, `;`, `|`, `&` and line breaks outside quotes (using `shlex`), and each is checked on its own, after any `NAME=value` assignments, wrappers such as `sudo` or `env`, and a `bash -c "..."` script; text that only mentions git, such as `echo "git push -f"`, is not a breach. A command counts once however many of its parts break the conventions.

**Status:** Done

#### AI-7 One count per session

The same session is saved on every branch it is used on, one file per branch, so the same session id can appear in several files. `aistats` keeps one copy per tool and session id: the one with the latest `last_saved` in its meta file, and among those saved at the same time the one with the most records. The other copies are not read. A session's `branches` (in `-a session`) are all the branches its meta files list.

**Status:** Done

#### AI-8 The aistats command

`aistats` is a console command installed with `gitlogstats` (`aistats --help`). It takes `-r/--repository` or `-rf/--repofile` (one is required), `-s/-e` (defaults as for `gitlogstats`: a year ago to today), `-u USER` (a git user name or email, matched exactly), `-b BRANCH` (AI-1), `-f csv|json|markdown`, `-c` (leave out rows with no human messages; applied to each repository's rows before they are combined), `-a developer|session`, `-v` (AI-1) and `--clobber`. The default output has one row per developer per repository, with the columns `repository` (the owner/name label of OUT-8), `username`, `email` (the git emails of the developer's sessions, joined as in STAT-13), `github_username` (empty without `--github`; see AI-9), then the counts of AI-5 in the order `sessions, active_days, human_messages, human_words, interruptions, rejections, manual_approvals, tool_calls, agent_breaches`. A developer with transcripts but nothing in the date range has a row of zeros. `-a developer` gives one row per developer summed over the repositories, with the repository column replaced by `repositories` (the number of repositories with any count), as OUT-6 does; `active_days` counts a day once even when the developer worked in several repositories. `-a session` gives one row per session, for choosing which transcripts to read, with `repository, username, email, tool, session_id, branches, first_activity, last_activity` (times of the session's first and last records, as `mm/dd/yyyy HH:MM:SS` local time, whatever the date range) and the counts except `sessions`. The output has the columns that `docs/examples/score-developers.ipynb` needs (`username`, `github_username`, `repository`).

**Status:** Done

#### AI-9 Matching students to GitHub users

With `-g/--github` (AI-11), `aistats` fills `github_username` with each developer's GitHub login. The identities matched are the git user names and emails in the transcripts' meta files and the commit authors (name and email) of every branch of the clone; the candidates are the repository's pull-request authors, reviewers and contributors, as for `gitlogstats` (STAT-11), leaving out bots (logins ending in `[bot]`) and deleted accounts (`ghost`), which are never students. The course requires students to set `git config user.name` to their GitHub username, so the first tier is: **the name equals a candidate login, ignoring case** (tier `git_user_name`). A name not matched that way goes through the tiers of STAT-11 (email, including the account GitHub links to one commit with that email; username; display name), with the same rules for ambiguity; only names that need it cost a commit lookup. Several git user names matched to the same login are one developer: their rows in a repository are combined, with the username that has the most human messages (ties alphabetical, ignoring case), the emails joined and the counts summed (days counted once). A name matched to no GitHub user keeps its own row with an empty `github_username`. With `-v`, each match (with its tier), each ambiguous name and each unmatched name is listed on standard error, and the number of GitHub API calls. Without `--github`, `github_username` stays empty and GitHub is never contacted.

**Status:** Done

#### AI-10 Pull requests without a transcript, or left to the agent

With `--github`, the default and `-a developer` outputs gain three columns after all others: `prs_opened`, `prs_without_transcript` and `unsupervised_prs`. They count the pull requests a student authored whose creation time (`created_at`) is in the `-s/-e` range (inclusive local time, FILT-1 and FILT-9), in any state, and, with `-b BRANCH`, only those whose base branch is that branch, as `gitlogstats -b` does (CLI-3). A pull request is **covered** by a session when the session belongs to the same student (its meta file's git user name is matched to the pull request author's login, AI-9, ignoring case) and the pull request's head branch name is in the session's `branches` (AI-7, from its meta files). `prs_without_transcript` is the number of the student's pull requests no session covers, including one whose head branch is unknown (its fork was deleted). `unsupervised_prs` is the number of covered pull requests whose covering sessions hold, together, fewer human messages (AI-2 to AI-4) than `--min-messages` (default 2, a whole number of at least 1): the agent was given one prompt and left alone. Those human messages are counted over the **whole** sessions, not only the date range, because a session that covers a pull request may have started before the range. All three are non-negative integers; `prs_without_transcript + unsupervised_prs <= prs_opened`. Rules:

- The match is by branch name only. A branch deleted after the pull request still matches, since the meta files keep its name. A pull request from a fork has a head branch in the fork, so it matches a session saved on a branch of the same name in the base repository (for example a fork's `main`); this is a known limitation.
- One session can cover several pull requests, and a pull request can be covered by several sessions.
- A pull request opened by a bot, a deleted account (`ghost`) or a login matched to no git identity of the repository (AI-9) is ignored, and listed with `-v`.
- A student matched through the commit authors who opened pull requests in the range but saved no transcript (none read, after `-b`) gets a row of their own, named by their login, with every AI-5 count 0, `email` empty and `prs_without_transcript` equal to `prs_opened`.
- `-a session` gains one column, `pull_requests`: the numbers of the pull requests in the range that the session covers, as `#3; #7`, or empty.
- `-a developer` sums the three columns over the repositories, and with `--github` a developer is their GitHub user, ignoring case, so rows of different git user names in different repositories are combined (as OUT-6 does for `gitlogstats`).

**Status:** Done

#### AI-11 The --github option of aistats

`aistats -g/--github` uses the GitHub CLI (`gh`) like `gitlogstats --github` (CLI-3): it checks that `gh` is installed and signed in before anything is cloned, and otherwise exits with status 1 and one message on standard error (`aistats: --github needs the GitHub CLI (gh), which is not installed. ...` or `aistats: --github needs the GitHub CLI (gh) to be signed in. ...`). For a repository not on github.com, or when GitHub cannot be read for it (rate limit, network, no access), `aistats: no GitHub statistics for <URL>: <reason>` is printed on standard error, the run goes on, and that repository's `github_username`, `prs_opened`, `prs_without_transcript`, `unsupervised_prs` and `pull_requests` are empty (`null` in JSON) and its git user names are not combined. The other options apply as follows: `-u` selects the sessions whose git user name or email is the value, exactly, or whose matched GitHub login is the value, ignoring case, and the row of a student with no transcript when the value is their login, ignoring case; the pull request columns of a selected student are still checked against all of their sessions. `-c` keeps the rows with a human message or a pull request opened, so a student with pull requests but no transcript is kept; in `-a session` it keeps sessions with a human message, as before. `--min-messages` is AI-10's threshold; without `--github` it has no effect. Without `--github`, the output is the same as before, byte for byte.

**Status:** Done

### 8. Future Work

- **Author-date filtering** — offer filtering by author date, so rebased or cherry-picked work is credited to when it was written rather than when it was last committed.
- **Contributor aliases** — let users merge several names or emails into one contributor from the command line, for repositories without a `.mailmap`.
- **Private repositories** — document and support authenticated cloning of private repositories (e.g. via a token or SSH agent).
- **Parallel processing** — clone and analyze many repositories concurrently to speed up large batches.
- **Per-file breakdown** — optionally report each contributor's changes per file or directory.
- **Output to file** — write results to a file (e.g. `-o report.csv`) instead of only standard output.
- **GitHub without the gh CLI** — let `--github` call the GitHub API directly with a `GITHUB_TOKEN`, for users who cannot install `gh`.
- **GitHub Enterprise hosts** — extend `--github` to repositories on GitHub Enterprise Server, via `gh api --hostname` or a configurable API URL.
- **Pull-request reviews and mergers** — report who reviewed and who merged each pull request, in addition to who opened it.
- **GitHub-only mode** — report pull-request statistics without computing git statistics, for faster runs over large batches.
