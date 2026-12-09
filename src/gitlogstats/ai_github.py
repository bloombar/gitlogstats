"""AI-9 to AI-11: aistats --github, which matches students to their GitHub
users and checks which of their pull requests have an agent transcript.

``fetch`` reads GitHub (through the ``gh`` wrappers of github.py) and the
clone's commit authors; everything else is pure logic over the sessions and
rows of ai_stats. A pull request is covered by a session of the same student
whose meta files list the pull request's head branch.
"""

import subprocess

from .ai_stats import METRICS, PR_FIELDNAMES, SESSION_PR_FIELD
from .github import (
    GHOST_LOGIN,
    GitHubError,
    _range_test,
    commit_login,
    fetch_pull_requests,
)
from .github_stats import candidate_profiles, report_matches
from .identity import join_emails, match_identities
from .transcript_parsers import HUMAN

# AI-9: the strongest matching tier, tried before those of STAT-11
TIER_GIT_USER_NAME = "git_user_name"

RECORD_SEP = "\x1e"
FIELD_SEP = "\x1f"


class GitHubData:
    """
    What GitHub says about one repository, for aistats.
    @ivar prs: the list from fetch_pull_requests
    @ivar matches: {identity name: (login, tier)}
    """

    def __init__(self, prs, matches):
        self.prs = prs
        self.matches = matches

    def login(self, name):
        """
        @param name: a git user name
        @returns: the GitHub login it is matched to, or None
        """
        found = self.matches.get(name)
        return found[0] if found else None

    def students(self):
        """
        @returns: {casefolded login: login} of every matched GitHub user
        """
        return {login.casefold(): login for login, _tier in self.matches.values()}


def is_bot(login):
    """
    @param login: a GitHub login
    @returns: whether it is an app's account (GraphQL logins get "[bot]")
    """
    return login.endswith("[bot]")


