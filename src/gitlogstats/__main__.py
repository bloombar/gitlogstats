import os
import subprocess
import argparse
import datetime
import sys
import urllib.parse
from . import GitLogsParser
from . import aggregate
from .clones import clone_dir_for, remove_clones
from .dates import range_end, range_start
from .git_logs_parser import FIELDNAMES
from .github import (
    ACTIVITY_FIELDNAMES,
    EMAIL_FIELDNAMES,
    GITHUB_FIELDNAMES,
    REVIEW_FIELDNAMES,
    GitHubUnavailable,
    check_gh,
)
from .github_stats import github_day_rows, github_rows

# FILT-7: files excluded unless -x gives another list. No entry is covered by
# another (*.json already covers package.json, *.lock covers Pipfile.lock).
DEFAULT_EXCLUSIONS = [
    # package and lock files
    "*.json",
    "*.lock",
    "Pipfile",
    "requirements.txt",
    "pnpm-lock.yaml",
    "go.sum",
    # dependency and build folders
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    # minified and generated web files
    "*.min.js",
    "*.min.css",
    "*.map",
    # images
    "*.jpg",
    "*.jpeg",
    "*.png",
    "*.gif",
    "*.svg",
    "*.webp",
    "*.ico",
    "*.bmp",
    "*.tiff",
    # documents, data and archives
    "*.pdf",
    "*.csv",
    "*.zip",
    "*.gz",
    "*.tar",
    "*.7z",
    "*.rar",
    "*.jar",
    # fonts and media
    "*.woff",
    "*.woff2",
    "*.ttf",
    "*.otf",
    "*.mp3",
    "*.mp4",
    "*.mov",
    "*.wav",
    # operating system files
    ".DS_Store",
]


def split_exclusions(*lists):
    """
    Turn comma-separated exclusion lists into one list without duplicates
    (FILT-7). Matching ignores case and a trailing '/' means the same folder,
    so items differing only in those count as duplicates; the first is kept.
    @param lists: comma-separated strings, e.g. the -x and --extend-exclusions values
    @returns: the items in order, stripped of surrounding spaces, empty items dropped
    """
    items = {}
    for text in lists:
        for item in text.split(","):
            item = item.strip()
            key = item.rstrip("/").casefold()
            if key and key not in items:
                items[key] = item
    return list(items.values())


def valid_date(value):
    """
    Check that a command-line date is in mm/dd/yyyy format, optionally
    followed by a 24-hour time, HH:MM or HH:MM:SS (FILT-9).
    @param value: the date as typed by the user
    @returns: the same date string, if valid
    """
    try:
        range_start(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid date '{value}': use mm/dd/yyyy format, optionally followed "
            "by a 24-hour time, e.g. '10/16/2029 17:00'"
        )
    return value


