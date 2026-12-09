"""AI-5, AI-8: count each developer's engagement with AI agents.

Pure logic over the sessions that ``transcripts.load_sessions`` reads: no git
and no output. Only events in the date range count (FILT-9: local time, both
ends included). Rows are dicts; a key starting with an underscore carries
working data (the days worked) and is removed before output.
"""

import datetime

from .identity import join_emails
from .transcript_parsers import APPROVE, BREACH, HUMAN, INTERRUPT, REJECT, TOOL

# the counts, in output order (AI-5, AI-6)
METRICS = [
    "sessions",
    "active_days",
    "human_messages",
    "human_words",
    "interruptions",
    "rejections",
    "manual_approvals",
    "tool_calls",
    "agent_breaches",
]
DEVELOPER = "developer"
SESSION = "session"
MODES = [DEVELOPER, SESSION]
# the columns of the default output: one row per developer per repository
FIELDNAMES = ["repository", "username", "email", "github_username"] + METRICS
# the columns of -a session
SESSION_FIELDNAMES = [
    "repository",
    "username",
    "email",
    "tool",
    "session_id",
    "branches",
    "first_activity",
    "last_activity",
] + METRICS[1:]
# the columns of -a developer: the repository column becomes a count
DEVELOPER_FIELDNAMES = (
    ["username", "email", "github_username"] + METRICS + ["repositories"]
)
# how a moment is written, the same way -s and -e take one
MOMENT_FORMAT = "%m/%d/%Y %H:%M:%S"


def session_counts(session, start, end):
    """
    AI-5: count one session's events that fall in the date range.
    @param session: a transcripts.Session
    @param start: the first moment of the range, from dates.range_start
    @param end: the last moment, included, from dates.range_end
    @returns: a dict with every metric except sessions, and "_days": the set
        of local days with a human message
    """
    counts = {name: 0 for name in METRICS if name != "sessions"}
    days = set()
    kinds = {
        INTERRUPT: "interruptions",
        REJECT: "rejections",
        APPROVE: "manual_approvals",
        TOOL: "tool_calls",
        BREACH: "agent_breaches",
    }
    for when, kind, value in session.parsed.events:
        if not start <= when <= end:
            continue
        if kind == HUMAN:
            counts["human_messages"] += 1
            counts["human_words"] += value
            days.add(when.date())
        else:
            counts[kinds[kind]] += 1
    counts["active_days"] = len(days)
    counts["_days"] = days
    return counts


def developer_rows(repository, sessions, start, end):
    """
    AI-5: one row per developer (git username, exactly) for one repository,
    summed over the developer's sessions of every tool. A developer with
    sessions saved but nothing in the date range has a row of zeros.
    @param repository: the repository label (OUT-8)
    @param sessions: the transcripts.Session list of the repository
    @param start: the first moment of the range
    @param end: the last moment of the range, included
    @returns: rows with FIELDNAMES and "_days", sorted by username
    """
    groups = {}
    for session in sessions:
        groups.setdefault(session.username, []).append(session)
    rows = []
    for username, group in groups.items():
        row = {
            "repository": repository,
            "username": username,
            "email": join_emails(s.email for s in group),
            "github_username": "",
        }
        total = {name: 0 for name in METRICS}
        days = set()
        for session in group:
            counts = session_counts(session, start, end)
            if counts["human_messages"]:
                total["sessions"] += 1
            days |= counts.pop("_days")
            for name, value in counts.items():
                total[name] += value
        total["active_days"] = len(days)
        row.update(total)
        row["_days"] = days
        rows.append(row)
    return sorted(rows, key=lambda r: (r["username"].casefold(), r["username"]))


def session_rows(repository, sessions, start, end):
    """
    One row per session, so an instructor can choose which to read.
    @param repository: the repository label (OUT-8)
    @param sessions: the transcripts.Session list of the repository
    @param start: the first moment of the range
    @param end: the last moment of the range, included
    @returns: rows with SESSION_FIELDNAMES, sorted by username and first
        activity. first_activity and last_activity are the times of the
        session's first and last records, whatever the date range
    """

    def moment(value):
        return value.strftime(MOMENT_FORMAT) if value else ""

    rows = []
    for session in sessions:
        counts = session_counts(session, start, end)
        del counts["_days"]
        row = {
            "repository": repository,
            "username": session.username,
            "email": session.email,
            "tool": session.tool,
            "session_id": session.session_id,
            "branches": "; ".join(session.branches),
            "first_activity": moment(session.parsed.first),
            "last_activity": moment(session.parsed.last),
        }
        row.update(counts)
        rows.append((session.parsed.first or datetime.datetime.min, row))
    rows.sort(
        key=lambda pair: (
            pair[1]["username"].casefold(),
            pair[0],
            pair[1]["session_id"],
        )
    )
    return [row for _first, row in rows]


def is_active(row):
    """
    @param row: a result row
    @returns: whether any of its counts is not zero
    """
    return any(row[name] for name in METRICS)


def clean(rows):
    """
    FILT-4 for AI: remove the rows with no human messages.
    @param rows: result rows
    @returns: the rows with a human message
    """
    return [row for row in rows if row["human_messages"]]


def aggregate_developers(rows):
    """
    OUT-6 for AI: one row per developer, summed over the repositories, as
    gitlogstats -a developer does. The repository column becomes the number of
    repositories with any activity, the emails are joined (STAT-13), and the
    days worked are counted once, however many repositories were worked in.
    @param rows: the output of developer_rows for every repository
    @returns: rows with DEVELOPER_FIELDNAMES, sorted by username
    """
    groups = {}
    for row in rows:
        groups.setdefault(row["username"], []).append(row)
    combined = []
    for username, group in groups.items():
        days = set()
        for row in group:
            days |= row["_days"]
        out = {
            "username": username,
            "email": join_emails(
                email for row in group for email in row["email"].split("; ")
            ),
            "github_username": "",
        }
        for name in METRICS:
            out[name] = sum(row[name] for row in group)
        out["active_days"] = len(days)
        out["repositories"] = len({r["repository"] for r in group if is_active(r)})
        combined.append(out)
    return sorted(combined, key=lambda r: (r["username"].casefold(), r["username"]))


def public(rows):
    """
    @param rows: result rows
    @returns: the rows without their working data
    """
    return [{k: v for k, v in row.items() if not k.startswith("_")} for row in rows]
