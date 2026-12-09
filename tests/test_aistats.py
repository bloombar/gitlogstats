"""Integration tests for the aistats command (AI-1 to AI-8).

They build real git repositories with a bare 'remote', commit synthetic
transcripts and their meta files on two pushed branches (one session is saved
on both), and run the command on the remote. The numbers are worked out by
hand from the fixtures in ai_fixtures.py; see the comments by each row.
"""

import csv
import datetime
import io
import json
import os
import subprocess
import time

import pytest

import ai_fixtures as fx
from gitlogstats import ai_main
from gitlogstats.ai_stats import DEVELOPER_FIELDNAMES, FIELDNAMES, SESSION_FIELDNAMES

ALICE = ("Alice Example", "alice@example.com")
BOB = ("Bob", "bob@example.com")
CAROL = ("Carol", "carol@example.com")
FULL = ("-s", "03/01/2026", "-e", "03/31/2026")


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    """Read times as UTC, so the days in the fixtures are the local days."""
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset is not available on this platform")
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True
    ).stdout


class Remote:
    """A bare repository, with a working copy to push transcripts to it from."""

    def __init__(self, tmp_path, owner, name):
        self.path = str(tmp_path / owner / f"{name}.git")
        os.makedirs(self.path)
        git(self.path, "init", "-q", "--bare", "-b", "main")
        self.work = tmp_path / "work" / f"{owner}-{name}"
        os.makedirs(self.work)
        git(self.work, "init", "-q", "-b", "main")
        git(self.work, "config", "user.name", "Test")
        git(self.work, "config", "user.email", "test@example.com")
        git(self.work, "config", "commit.gpgsign", "false")
        git(self.work, "remote", "add", "origin", self.path)
        (self.work / "README.md").write_text("project\n")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "start")
        self.first = git(self.work, "rev-parse", "HEAD").strip()
        git(self.work, "push", "-q", "-u", "origin", "main")

    def commit(self, branch, files):
        """Commit the files {path: text} on a branch (created from the first
        commit if new) and push it."""
        branches = git(self.work, "branch", "--format=%(refname:short)").split()
        if branch in branches:
            git(self.work, "checkout", "-q", branch)
        else:
            git(
                self.work,
                "checkout",
                "-q",
                "-b",
                branch,
                self.first,
            )
        for path, text in files.items():
            full = self.work / path
            os.makedirs(full.parent, exist_ok=True)
            full.write_text(text)
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "--allow-empty", "-m", f"save on {branch}")
        git(self.work, "push", "-q", "origin", branch)


