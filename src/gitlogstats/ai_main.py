"""AI-8: the aistats command, which reports how engaged each developer was in
supervising AI coding agents, from the transcripts saved in their repositories.
"""

import argparse
import datetime
import os
import subprocess
import sys

from . import GitLogsParser
from . import ai_github, ai_stats
from .__main__ import distinct_labels, url_without_credentials, valid_date
from .clones import clone_or_fetch, remove_clones
from .dates import range_end, range_start
from .github import GitHubError, GitHubUnavailable, check_gh, github_repo_from_url
from .transcripts import BranchNotFound, load_sessions


def at_least_one(text):
    """
    AI-10: read --min-messages.
    @param text: the value given
    @returns: the number
    @raises argparse.ArgumentTypeError: if it is not a whole number of at least 1
    """
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(
            f"must be a whole number of at least 1: {text!r}"
        )
    return value


def build_parser():
    """
    @returns: the argument parser of the aistats command
    """
    today = datetime.date.today()
    str_today = today.strftime("%m/%d/%Y")
    str_last_year = (datetime.datetime.now() - datetime.timedelta(days=365)).strftime(
        "%m/%d/%Y"
    )

    parser = argparse.ArgumentParser(
        prog="aistats",
        description="Report each developer's engagement with AI coding agents "
        "(Claude Code, GitHub Copilot, OpenAI Codex) from the session "
        "transcripts saved under ai/transcripts in their repositories.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "-r",
        "--repository",
        help="the public URL of the repository whose transcripts to read",
    )
    group.add_argument(
        "-rf",
        "--repofile",
        help="the path to simple text file with a list of repository URLs to read",
    )
    parser.add_argument(
        "-u",
        "--user",
        help="The git username (or email address) to report, exactly as "
        "recorded with the transcripts. Default is all users",
        default=None,
    )
    parser.add_argument(
        "-s",
        "--start",
        help="Start date in mm/dd/yyyy format, optionally with a 24-hour time, "
        'e.g. "09/01/2029 09:00". Without a time, the day starts at midnight',
        default=str_last_year,
        type=valid_date,
    )
    parser.add_argument(
        "-e",
        "--end",
        help="End date in mm/dd/yyyy format, optionally with a 24-hour time, "
        'e.g. "10/16/2029 17:00", which is included. Without a time, the whole '
        "day is included",
        default=str_today,
        type=valid_date,
    )
    parser.add_argument(
        "-b",
        "--branch",
        help="Read the transcripts of this branch only, instead of every branch "
        "pushed to the remote",
        default=None,
    )
    parser.add_argument(
        "-f",
        "--format",
        help="The format in which to output the results",
        default="csv",
        choices=["csv", "json", "markdown"],
    )
    parser.add_argument(
        "-c",
        "--clean",
        help="Remove rows without any human message",
        default=False,
        action="store_true",
    )
    parser.add_argument(
        "-a",
        "--aggregate",
        help="developer: one row per developer, summed over all repositories; "
        "session: one row per session, to choose which transcripts to read",
        default=None,
        choices=ai_stats.MODES,
    )
    parser.add_argument(
        "-g",
        "--github",
        help="Also match each developer to their GitHub user and report, per "
        "developer, the pull requests they opened in the date range, how many "
        "of them no saved session covers (no session saved on the pull "
        "request's head branch) and how many only had sessions with fewer "
        "than --min-messages human messages. Needs the GitHub CLI (gh), "
        "signed in",
        default=False,
        action="store_true",
    )
    parser.add_argument(
        "--min-messages",
        help="With --github: a pull request whose covering sessions hold "
        "fewer human messages than this, in all, is unsupervised (default 2)",
        default=2,
        type=at_least_one,
    )
    parser.add_argument(
        "-v",
        "--verbose",
        help="Output debugging info: the files read, duplicates dropped and "
        "files skipped, on standard error",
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
    return parser


def selected(session, user, github):
    """
    AI-8, AI-11: whether -u selects a session: its git user name or email,
    exactly, or (with --github) the GitHub user it is matched to, ignoring case.
    @param session: a transcripts.Session
    @param user: the -u value
    @param github: an ai_github.GitHubData, or None
    """
    if user in (session.username, session.email):
        return True
    login = github.login(session.username) if github else None
    return login is not None and login.casefold() == user.casefold()


def rows_for_repository(sessions, label, args, github=None, log=lambda m: None):
    """
    AI-5, AI-8, AI-10, AI-11: the rows of one repository.
    @param sessions: the transcripts.Session list of the repository
    @param label: the repository label (OUT-8)
    @param args: the parsed command-line arguments
    @param github: with --github, the repository's ai_github.GitHubData, or
        None if GitHub could not be read for it (the columns are then None)
    @param log: a function that reports a diagnostic message (-v)
    @returns: the rows, after -u and -c
    """
    chosen = sessions
    if args.user is not None:
        chosen = [s for s in sessions if selected(s, args.user, github)]
    start, end = range_start(args.start), range_end(args.end)
    session_mode = args.aggregate == ai_stats.SESSION
    if session_mode:
        rows = ai_stats.session_rows(label, chosen, start, end)
    else:
        rows = ai_stats.developer_rows(label, chosen, start, end)
    if args.github and github is None:
        rows = ai_github.unavailable(rows, session_mode)
    elif session_mode and github is not None:
        rows = ai_github.session_rows(rows, sessions, github, args, log)
    elif github is not None:
        rows = ai_github.developer_rows(label, rows, sessions, github, args, log)
    return ai_stats.clean(rows) if args.clean else rows


def read_github(repo_url, repo_dir, sessions, log):
    """
    AI-11: read GitHub for one repository, or say on standard error why it
    cannot be read (CLI-3).
    @param repo_url: the repository URL, without credentials
    @param repo_dir: the clone
    @param sessions: the repository's sessions
    @param log: a function that reports a diagnostic message (-v)
    @returns: an ai_github.GitHubData, or None
    """
    try:
        github_repo = github_repo_from_url(repo_url)
        if github_repo is None:
            raise GitHubError("not a github.com repository")
        return ai_github.fetch(repo_dir, sessions, github_repo, log)
    except GitHubError as exc:
        print(f"aistats: no GitHub statistics for {repo_url}: {exc}", file=sys.stderr)
        return None


def main(argv=None):
    """
    Read the saved AI agent transcripts of the given repositories and print
    the engagement statistics.
    @param argv: the command-line arguments; default sys.argv[1:]
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    if range_start(args.start) > range_end(args.end):
        parser.error("the start date must not be after the end date")

    def log(message):
        if args.verbose:
            print(f"aistats: {message}", file=sys.stderr)

    # AI-11, CLI-3: check the GitHub CLI before anything is cloned
    if args.github:
        try:
            check_gh()
        except GitHubUnavailable as exc:
            print(str(exc).replace("gitlogstats:", "aistats:", 1), file=sys.stderr)
            sys.exit(1)

    repository_urls = [args.repository]
    if args.repofile:
        with open(args.repofile, "r", encoding="utf8") as f:
            repository_urls = GitLogsParser.read_repository_urls(f.read())

    repos_dir = os.path.join(os.getcwd(), "repos")  # REPO-3
    os.makedirs(repos_dir, exist_ok=True)

    used_clones = []
    analyzed = []  # OUT-8: (URL, clone directory, label, rows) of each repository
    failed = False
    for repo_url in repository_urls:
        safe_url = url_without_credentials(repo_url)
        try:
            repo_dir = clone_or_fetch(
                repos_dir, repo_url, GitLogsParser.repo_name_from_url(repo_url)
            )
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr.decode("utf-8", "replace").strip() if exc.stderr else ""
            print(
                f"aistats: could not clone or update {safe_url}: "
                f"{detail.replace(repo_url, safe_url)}",
                file=sys.stderr,
            )
            failed = True
            continue
        used_clones.append(repo_dir)
        label = GitLogsParser.repo_label_from_url(repo_url)  # OUT-8
        log(f"reading {label} ({repo_dir})")
        try:
            sessions = load_sessions(repo_dir, args.branch, log)
        except BranchNotFound:
            print(
                f"aistats: {safe_url} has no branch '{args.branch}' on its remote",
                file=sys.stderr,
            )
            failed = True
            continue
        github = None
        if args.github:
            github = read_github(safe_url, repo_dir, sessions, log)
        rows = rows_for_repository(sessions, label, args, github, log)
        analyzed.append((repo_url, repo_dir, label, rows))

    distinct_labels(analyzed)
    rows = [row for _url, _dir, _label, repo_rows in analyzed for row in repo_rows]
    if args.aggregate == ai_stats.DEVELOPER:
        rows = ai_stats.aggregate_developers(rows, args.github)
    fieldnames = ai_stats.fieldnames(args.aggregate, args.github)

    formatter = GitLogsParser(
        repo=None, start=args.start, end=args.end, username=None, verbose=args.verbose
    )
    output = formatter.format_results(ai_stats.public(rows), args.format, fieldnames)
    print(output, end="" if output.endswith("\n") else "\n")

    if args.clobber:
        sys.stdout.flush()
        remove_clones(repos_dir, used_clones, args.verbose)
    if failed:
        sys.exit(1)