def commit_identities(repo_dir):
    """
    AI-9: every commit author on every branch of a clone, so a student who
    saved no transcript can still be recognised.
    @param repo_dir: a clone
    @returns: {author name: {email: hash of one commit with that identity}}
    """
    out = subprocess.run(
        [
            "git",
            "-C",
            repo_dir,
            "log",
            "--all",
            f"--format={RECORD_SEP}%H{FIELD_SEP}%aN{FIELD_SEP}%aE",
        ],
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8", "replace")
    identities = {}
    for record in out.split(RECORD_SEP)[1:]:
        sha, name, email = record.strip("\n").split(FIELD_SEP)
        if name.strip():
            identities.setdefault(name.strip(), {}).setdefault(email, sha)
    return identities


def student_identities(sessions, commits):
    """
    AI-9: the identities to match: the git user names and emails of the
    transcripts, and the commit authors of the clone.
    @param sessions: transcripts.Session list
    @param commits: the result of commit_identities
    @returns: {name: {email: commit hash, or None if no commit has it}}
    """
    identities = {name: dict(emails) for name, emails in commits.items()}
    for session in sessions:
        emails = identities.setdefault(session.username, {})
        if session.email:
            emails.setdefault(session.email, None)
    return identities


def match_students(identities, candidates, linked_emails):
    """
    AI-9: decide which GitHub user each identity is. A name equal to a
    candidate login, ignoring case, is that user (the course asks students to
    set git user.name to their GitHub username); the other names go through
    the tiers of STAT-11.
    @param identities: {name: emails}
    @param candidates: {login: {"name", "email"}} with no bot or ghost
    @param linked_emails: {email: login or None}
    @returns: (matches {name: (login, tier)}, ambiguous {name: [tiers]})
    """
    logins = {login.casefold(): login for login in candidates}
    matches, rest = {}, {}
    for name, emails in identities.items():
        login = logins.get(name.casefold())
        if login:
            matches[name] = (login, TIER_GIT_USER_NAME)
        else:
            rest[name] = set(emails)
    found, ambiguous = match_identities(rest, candidates, linked_emails)
    matches.update(found)
    return matches, ambiguous


def fetch(repo_dir, sessions, github_repo, log):
    """
    AI-9: read a repository's pull requests and match its students to
    GitHub users.
    @param repo_dir: the clone
    @param sessions: the transcripts.Session list of the repository
    @param github_repo: "owner/repo"
    @param log: a function that reports a diagnostic message (-v)
    @returns: a GitHubData
    @raises GitHubError: if GitHub cannot be read for this repository
    """
    prs = fetch_pull_requests(github_repo, extended=True)
    profiles, api_calls = candidate_profiles(github_repo, prs)
    api_calls += 2  # the pull request and contributor lists
    # a deleted account or an app is never a student
    candidates = {
        login: profile
        for login, profile in profiles.items()
        if login != GHOST_LOGIN and not is_bot(login)
    }
    identities = student_identities(sessions, commit_identities(repo_dir))
    logins = {login.casefold() for login in candidates}
    # one commit per email shows which account GitHub links that email to;
    # not needed for names that are a login already
    linked_emails = {}
    for name, emails in sorted(identities.items()):
        if name.casefold() in logins:
            continue
        for email, sha in sorted(emails.items()):
            if sha and email not in linked_emails:
                api_calls += 1
                linked_emails[email] = commit_login(github_repo, sha)
    matches, ambiguous = match_students(identities, candidates, linked_emails)
    report_matches(identities, matches, ambiguous, log)
    log(f"GitHub API calls: {api_calls}")
    return GitHubData(prs, matches)


def student_pull_requests(data, start, end, branch, log):
    """
    AI-10: the pull requests each student opened in the date range.
    @param data: a GitHubData
    @param start: first day, mm/dd/yyyy, optionally with a time (FILT-9)
    @param end: last day, mm/dd/yyyy, optionally with a time (FILT-9)
    @param branch: count only pull requests with this base branch, if given
        (as gitlogstats -b does)
    @param log: a function that reports a diagnostic message (-v)
    @returns: {casefolded login: [pull requests, by number]}
    """
    in_range = _range_test(start, end)
    students = data.students()
    found = {}
    for pr in sorted(data.prs, key=lambda p: p["number"]):
        if branch is not None and pr["base"] != branch:
            continue
        if not in_range(pr["created_at"]):
            continue
        login = pr["login"]
        why = None
        if pr.get("user_type") == "Bot" or is_bot(login):
            why = "a bot"
        elif login == GHOST_LOGIN:
            why = "a deleted account"
        elif login.casefold() not in students:
            why = "matched to no student"
        if why:
            log(f"pull request #{pr['number']} by {login} ignored: {why}")
        else:
            found.setdefault(login.casefold(), []).append(pr)
    return found


def covers(session, pr):
    """
    AI-10: whether a session covers a pull request: its meta files list the
    pull request's head branch (by name, so a branch deleted since still
    counts).
    @param session: a transcripts.Session of the pull request's author
    @param pr: a pull request from fetch_pull_requests
    """
    return pr["head"] is not None and pr["head"] in session.branches


def human_messages(session):
    """
    AI-10: the human messages of a whole session, whatever the date range.
    @param session: a transcripts.Session
    @returns: the number of human messages
    """
    return sum(1 for event in session.parsed.events if event.kind == HUMAN)


def pull_request_counts(prs, sessions, min_messages):
    """
    AI-10: the pull request columns of one student.
    @param prs: the student's pull requests in the range
    @param sessions: every session of the student in the repository
    @param min_messages: fewer human messages than this in all the covering
        sessions together make a covered pull request unsupervised
    @returns: {"prs_opened", "prs_without_transcript", "unsupervised_prs"}
    """
    without = unsupervised = 0
    for pr in prs:
        covering = [session for session in sessions if covers(session, pr)]
        if not covering:
            without += 1
        elif sum(human_messages(s) for s in covering) < min_messages:
            unsupervised += 1
    return {
        "prs_opened": len(prs),
        "prs_without_transcript": without,
        "unsupervised_prs": unsupervised,
    }


def merge_rows(rows):
    """
    AI-9: combine the developer rows of one GitHub user (several git user
    names matched to the same login). The username is the one with the most
    human messages, ties alphabetical; the counts are summed and the days
    counted once.
    @param rows: developer rows from ai_stats.developer_rows, one login
    @returns: one row
    """
    best = min(rows, key=lambda r: (-r["human_messages"], r["username"].casefold()))
    out = dict(best)
    out["email"] = join_emails(
        email for row in rows for email in row["email"].split("; ")
    )
    for name in METRICS:
        out[name] = sum(row[name] for row in rows)
    out["_days"] = set().union(*(row["_days"] for row in rows))
    out["active_days"] = len(out["_days"])
    return out


def sessions_by_student(sessions, data):
    """
    @param sessions: transcripts.Session list
    @param data: a GitHubData
    @returns: {casefolded login: [the sessions of the names matched to it]}
    """
    found = {}
    for session in sessions:
        login = data.login(session.username)
        if login is not None:
            found.setdefault(login.casefold(), []).append(session)
    return found


def developer_rows(label, rows, sessions, data, args, log):
    """
    AI-9, AI-10: add the GitHub columns to one repository's developer rows.
    Rows of the same GitHub user are combined, and a student who opened pull
    requests but saved no transcript gets a row of zeros named by the login.
    @param label: the repository label (OUT-8)
    @param rows: developer rows of the sessions -u selected
    @param sessions: every session of the repository, to check coverage
    @param data: a GitHubData
    @param args: the parsed command-line arguments (start, end, branch, user,
        min_messages)
    @param log: a function that reports a diagnostic message (-v)
    @returns: the rows, sorted by username
    """
    by_login = student_pull_requests(data, args.start, args.end, args.branch, log)
    student_sessions = sessions_by_student(sessions, data)

    def counts(key):
        return pull_request_counts(
            by_login.get(key, []), student_sessions.get(key, []), args.min_messages
        )

    groups, result = {}, []
    for row in rows:
        login = data.login(row["username"])
        if login is None:
            result.append(dict(row, **dict.fromkeys(PR_FIELDNAMES, 0)))
        else:
            row = dict(row, github_username=login)
            groups.setdefault(login.casefold(), []).append(row)
    for key, group in groups.items():
        result.append(dict(merge_rows(group), **counts(key)))
    # AI-10: students with pull requests and no transcript at all
    students = data.students()
    for key in by_login:
        if key in student_sessions:
            continue
        if args.user is not None and args.user.casefold() != key:
            continue
        login = students[key]
        row = {"repository": label, "username": login, "email": ""}
        row["github_username"] = login
        row.update(dict.fromkeys(METRICS, 0))
        row["_days"] = set()
        result.append(dict(row, **counts(key)))
    return sorted(result, key=lambda r: (r["username"].casefold(), r["username"]))


def session_rows(rows, sessions, data, args, log):
    """
    AI-10: add the pull_requests column to -a session rows: the numbers of
    the student's pull requests in the range that the session covers.
    @param rows: rows from ai_stats.session_rows
    @param sessions: the sessions of the repository
    @param data: a GitHubData
    @param args: the parsed command-line arguments (start, end, branch)
    @param log: a function that reports a diagnostic message (-v)
    @returns: new rows, e.g. pull_requests "#3; #7", or "" for none
    """
    by_login = student_pull_requests(data, args.start, args.end, args.branch, log)
    found = {(s.tool, s.session_id): s for s in sessions}
    result = []
    for row in rows:
        session = found[(row["tool"], row["session_id"])]
        login = data.login(session.username)
        prs = by_login.get(login.casefold(), []) if login else []
        numbers = [f"#{pr['number']}" for pr in prs if covers(session, pr)]
        result.append(dict(row, **{SESSION_PR_FIELD: "; ".join(numbers)}))
    return result


def unavailable(rows, session_mode):
    """
    AI-11, CLI-3: mark the GitHub columns of a repository's rows unavailable.
    @param rows: developer or session rows
    @param session_mode: whether they are -a session rows
    @returns: new rows whose GitHub columns are None
    """
    if session_mode:
        return [dict(row, **{SESSION_PR_FIELD: None}) for row in rows]
    return [
        dict(row, github_username=None, **dict.fromkeys(PR_FIELDNAMES, None))
        for row in rows
    ]