def build_main_remote(tmp_path):
    """The repository of most tests: Alice, Bob and Carol on main and feat."""
    remote = Remote(tmp_path, "owner", "proj")
    a_name, a_email = ALICE
    b_name, b_email = BOB
    # feat is cut from the first commit, so it holds only its own files
    feat = {}
    # Alice's c1 on feat: saved later than on main, with one more message
    feat.update(
        fx.saved(
            "Alice-Example",
            "claude",
            "c1",
            "feat",
            fx.claude_core() + fx.claude_extra(),
            a_name,
            a_email,
            "2026-03-06T23:40:00Z",
            branches=("main", "feat"),
        )
    )
    # c2 on feat: an older copy than main's
    feat.update(
        fx.saved(
            "Alice-Example",
            "claude",
            "c2",
            "feat",
            fx.claude_small(fx.ts(20, 10, 0), "hello there friend", "git status"),
            a_name,
            a_email,
            "2026-03-20T10:01:00Z",
            branches=("feat", "main"),
        )
    )
    # p1 on feat: saved at the same time as main's copy, with more records, and
    # under another email
    feat.update(
        fx.saved(
            "Alice-Example",
            "copilot",
            "p1",
            "feat",
            fx.copilot_core() + fx.copilot_extra(),
            a_name,
            "alice@home.example",
            "2026-03-05T11:00:00Z",
            branches=("feat",),
        )
    )
    # Bob's x2: its transcript has a line that is not JSON
    x2 = fx.saved(
        "Bob",
        "codex",
        "x2",
        "feat",
        fx.codex_items(),
        b_name,
        b_email,
        "2026-03-10T08:20:00Z",
        branches=("feat",),
    )
    jsonl = "ai/transcripts/Bob/codex/x2--feat.jsonl"
    x2[jsonl] = x2[jsonl].replace("\n", "\nthis is not json\n\n", 1)
    feat.update(x2)
    remote.commit("feat", feat)

    main = {}
    main.update(
        fx.saved(
            "Alice-Example",
            "claude",
            "c1",
            "main",
            fx.claude_core(),
            a_name,
            a_email,
            "2026-03-05T10:00:00Z",
            branches=("main", "feat"),
        )
    )
    main.update(
        fx.saved(
            "Alice-Example",
            "claude",
            "c2",
            "main",
            fx.claude_small(fx.ts(20, 10, 0), "hello there friend", "git status")
            + [fx.c_user(fx.ts(20, 10, 5), "and more words")],
            a_name,
            a_email,
            "2026-03-20T10:06:00Z",
            branches=("main", "feat"),
        )
    )
    main.update(
        fx.saved(
            "Alice-Example",
            "copilot",
            "p1",
            "main",
            fx.copilot_core(),
            a_name,
            a_email,
            "2026-03-05T11:00:00Z",
            branches=("main",),
        )
    )
    main.update(
        fx.saved(
            "Bob",
            "codex",
            "x1",
            "main",
            fx.codex_legacy(),
            b_name,
            b_email,
            "2026-03-02T12:00:00Z",
        )
    )
    # a file of Bob's in the folder of someone else
    main.update(
        fx.saved(
            "carol-x",
            "codex",
            "x3",
            "main",
            fx.codex_fallback(),
            b_name,
            b_email,
            "2026-03-12T14:10:00Z",
        )
    )
    main.update(
        fx.saved(
            "Carol",
            "claude",
            "k1",
            "main",
            fx.claude_small(fx.ts(1, 10, 0, year=2025, month=1), "hi there"),
            *CAROL,
            "2025-01-01T10:01:00Z",
        )
    )
    # files that cannot be used: no meta file, a meta file that is not JSON, a
    # meta file that is not an object, an unknown tool, and a stray file
    main["ai/transcripts/Bob/claude/orphan--main.jsonl"] = fx.lines(fx.claude_core())
    main["ai/transcripts/Bob/claude/bad--main.jsonl"] = fx.lines(fx.claude_core())
    main["ai/transcripts/Bob/claude/bad--main.meta.json"] = "{not json"
    main["ai/transcripts/Bob/claude/list--main.jsonl"] = fx.lines(fx.claude_core())
    main["ai/transcripts/Bob/claude/list--main.meta.json"] = "[]"
    gemini = fx.saved(
        "Bob", "gemini", "g1", "main", fx.claude_core(), *BOB, "2026-03-02T12:00:00Z"
    )
    main.update(gemini)
    main["ai/transcripts/README.md"] = "notes\n"
    remote.commit("main", main)
    return remote


@pytest.fixture
def remote(tmp_path):
    return build_main_remote(tmp_path)


@pytest.fixture
def work(tmp_path):
    path = tmp_path / "run"
    path.mkdir()
    return path


def run(monkeypatch, capsys, work, *argv, ok=True):
    monkeypatch.chdir(work)
    capsys.readouterr()
    try:
        ai_main.main(list(argv))
    except SystemExit as exc:
        if ok or exc.code is None:
            raise
        out = capsys.readouterr()
        return out.out, out.err, exc.code
    out = capsys.readouterr()
    return out.out, out.err


def table(text):
    return list(csv.DictReader(io.StringIO(text)))


def rows_of(text, *columns):
    """The rows of a CSV as tuples of the columns asked for."""
    return [tuple(row[c] for c in columns) for row in table(text)]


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


def metrics(row):
    return tuple(int(row[name]) for name in METRICS)


# ─── The default output ──────────────────────────────────────────────────────