def default_branch():
    """
    Find the default branch of the repository in the current directory, as recorded by git clone.
    @returns: the branch name, e.g. 'main', or None if it cannot be determined
    """
    result = subprocess.run(
        ["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip().split("/", 1)[-1]  # 'origin/main' -> 'main'


def url_without_credentials(url):
    """
    OUT-8: a repository URL safe to print: any user name and password
    (https://user:token@host/...) are left out.
    @param url: the repository as given on the command line
    @returns: the URL without its user information, otherwise unchanged
    """
    if "://" not in url:
        return url  # a local path, or user@host:path, which holds no secret
    parts = urllib.parse.urlsplit(url)
    if "@" not in parts.netloc:
        return url
    return urllib.parse.urlunsplit(
        parts._replace(netloc=parts.netloc.rpartition("@")[2])
    )


def distinct_labels(analyzed):
    """
    OUT-8: make sure two different repositories never share a repository
    label. Clashes are found from every repository analyzed, whatever rows -u
    and -c leave, and the rows of clashing repositories are relabelled with
    their URL as given (without credentials). One repository listed twice is
    still one repository (the same clone), so it keeps its label.
    @param analyzed: a list of (URL, clone directory, label, rows), one per
        repository analyzed; the rows are changed in place
    """
    clones_by_label = {}
    for _url, repo_dir, label, _rows in analyzed:
        clones_by_label.setdefault(label, set()).add(repo_dir)
    for url, _repo_dir, label, rows in analyzed:
        if len(clones_by_label[label]) > 1:
            for row in rows:
                row["repository"] = url_without_credentials(url)


def main():
    """
    Generate results using the GitLogsParser with command-line arguments.
    """
    # use default dates
    today = datetime.date.today()
    str_today = today.strftime("%m/%d/%Y")  # the date today in standard US format
    last_year = datetime.datetime.now() - datetime.timedelta(
        days=365
    )  # the the date one year ago from today
    str_last_year = last_year.strftime("%m/%d/%Y")

    # get the command-line arguments
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "-r",
        "--repository",
        help="the public URL of the repository whose logs to parse",
    )
    group.add_argument(
        "-rf",
        "--repofile",
        help="the path to simple text file with a list of repository URLs to parse",
    )
    parser.add_argument(
        "-u",
        "--user",
        help="The git username (or email address) to report.  Default is all contributing users",
        default=None,
    )
    parser.add_argument(
        "-s",
        "--start",
        help="Start date in mm/dd/yyyy format, optionally with a 24-hour time, "
        'e.g. "09/01/2029 09:00". Without a time, the day starts at midnight',
        default=str_last_year,
        type=valid_date,
    )  # default to one year ago
    parser.add_argument(
        "-e",
        "--end",
        help="End date in mm/dd/yyyy format, optionally with a 24-hour time, "
        'e.g. "10/16/2029 17:00", which is included. Without a time, the whole '
        "day is included",
        default=str_today,
        type=valid_date,
    )  # default to today
    parser.add_argument(
        "-x",
        "--exclusions",
        help="A comma-separated list of files, patterns or directories to exclude, "
        'ignoring case, e.g. --exclusions "foo.zip, *.jpg, vendor". Replaces the '
        'default list; use "" for no patterns (and --no-gitignore to exclude '
        "nothing at all)",
        default=",".join(DEFAULT_EXCLUSIONS),
    )
    parser.add_argument(
        "--extend-exclusions",
        help="A comma-separated list of files, patterns or directories to exclude "
        "in addition to the default list (or to the list given with -x), e.g. "
        '--extend-exclusions "*.md, docs"',
        metavar="EXCLUSIONS",
        default="",
    )
    parser.add_argument(
        "--no-gitignore",
        help="Count files that the repository's .gitignore ignores; by default "
        "they are excluded",
        action="store_true",
    )
    parser.add_argument(
        "-f",
        "--format",
        help="The format in which to output the results",
        default="csv",
        choices=["csv", "json", "markdown"],
    )
    parser.add_argument(
        "-b",
        "--branch",
        help="The branch to parse, if not the default branch",
        default=None,
    )
    parser.add_argument(
        "-v",
        "--verbose",
        help="Whether to output debugging info",
        default=False,
        action="store_true",
    )
    parser.add_argument(
        "-c",
        "--clean",
        help="Remove contributors without any contribuition",
        default=False,
        action="store_true",
    )
    parser.add_argument(
        "-a",
        "--aggregate",
        help="Combine the results into one row per developer, summed over all "
        "repositories, one row per repository, summed over its contributors, "
        "or one row per day with activity, summed over everyone",
        default=None,
        choices=aggregate.MODES,
    )
    parser.add_argument(
        "--github",
        help="Also report GitHub pull requests opened, merged, closed and "
        "self-merged per contributor, with their git and GitHub emails, their "
        "pushes to the analyzed branch and their commits made on the GitHub "
        "website, and match GitHub users to git authors. "
        "Needs the GitHub CLI (gh), signed in",
        default=False,
        action="store_true",
    )
    # STAT-16: with --github, also the reviews each person gave on other
    # people's pull requests; not yet in --help
    parser.add_argument(
        "--reviews",
        help=argparse.SUPPRESS,
        default=False,
        action="store_true",
    )
    parser.add_argument(
        "--clobber",
        help="Delete the repository clones this run used from the repos/ "
        "directory after printing the results (default: keep them for faster "
        "later runs)",
        default=False,
        action="store_true",
    )
    args = parser.parse_args()

    if range_start(args.start) > range_end(args.end):
        parser.error("the start date must not be after the end date")

    if args.reviews and not args.github:
        parser.error("--reviews needs --github")

    # -x replaces the defaults, --extend-exclusions adds to whatever -x left
    args.exclusions = split_exclusions(args.exclusions, args.extend_exclusions)

    # CLI-3: check the GitHub CLI before anything is created or cloned
    if args.github:
        try:
            check_gh()
        except GitHubUnavailable as exc:
            print(exc, file=sys.stderr)
            sys.exit(1)

    # deal with repofile, if specified
    repository_urls = [args.repository]
    if args.repofile:
        with open(args.repofile, "r", encoding="utf8") as f:
            repository_urls = GitLogsParser.read_repository_urls(f.read())

    start_dir = os.getcwd()  # REPO-5: where the command was started from
    # navigate into the directory where repos will be stored
    repos_dir = os.path.join(
        os.getcwd(), "repos"
    )  # where we will clone the repos we will parse
    # make the directory where we will store the repos, if not present
    if not os.path.exists(repos_dir):
        os.makedirs(repos_dir)

    # loop through each git repository url, accumulating all results
    all_results = []
    last_parser = None
    used_clones = []  # REPO-5: the clone directories this run cloned or pulled
    analyzed = []  # OUT-8: (URL, clone directory, label, rows) of each repository
    for repo_url in repository_urls:
        os.chdir(repos_dir)  # start from the parent directory of all repos

        # the humanish repo name from the URL, and the folder of its clone,
        # which differs from the name only when another repository has it
        repo_name = GitLogsParser.repo_name_from_url(repo_url)
        repo_dir, cloned = clone_dir_for(repos_dir, repo_name, repo_url)
        # clone the repo into the repo_dir, or update a previous clone
        if not cloned:
            # has not yet been cloned... do a clone
            subprocess.run(
                ["git", "clone", repo_url, repo_dir], capture_output=True, check=True
            )  # clone the code from github
            os.chdir(repo_dir)  # navigate into this repository's directory
            if args.branch:
                subprocess.run(
                    ["git", "checkout", args.branch], capture_output=True, check=True
                )
        else:
            # has previously been cloned... switch to the requested branch (or
            # back to the default branch, in case an earlier run used -b), then pull
            os.chdir(repo_dir)  # navigate into this repository's directory
            branch = args.branch or default_branch()
            if branch:
                subprocess.run(
                    ["git", "checkout", branch], capture_output=True, check=True
                )
            subprocess.run(
                ["git", "pull"], capture_output=True, check=True
            )  # get the latest code from github

        used_clones.append(repo_dir)

        # with --github, -u and -c are applied after GitHub users are combined
        last_parser = GitLogsParser(
            repo=repo_dir,
            name=GitLogsParser.repo_label_from_url(repo_url),  # OUT-8
            start=args.start,
            end=args.end,
            username=None if args.github else args.user,
            exclusions=args.exclusions,
            verbose=args.verbose,
            clean=False if args.github else args.clean,
            gitignore=not args.no_gitignore,  # FILT-8
        )
        if args.aggregate == aggregate.DAY:
            # OUT-7: rows for single days, each with its date
            if args.github:
                rows = github_day_rows(
                    last_parser, repo_url, last_parser.get_identities(), args
                )
            else:
                rows = last_parser.day_rows()
            # an idle contributor adds nothing to a day; keep memory small
            rows = [row for row in rows if aggregate.is_active(row)]
        else:
            rows = last_parser.parse()
            if args.github:
                rows = github_rows(
                    last_parser, rows, repo_url, last_parser.get_identities(), args
                )
        all_results.extend(rows)  # collect across repos
        analyzed.append((repo_url, repo_dir, last_parser.repository_name(), rows))

    distinct_labels(analyzed)

    # emit a single table (or JSON array) covering all repositories
    if last_parser is not None:
        # an empty CSV table still gets the columns it would have had
        if args.aggregate:
            # OUT-6, OUT-7: one row per developer, repository or day
            all_results = aggregate.aggregate(
                all_results, args.aggregate, args.github, args.reviews
            )
            fieldnames = aggregate.fieldnames(args.aggregate, args.github, args.reviews)
        elif args.github:
            fieldnames = (
                FIELDNAMES + GITHUB_FIELDNAMES + EMAIL_FIELDNAMES + ACTIVITY_FIELDNAMES
            )
            if args.reviews:
                fieldnames = fieldnames + REVIEW_FIELDNAMES  # STAT-16
        else:
            fieldnames = None
        output = last_parser.format_results(all_results, args.format, fieldnames)
        # end with exactly one newline: CSV and Markdown output already has one
        print(output, end="" if output.endswith("\n") else "\n")

    # REPO-5: only now that the results are out, delete the clones. Leave the
    # clone we were last inside first, so the deletion never depends on it.
    if args.clobber:
        sys.stdout.flush()
        os.chdir(start_dir)
        remove_clones(repos_dir, used_clones, args.verbose)


# if this script is being run directly...
if __name__ == "__main__":
    main()
