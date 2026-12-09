"""AI-8: the aistats command, which reports how engaged each developer was in
supervising AI coding agents, from the transcripts saved in their repositories.
"""

import argparse
import datetime
import os
import subprocess
import sys

from . import GitLogsParser
from . import ai_stats
from .__main__ import distinct_labels, url_without_credentials, valid_date
from .clones import clone_or_fetch, remove_clones
from .dates import range_end, range_start
from .transcripts import BranchNotFound, load_sessions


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


def rows_for_repository(sessions, label, args):
    """
    AI-5, AI-8: the rows of one repository.
    @param sessions: the transcripts.Session list of the repository
    @param label: the repository label (OUT-8)
    @param args: the parsed command-line arguments
    @returns: the rows, after -u and -c
    """
    if args.user is not None:
        sessions = [s for s in sessions if args.user in (s.username, s.email)]
    start, end = range_start(args.start), range_end(args.end)
    if args.aggregate == ai_stats.SESSION:
        rows = ai_stats.session_rows(label, sessions, start, end)
    else:
        rows = ai_stats.developer_rows(label, sessions, start, end)
    return ai_stats.clean(rows) if args.clean else rows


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
        analyzed.append(
            (repo_url, repo_dir, label, rows_for_repository(sessions, label, args))
        )

    distinct_labels(analyzed)
    rows = [row for _url, _dir, _label, repo_rows in analyzed for row in repo_rows]
    fieldnames = ai_stats.SESSION_FIELDNAMES
    if args.aggregate == ai_stats.DEVELOPER:
        rows = ai_stats.aggregate_developers(rows)
        fieldnames = ai_stats.DEVELOPER_FIELDNAMES
    elif args.aggregate is None:
        fieldnames = ai_stats.FIELDNAMES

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