def test_default_rows(remote, work, monkeypatch, capsys):
    out, err = run(monkeypatch, capsys, work, "-r", remote.path, *FULL)
    assert out.splitlines()[0] == ",".join(FIELDNAMES)
    assert err == ""
    alice, bob, carol = table(out)
    assert [r["repository"] for r in (alice, bob, carol)] == ["owner/proj"] * 3
    assert [r["username"] for r in (alice, bob, carol)] == [
        "Alice Example",
        "Bob",
        "Carol",
    ]
    # the emails of the copies read, joined; GitHub usernames are not matched yet
    assert alice["email"] == "alice@example.com; alice@home.example"
    assert (bob["email"], carol["email"]) == ("bob@example.com", "carol@example.com")
    assert {r["github_username"] for r in (alice, bob, carol)} == {""}
    # c1 (feat copy: 8 messages, 24 words, days 2, 3, 4, 6; 2 interruptions, 3
    # refusals, 1 approval, 6 tool calls, 3 breaches) + c2 (main copy, the
    # newer: 2 messages, 6 words, day 20, 1 tool call) + p1 (feat copy, the
    # larger of two saved together: 3 messages, 11 words, days 2, 3, 7;
    # 1 interruption, 5 tool calls, 3 breaches)
    assert metrics(alice) == (3, 6, 13, 41, 3, 3, 1, 12, 6)
    # x1 (1 message, 4 words, day 2; 1 interruption, 7 calls, 3 breaches) +
    # x2 (1 message, 4 words, day 10, 1 call) + x3 (1 message, 3 words, day 12)
    assert metrics(bob) == (3, 3, 3, 11, 1, 0, 0, 8, 3)
    # Carol's only session is in 2025
    assert metrics(carol) == (0,) * 9


def test_clean_removes_rows_without_human_messages(remote, work, monkeypatch, capsys):
    out, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-c")
    assert rows_of(out, "username") == [("Alice Example",), ("Bob",)]


def test_formats(remote, work, monkeypatch, capsys):
    out, _ = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-f", "json", "-c"
    )
    rows = json.loads(out)
    assert list(rows[0]) == FIELDNAMES
    assert rows[0]["human_words"] == 41 and rows[1]["username"] == "Bob"
    out, _ = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-f", "markdown", "-c"
    )
    lines = out.splitlines()
    assert lines[0] == "| " + " | ".join(FIELDNAMES) + " |"
    assert lines[2].startswith(
        "| owner/proj | Alice Example | alice@example.com; alice@home.example |  | 3 | 6 | 13 | 41 |"
    )
    assert len(lines) == 4


# ─── Date range ──────────────────────────────────────────────────────────────


def alice_row(out):
    return next(r for r in table(out) if r["username"] == "Alice Example")


def test_range_end_time_edge(remote, work, monkeypatch, capsys):
    """c1's extra message is at 23:30:00 on March 6; p1's at 08:00 on the 7th."""
    base = ("-r", remote.path, "-s", "03/01/2026")
    out, _ = run(monkeypatch, capsys, work, *base, "-e", "03/06/2026 23:29")
    # c1 without its extra message: 7 messages, 21 words, days 2, 3, 4; p1
    # without its extra: 2 messages, 7 words, days 2, 3; c2 is on March 20
    assert metrics(alice_row(out)) == (2, 3, 9, 28, 3, 3, 1, 11, 6)
    out, _ = run(monkeypatch, capsys, work, *base, "-e", "03/06/2026 23:30")
    # the whole minute 23:30 is included: c1 has 8 messages, 24 words, day 6 too
    assert metrics(alice_row(out)) == (2, 4, 10, 31, 3, 3, 1, 11, 6)
    out, _ = run(monkeypatch, capsys, work, *base, "-e", "03/06/2026 23:30:00")
    assert metrics(alice_row(out)) == (2, 4, 10, 31, 3, 3, 1, 11, 6)
    out, _ = run(monkeypatch, capsys, work, *base, "-e", "03/06/2026 23:29:59")
    assert metrics(alice_row(out)) == (2, 3, 9, 28, 3, 3, 1, 11, 6)


def test_range_start_leaves_out_earlier_events(remote, work, monkeypatch, capsys):
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        remote.path,
        "-s",
        "03/04/2026",
        "-e",
        "03/31/2026",
    )
    # from March 4: c1 has 2 messages (3 words each) on days 4 and 6, c2 2
    # messages (6 words) on day 20, p1 1 message (4 words) on day 7; every
    # other event was on March 2, except c2's tool call on March 20
    assert metrics(alice_row(out)) == (3, 4, 5, 16, 0, 0, 0, 1, 0)
    bob = next(r for r in table(out) if r["username"] == "Bob")
    assert metrics(bob) == (2, 2, 2, 7, 0, 0, 0, 1, 0)
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        remote.path,
        "-s",
        "03/04/2026 09:00",
        "-e",
        "03/04/2026 10:04:59",
    )
    # before the queued prompt of 10:00 on March 4 ends the minute 10:04
    assert metrics(alice_row(out)) == (1, 1, 1, 3, 0, 0, 0, 0, 0)
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        remote.path,
        "-s",
        "03/04/2026 10:01",
        "-e",
        "03/04/2026 23:59",
    )
    assert metrics(alice_row(out)) == (0,) * 9


def test_times_are_local_times(tmp_path, work, monkeypatch, capsys):
    """03:00 UTC on March 3 is 19:00 on March 2 in Los Angeles."""
    remote = Remote(tmp_path, "owner", "tz")
    remote.commit(
        "main",
        fx.saved(
            "Alice-Example",
            "claude",
            "z1",
            "main",
            fx.claude_small("2026-03-03T03:00:00Z", "late night prompt"),
            *ALICE,
            "2026-03-03T03:01:00Z",
        ),
    )
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    base = ("-r", remote.path, "-a", "session")
    out, _ = run(
        monkeypatch, capsys, work, *base, "-s", "03/02/2026", "-e", "03/02/2026"
    )
    (row,) = table(out)
    assert row["human_messages"] == "1" and row["active_days"] == "1"
    assert row["first_activity"] == "03/02/2026 19:00:00"
    out, _ = run(
        monkeypatch, capsys, work, *base, "-s", "03/03/2026", "-e", "03/03/2026"
    )
    assert table(out)[0]["human_messages"] == "0"
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        *base,
        "-s",
        "03/02/2026 19:00",
        "-e",
        "03/02/2026 19:00",
    )
    assert table(out)[0]["human_messages"] == "1"  # the whole minute


# ─── -u, -b, -a ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "user, names",
    [
        ("Bob", ["Bob"]),
        ("bob@example.com", ["Bob"]),
        ("Alice Example", ["Alice Example"]),
        ("alice@home.example", ["Alice Example"]),
        ("bob", []),  # exactly as recorded, case included
        ("nobody", []),
    ],
)
def test_user_filter(remote, work, monkeypatch, capsys, user, names):
    out, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-u", user)
    assert [r["username"] for r in table(out)] == names


def test_user_filter_by_an_email_of_one_session(remote, work, monkeypatch, capsys):
    out, _ = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-u", "alice@home.example"
    )
    (row,) = table(out)
    # only p1's feat copy carries this email: 3 messages, 11 words, days 2, 3, 7
    assert row["email"] == "alice@home.example"
    assert metrics(row) == (1, 3, 3, 11, 1, 0, 0, 5, 3)


def test_branch_reads_only_that_branch(remote, work, monkeypatch, capsys):
    out, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-b", "feat")
    alice, bob = table(out)  # Carol and Bob's x1, x3 are only on main
    # c1 (8 messages, 24 words), c2's older copy (1 message, 3 words, day 20)
    # and p1 (3 messages, 11 words)
    assert alice["email"] == "alice@example.com; alice@home.example"
    assert metrics(alice) == (3, 6, 12, 38, 3, 3, 1, 12, 6)
    assert metrics(bob) == (1, 1, 1, 4, 0, 0, 0, 1, 0)
    out, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-b", "main")
    alice, bob, carol = table(out)
    # c1 (7 messages, 21 words, days 2, 3, 4), c2 (2 messages, 6 words, day
    # 20), p1 (2 messages, 7 words, days 2, 3)
    assert alice["email"] == "alice@example.com"
    assert metrics(alice) == (3, 4, 11, 34, 3, 3, 1, 12, 6)
    assert metrics(bob) == (2, 2, 2, 7, 1, 0, 0, 7, 3)


def test_unknown_branch_is_an_error(remote, work, monkeypatch, capsys):
    out, err, code = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-b", "nope", ok=False
    )
    assert code == 1
    assert "no branch 'nope'" in err
    assert out.splitlines() == [
        ",".join(FIELDNAMES)
    ]  # an empty table, as for gitlogstats


def test_session_rows(remote, work, monkeypatch, capsys):
    out, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-a", "session")
    assert out.splitlines()[0] == ",".join(SESSION_FIELDNAMES)
    assert rows_of(
        out,
        "repository",
        "username",
        "email",
        "tool",
        "session_id",
        "branches",
        "first_activity",
        "last_activity",
    ) == [
        (
            "owner/proj",
            "Alice Example",
            "alice@example.com",
            "claude",
            "c1",
            "feat; main",
            "03/02/2026 09:00:00",
            "03/06/2026 23:30:00",
        ),
        (
            "owner/proj",
            "Alice Example",
            "alice@home.example",
            "copilot",
            "p1",
            "feat; main",
            "03/02/2026 09:30:00",
            "03/07/2026 08:00:00",
        ),
        (
            "owner/proj",
            "Alice Example",
            "alice@example.com",
            "claude",
            "c2",
            "feat; main",
            "03/20/2026 10:00:00",
            "03/20/2026 10:05:00",
        ),
        (
            "owner/proj",
            "Bob",
            "bob@example.com",
            "codex",
            "x1",
            "main",
            "03/02/2026 11:00:00",
            "03/02/2026 11:30:00",
        ),
        (
            "owner/proj",
            "Bob",
            "bob@example.com",
            "codex",
            "x2",
            "feat",
            "03/10/2026 08:00:00",
            "03/10/2026 08:10:00",
        ),
        (
            "owner/proj",
            "Bob",
            "bob@example.com",
            "codex",
            "x3",
            "main",
            "03/12/2026 14:00:00",
            "03/12/2026 14:05:00",
        ),
        (
            "owner/proj",
            "Carol",
            "carol@example.com",
            "claude",
            "k1",
            "main",
            "01/01/2025 10:00:00",
            "01/01/2025 10:00:00",
        ),
    ]
    columns = SESSION_FIELDNAMES[8:]
    assert columns == METRICS[1:]
    got = [tuple(int(r[c]) for c in columns) for r in table(out)]
    assert got == [
        (4, 8, 24, 2, 3, 1, 6, 3),  # c1
        (3, 3, 11, 1, 0, 0, 5, 3),  # p1
        (1, 2, 6, 0, 0, 0, 1, 0),  # c2
        (1, 1, 4, 1, 0, 0, 7, 3),  # x1
        (1, 1, 4, 0, 0, 0, 1, 0),  # x2
        (1, 1, 3, 0, 0, 0, 0, 0),  # x3
        (0, 0, 0, 0, 0, 0, 0, 0),  # k1, in 2025
    ]
    out, _ = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-a", "session", "-c"
    )
    assert [r["session_id"] for r in table(out)] == ["c1", "p1", "c2", "x1", "x2", "x3"]
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        remote.path,
        *FULL,
        "-a",
        "session",
        "-u",
        "Bob",
        "-b",
        "feat",
    )
    assert [r["session_id"] for r in table(out)] == ["x2"]


def test_developer_rows_sum_over_repositories(
    remote, tmp_path, work, monkeypatch, capsys
):
    other = Remote(tmp_path, "owner2", "proj2")
    other.commit(
        "main",
        fx.saved(
            "Alice-Example",
            "claude",
            "c3",
            "main",
            fx.claude_small(fx.ts(2, 8, 0), "work on docs", "git status"),
            *ALICE,
            "2026-03-02T08:05:00Z",
        ),
    )
    repofile = tmp_path / "repos.txt"
    repofile.write_text(f"# the course repositories\n{remote.path}\n\n{other.path}\n")
    out, _ = run(
        monkeypatch, capsys, work, "-rf", str(repofile), *FULL, "-a", "developer"
    )
    assert out.splitlines()[0] == ",".join(DEVELOPER_FIELDNAMES)
    alice, bob, carol = table(out)
    assert [r["username"] for r in (alice, bob, carol)] == [
        "Alice Example",
        "Bob",
        "Carol",
    ]
    assert alice["email"] == "alice@example.com; alice@home.example"
    # the first repository's counts plus c3 (1 message, 3 words, 1 tool call);
    # March 2 is a day in both repositories and counts once
    assert metrics(alice) == (4, 6, 14, 44, 3, 3, 1, 13, 6)
    assert alice["repositories"] == "2"
    assert metrics(bob) == (3, 3, 3, 11, 1, 0, 0, 8, 3) and bob["repositories"] == "1"
    assert metrics(carol) == (0,) * 9 and carol["repositories"] == "0"
    # the default output has a row per developer per repository
    out, _ = run(monkeypatch, capsys, work, "-rf", str(repofile), *FULL, "-c")
    assert rows_of(out, "repository", "username") == [
        ("owner/proj", "Alice Example"),
        ("owner/proj", "Bob"),
        ("owner2/proj2", "Alice Example"),
    ]
    # -c is applied before the rows are combined, as for gitlogstats
    out, _ = run(
        monkeypatch, capsys, work, "-rf", str(repofile), *FULL, "-a", "developer", "-c"
    )
    assert rows_of(out, "username", "repositories") == [
        ("Alice Example", "2"),
        ("Bob", "1"),
    ]
    # a repository without the branch is reported and the others still counted
    out, err, code = run(
        monkeypatch,
        capsys,
        work,
        "-rf",
        str(repofile),
        *FULL,
        "-a",
        "developer",
        "-b",
        "feat",
        "-u",
        "Bob",
        ok=False,
    )
    assert code == 1 and "proj2.git has no branch 'feat'" in err
    (row,) = table(out)
    assert metrics(row) == (1, 1, 1, 4, 0, 0, 0, 1, 0) and row["repositories"] == "1"


# ─── Diagnostics ─────────────────────────────────────────────────────────────


def test_verbose_reports_files_read_dropped_and_skipped(
    remote, work, monkeypatch, capsys
):
    out, err = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-v")
    messages = err.splitlines()
    # the formatter's own line, which gitlogstats prints too
    assert "Outputting results in CSV format:..." in messages
    messages.remove("Outputting results in CSV format:...")
    assert all(m.startswith("aistats: ") for m in messages)
    assert any(m.startswith("aistats: reading owner/proj (") for m in messages)
    for expected in [
        # the older copies of sessions saved on both branches are dropped
        "dropped duplicate main:ai/transcripts/Alice-Example/claude/c1--main.jsonl of feat:ai/transcripts/Alice-Example/claude/c1--feat.jsonl",
        "dropped duplicate feat:ai/transcripts/Alice-Example/claude/c2--feat.jsonl of main:ai/transcripts/Alice-Example/claude/c2--main.jsonl",
        "dropped duplicate main:ai/transcripts/Alice-Example/copilot/p1--main.jsonl of feat:ai/transcripts/Alice-Example/copilot/p1--feat.jsonl",
        # files read
        "read feat:ai/transcripts/Bob/codex/x2--feat.jsonl (codex session x2)",
        "read main:ai/transcripts/Bob/codex/x1--main.jsonl (codex session x1)",
        # files that cannot be used
        "skipped main:ai/transcripts/Bob/claude/orphan--main.jsonl: no readable meta file",
        "skipped main:ai/transcripts/Bob/claude/bad--main.jsonl: no readable meta file",
        "skipped main:ai/transcripts/Bob/claude/list--main.jsonl: no readable meta file",
        "skipped main:ai/transcripts/Bob/gemini/g1--main.jsonl: unknown tool 'gemini'",
        # a line that is not JSON
        "feat:ai/transcripts/Bob/codex/x2--feat.jsonl: skipped 1 lines that are not JSON",
        # a file in another student's folder is credited by its meta file
        "main:ai/transcripts/carol-x/codex/x3--main.jsonl: the folder 'carol-x' does not match the meta file's git user name 'Bob'; credited to 'Bob'",
    ]:
        assert "aistats: " + expected in messages, expected
    # the folders that match are not mentioned
    assert not any("Alice-Example' does not match" in m for m in messages)
    assert len([m for m in messages if "does not match" in m]) == 1
    # diagnostics change nothing in the results
    quiet, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL)
    assert out == quiet


def test_malformed_lines_do_not_stop_the_run(remote, work, monkeypatch, capsys):
    """x2 has a bad line between its records; its message is still counted."""
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        remote.path,
        *FULL,
        "-a",
        "session",
        "-u",
        "Bob",
    )
    x2 = next(r for r in table(out) if r["session_id"] == "x2")
    assert (x2["human_messages"], x2["tool_calls"]) == ("1", "1")


# ─── Cloning ─────────────────────────────────────────────────────────────────


def test_clones_are_kept_updated_and_clobbered(remote, work, monkeypatch, capsys):
    out, _ = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-u", "Carol", "-c"
    )
    assert table(out) == []
    assert (work / "repos" / "proj" / ".git").is_dir()
    # new work pushed since: the next run fetches it, new branches included
    remote.commit(
        "later",
        fx.saved(
            "Carol",
            "claude",
            "k2",
            "later",
            fx.claude_small(fx.ts(15, 10, 0), "a new prompt now"),
            *CAROL,
            "2026-03-15T10:01:00Z",
        ),
    )
    out, _ = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-u", "Carol", "-c"
    )
    assert rows_of(out, "username", "human_messages", "human_words") == [
        ("Carol", "1", "4")
    ]
    # a branch deleted on the remote is no longer read
    git(remote.path, "branch", "-q", "-D", "later")
    out, _ = run(
        monkeypatch, capsys, work, "-r", remote.path, *FULL, "-u", "Carol", "-c"
    )
    assert table(out) == []
    # nothing is checked out in the clone
    assert git(work / "repos" / "proj", "status", "--porcelain") == ""
    run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "--clobber")
    assert not (work / "repos").exists()


def test_a_repository_that_cannot_be_cloned_is_reported(
    remote, work, monkeypatch, capsys
):
    secret = "https://user:hunter2@127.0.0.1:9/owner/gone.git"
    repofile = work / "list.txt"
    repofile.write_text(f"{secret}\n{remote.path}\n")
    out, err, code = run(
        monkeypatch, capsys, work, "-rf", str(repofile), *FULL, "-c", ok=False
    )
    assert code == 1
    assert "could not clone or update https://127.0.0.1:9/owner/gone.git" in err
    assert "hunter2" not in err
    # the other repository is still reported
    assert rows_of(out, "repository", "username") == [
        ("owner/proj", "Alice Example"),
        ("owner/proj", "Bob"),
    ]


def test_repositories_with_the_same_label_are_told_apart(
    tmp_path, work, monkeypatch, capsys
):
    one = Remote(tmp_path / "a", "owner", "proj")
    two = Remote(tmp_path / "b", "owner", "proj")
    for remote, name in ((one, "One"), (two, "Two")):
        remote.commit(
            "main",
            fx.saved(
                name,
                "claude",
                "s",
                "main",
                fx.claude_small(fx.ts(2), "some words here"),
                name,
                f"{name}@example.com",
                "2026-03-02T00:01:00Z",
            ),
        )
    out, _ = run(monkeypatch, capsys, work, "-r", one.path, *FULL, "-c")
    assert rows_of(out, "repository") == [("owner/proj",)]
    repofile = work / "list.txt"
    repofile.write_text(f"{one.path}\n{two.path}\n")
    out, _ = run(monkeypatch, capsys, work, "-rf", str(repofile), *FULL, "-c")
    assert rows_of(out, "repository", "username") == [
        (one.path, "One"),
        (two.path, "Two"),
    ]


# ─── Arguments ───────────────────────────────────────────────────────────────


def test_start_after_end_is_an_error(remote, work, monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        run(
            monkeypatch,
            capsys,
            work,
            "-r",
            remote.path,
            "-s",
            "03/05/2026",
            "-e",
            "03/04/2026",
        )
    assert exc.value.code == 2
    assert "start date must not be after the end date" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["-r", "x", "-rf", "y"],
        ["-r", "x", "-a", "day"],
        ["-r", "x", "-s", "2026-03-01"],
    ],
)
def test_bad_arguments(work, monkeypatch, capsys, argv):
    with pytest.raises(SystemExit) as exc:
        run(monkeypatch, capsys, work, *argv)
    assert exc.value.code == 2


def test_default_dates_are_the_last_year():
    """As for gitlogstats: from a year ago to today."""
    today = datetime.date.today()
    args = ai_main.build_parser().parse_args(["-r", "x"])
    assert args.end == today.strftime("%m/%d/%Y")
    assert args.start == (
        datetime.datetime.now() - datetime.timedelta(days=365)
    ).strftime("%m/%d/%Y")


def test_a_repository_without_transcripts(tmp_path, work, monkeypatch, capsys):
    remote = Remote(tmp_path, "owner", "empty")
    out, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL)
    assert out == ",".join(FIELDNAMES) + "\n"
    out, _ = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-a", "developer")
    assert out == ",".join(DEVELOPER_FIELDNAMES) + "\n"
