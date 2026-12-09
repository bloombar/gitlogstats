"""Integration tests for aistats --github (AI-9 to AI-11).

Like tests/test_aistats.py, they push synthetic transcripts to a real bare
'remote'. A github.com URL is rewritten to that remote with git's insteadOf (in
an isolated global config), and a fake gh (tests/fake_gh.py) serves the pull
requests and profiles, as tests/test_integration.py does for gitlogstats.
Every expected number is worked out by hand from the world described in
build_world.
"""

import json
import os
import subprocess

import pytest

import ai_fixtures as fx
from fake_gh import install_fake_gh
from gitlogstats.ai_stats import DEVELOPER_FIELDNAMES, FIELDNAMES, SESSION_FIELDNAMES
from test_aistats import Remote, git, rows_of, run, table, utc  # noqa: F401

URL = "https://github.com/acme/proj"
OTHER_URL = "https://github.com/acme/other"
FULL = ("-s", "03/01/2026", "-e", "03/31/2026")
PR_COLUMNS = ("prs_opened", "prs_without_transcript", "unsupervised_prs")

ADA = ("adal99", "ada@example.com")  # git user.name is the login (other case)
ADA2 = ("Ada Lovelace", "111+adal99@users.noreply.github.com")  # noreply email
BOB = ("Bob Builder", "bob@example.com")  # the public email of GitHub user bobb
DAN = ("Dan", "dan@example.com")  # no GitHub user
ERIN = ("Erin", "erin@example.com")  # no GitHub user, nothing in the range


def prompts(day, count, hour=9):
    """A Claude session of *count* two-word human messages on a day of March."""
    return [fx.c_user(fx.ts(day, hour, i), "do this") for i in range(count)]


def node(number, login, created, head, base="main", kind="User"):
    """A pull request as the GitHub GraphQL API returns it; login None is a
    deleted account."""
    author = {"login": login, "__typename": kind} if login else None
    return {
        "number": number,
        "headRefName": head,
        "reviews": {"nodes": []},
        "author": author,
        "mergedBy": None,
        "state": "OPEN",
        "createdAt": created,
        "mergedAt": None,
        "closedAt": None,
        "baseRefName": base,
        "mergeCommit": None,
    }


def day(d, month=3):
    return f"2026-{month:02d}-{d:02d}T12:00:00Z"


# The pull requests of acme/proj. Ada's in range: #1 #2 #3 #4 #5 #7 #15 (7);
# without a transcript: #5 (no session on its branch), #7 (idem) and #15 (no
# head branch: its fork was deleted) = 3; unsupervised: #2 only (c2 has one
# message; #3 is covered by c2 and c4, two messages together) = 1.
PROJ_PRS = [
    node(1, "AdaL99", day(5), "feat-login"),  # c1: 3 messages
    node(2, "AdaL99", day(6), "feat-ui"),  # c2: 1 message
    node(3, "AdaL99", day(7), "feat-docs"),  # c2 + c4: 2 messages
    node(4, "AdaL99", day(8), "old-branch"),  # c3 (2): branch deleted since
    node(5, "AdaL99", day(9), "no-session"),
    node(6, "AdaL99", day(20, month=2), "feat-login"),  # before the range
    node(7, "AdaL99", day(10), "dev-work", base="develop"),  # not with -b main
    # Bob's pull requests come from his fork: #8's head 'main' is his fork's,
    # but b1 was saved on the base repository's main, so it counts (a
    # documented limitation); #9's head has the name of Ada's branch, but Ada's
    # sessions are not Bob's, so it has no transcript
    node(8, "bobb", day(11), "main"),
    node(9, "bobb", day(12), "feat-login"),
    node(10, "carol", day(13), "carol-1"),  # carol saved no transcript
    node(11, "carol", day(14), "carol-2"),
    node(12, "dependabot", day(15), "deps", kind="Bot"),  # ignored
    node(13, None, day(15), "gone"),  # a deleted account: ignored
    node(14, "stranger", day(16), "x"),  # no commit, no transcript: ignored
    node(15, "AdaL99", day(17), None),
]


def build_world(tmp_path, monkeypatch, routes=None, other=False):
    """
    acme/proj: transcripts of Ada (two git names), Bob, Dan and Erin on main
    (and one copy on a pushed branch), and commits by Carol, who saved no
    transcript. With other, also acme/other, where carol saved one session.
    @returns: (the Remote, the function listing gh calls)
    """
    remote = Remote(tmp_path, "acme", "proj")
    files = {}
    sessions = [
        ("c1", ADA, prompts(2, 3), ("main", "feat-login")),
        ("c2", ADA, prompts(3, 1), ("feat-ui", "feat-docs")),
        ("c3", ADA, prompts(4, 2), ("old-branch",)),
        ("c4", ADA2, prompts(5, 1), ("feat-docs",)),
        ("b1", BOB, prompts(6, 1), ("main",)),
        ("d1", DAN, prompts(7, 2), ("dan-work",)),
        ("e1", ERIN, fx.claude_small(fx.ts(1, 9, year=2025, month=1), "hi"), ()),
    ]
    for session_id, (name, email), records, branches in sessions:
        files.update(
            fx.saved(
                fx_slug(name),
                "claude",
                session_id,
                "main",
                records,
                name,
                email,
                "2026-03-20T00:00:00Z",
                branches=branches or ("main",),
            )
        )
    remote.commit("main", files)
    # Carol's work, authored by her (no transcript): a display-name match
    git(remote.work, "checkout", "-q", "-b", "carol-1", "main")
    (remote.work / "c.txt").write_text("carol\n")
    git(remote.work, "add", "-A")
    git(
        remote.work,
        "-c",
        "user.name=Carol Jones",
        "-c",
        "user.email=cj@example.com",
        "commit",
        "-q",
        "-m",
        "carol's work",
    )
    git(remote.work, "push", "-q", "origin", "carol-1")
    carol_sha = git(remote.work, "rev-parse", "HEAD").strip()

    config = tmp_path / "gitconfig"
    text = f'[url "{remote.path}"]\n\tinsteadOf = {URL}\n'
    all_routes = {
        "graphql:acme/proj": {"graphql_pages": [PROJ_PRS]},
        "repos/acme/proj/contributors?per_page=100": {"body": []},
        "users/AdaL99": {"body": {"login": "AdaL99", "name": None, "email": None}},
        "users/bobb": {
            "body": {"login": "bobb", "name": "Robert", "email": "Bob@Example.com"}
        },
        "users/carol": {
            "body": {"login": "carol", "name": "Carol Jones", "email": None}
        },
        "users/stranger": {"body": {"login": "stranger", "name": None, "email": None}},
        # GitHub links no account to Carol's commit
        f"repos/acme/proj/commits/{carol_sha}": {"body": {"author": None}},
    }
    if other:
        second = Remote(tmp_path, "acme", "other")
        second.commit(
            "main",
            fx.saved(
                "carol",
                "claude",
                "k1",
                "main",
                prompts(21, 2),
                "carol",
                "cj@example.com",
                "2026-03-21T10:00:00Z",
                branches=("c-work",),
            ),
        )
        text += f'[url "{second.path}"]\n\tinsteadOf = {OTHER_URL}\n'
        all_routes["graphql:acme/other"] = {
            "graphql_pages": [[node(1, "Carol", day(22), "c-work")]]
        }
        all_routes["repos/acme/other/contributors?per_page=100"] = {"body": []}
        all_routes["users/Carol"] = all_routes["users/carol"]
    config.write_text(text)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    all_routes.update(routes or {})
    return remote, install_fake_gh(tmp_path, monkeypatch, all_routes)


def fx_slug(name):
    return name.replace(" ", "-")


@pytest.fixture
def work(tmp_path):
    path = tmp_path / "run"
    path.mkdir()
    return path


@pytest.fixture
def world(tmp_path, monkeypatch):
    return build_world(tmp_path, monkeypatch)


def counts(row):
    return tuple(row[c] for c in PR_COLUMNS)


def summary(out):
    """username, github_username, sessions, human_messages and the PR columns
    of each CSV row."""
    return [
        (r["username"], r["github_username"], r["sessions"], r["human_messages"])
        + counts(r)
        for r in table(out)
    ]


# ─── Matching and the default rows ───────────────────────────────────────────


def test_default_rows(world, work, monkeypatch, capsys):
    out, err = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g")
    assert out.splitlines()[0] == ",".join(FIELDNAMES + list(PR_COLUMNS))
    assert err == ""
    assert summary(out) == [
        # c1 to c4: Ada's two git names are one row, named by the one with
        # more human messages (6 against 1); 3 + 1 + 2 + 1 messages
        ("adal99", "AdaL99", "4", "7", "7", "3", "1"),
        # #8 covered by b1 (1 message: unsupervised), #9 by nothing
        ("Bob Builder", "bobb", "1", "1", "2", "1", "1"),
        # no transcript: a row of zeros named by the login, both PRs uncovered
        ("carol", "carol", "0", "0", "2", "2", "0"),
        ("Dan", "", "1", "2", "0", "0", "0"),
        ("Erin", "", "0", "0", "0", "0", "0"),
    ]
    ada = table(out)[0]
    assert ada["email"] == "111+adal99@users.noreply.github.com; ada@example.com"
    # 4 days (March 2 to 5), 2 words a message
    assert (ada["active_days"], ada["human_words"]) == ("4", "14")
    assert table(out)[2]["email"] == ""


def test_json_counts_are_numbers(world, work, monkeypatch, capsys):
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-f", "json")
    carol = json.loads(out)[2]
    assert carol["username"] == "carol" and carol["sessions"] == 0
    assert [carol[c] for c in PR_COLUMNS] == [2, 2, 0]


def test_verbose_reports_matches_and_ignored_pull_requests(
    world, work, monkeypatch, capsys
):
    out, err = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-v")
    messages = [m[len("aistats: ") :] for m in err.splitlines() if "aistats: " in m]
    for expected in [
        "GitHub match: Ada Lovelace -> AdaL99 (email)",
        "GitHub match: Bob Builder -> bobb (email)",
        "GitHub match: Carol Jones -> carol (display_name)",
        "GitHub match: adal99 -> AdaL99 (git_user_name)",
        "GitHub unmatched: Dan",
        "GitHub unmatched: Erin",
        "GitHub unmatched: Test",  # the author of the commits that saved files
        "pull request #12 by dependabot[bot] ignored: a bot",
        "pull request #13 by ghost ignored: a deleted account",
        "pull request #14 by stranger ignored: matched to no student",
        # profiles of AdaL99, bobb, carol, dependabot[bot] (missing) and
        # stranger (not ghost); the PR and contributor lists; the commits of
        # Carol Jones and Test (adal99 is a login, so not looked up)
        "GitHub API calls: 9",
    ]:
        assert expected in messages, expected
    assert not any("#6" in m for m in messages)  # out of the range: not listed
    quiet, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g")
    assert out == quiet


def test_git_user_name_equal_to_a_login_wins_over_other_tiers(
    tmp_path, work, monkeypatch, capsys
):
    """Ada's email is bobb's public email, but her git user.name is her login."""
    remote = Remote(tmp_path, "acme", "proj")
    remote.commit(
        "main",
        fx.saved(
            "adal99",
            "claude",
            "c1",
            "main",
            prompts(2, 2),
            "ADAL99",
            "bob@example.com",
            "2026-03-20T00:00:00Z",
            branches=("feat",),
        ),
    )
    (tmp_path / "gitconfig").write_text(f'[url "{remote.path}"]\n\tinsteadOf = {URL}\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    install_fake_gh(
        tmp_path,
        monkeypatch,
        {
            "graphql:acme/proj": {
                "graphql_pages": [[node(1, "adal99", day(3), "feat")]]
            },
            "repos/acme/proj/contributors?per_page=100": {"body": [{"login": "bobb"}]},
            "users/adal99": {"body": {"login": "adal99"}},
            "users/bobb": {"body": {"login": "bobb", "email": "bob@example.com"}},
        },
    )
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-c")
    assert summary(out) == [("ADAL99", "adal99", "1", "2", "1", "0", "0")]


# ─── The options ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "minimum, ada, bob",
    [
        # #1 has 3 messages, #2 1, #3 2 (c2 + c4), #4 2; Bob's #8 has 1
        ("1", "0", "0"),
        ("3", "3", "1"),
    ],
)
def test_min_messages(world, work, monkeypatch, capsys, minimum, ada, bob):
    out, _ = run(
        monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "--min-messages", minimum
    )
    got = {r["username"]: r["unsupervised_prs"] for r in table(out)}
    assert (got["adal99"], got["Bob Builder"]) == (ada, bob)


@pytest.mark.parametrize("value", ["0", "-1", "two"])
def test_min_messages_must_be_at_least_one(work, monkeypatch, capsys, value):
    with pytest.raises(SystemExit) as exc:
        run(monkeypatch, capsys, work, "-r", URL, "-g", "--min-messages", value)
    assert exc.value.code == 2
    assert "at least 1" in capsys.readouterr().err


def test_date_range_is_inclusive_local_time(world, work, monkeypatch, capsys):
    # #1 was opened at noon on March 5 (UTC, the local time zone here)
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        URL,
        "-s",
        "03/05/2026 12:00",
        "-e",
        "03/06/2026 11:59",
        "-g",
        "-u",
        "adal99",
    )
    assert counts(table(out)[0]) == ("1", "0", "0")
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        URL,
        "-s",
        "03/05/2026 12:01",
        "-e",
        "03/06/2026",
        "-g",
        "-u",
        "adal99",
    )
    # only #2, covered by c2 alone (1 message), counted whatever the range
    assert counts(table(out)[0]) == ("1", "0", "1")


def test_branch_counts_pull_requests_into_it(world, work, monkeypatch, capsys):
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-b", "main")
    # Ada's #7 is into develop
    assert counts(table(out)[0]) == ("6", "2", "1")
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-b", "carol-1")
    # carol-1 was cut from main, so it holds the same transcripts, but no pull
    # request is into it, so carol, who saved no transcript, has no row
    assert [r["username"] for r in table(out)] == [
        "adal99",
        "Bob Builder",
        "Dan",
        "Erin",
    ]
    assert {counts(r) for r in table(out)} == {("0", "0", "0")}


def test_user_selects_by_name_email_or_login(world, work, monkeypatch, capsys):
    def select(user):
        out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-u", user)
        return summary(out)

    # one of Ada's git names: that name's sessions; her pull requests are
    # still checked against all her sessions (#3 is covered by c2 and c4)
    assert select("Ada Lovelace") == [
        ("Ada Lovelace", "AdaL99", "1", "1", "7", "3", "1")
    ]
    # the GitHub login, ignoring case, selects all of them
    assert select("ADAL99")[0] == ("adal99", "AdaL99", "4", "7", "7", "3", "1")
    assert select("bob@example.com") == [
        ("Bob Builder", "bobb", "1", "1", "2", "1", "1")
    ]
    assert select("Carol") == [("carol", "carol", "0", "0", "2", "2", "0")]
    assert select("Dan") == [("Dan", "", "1", "2", "0", "0", "0")]
    assert select("nobody") == []


def test_clean_keeps_rows_with_pull_requests(world, work, monkeypatch, capsys):
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-c")
    # Erin has neither; carol has pull requests but no human messages
    assert [r["username"] for r in table(out)] == [
        "adal99",
        "Bob Builder",
        "carol",
        "Dan",
    ]


def test_session_rows_list_the_pull_requests_they_cover(
    world, work, monkeypatch, capsys
):
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-a", "session")
    assert out.splitlines()[0] == ",".join(SESSION_FIELDNAMES + ["pull_requests"])
    assert rows_of(out, "username", "session_id", "pull_requests") == [
        ("Ada Lovelace", "c4", "#3"),
        ("adal99", "c1", "#1"),
        ("adal99", "c2", "#2; #3"),  # one session, two pull requests
        ("adal99", "c3", "#4"),  # its branch was deleted after the PR
        ("Bob Builder", "b1", "#8"),
        ("Dan", "d1", ""),
        ("Erin", "e1", ""),
    ]
    # a session lists only the pull requests in the range
    out, _ = run(
        monkeypatch,
        capsys,
        work,
        "-r",
        URL,
        "-s",
        "03/06/2026",
        "-e",
        "03/31/2026",
        "-g",
        "-a",
        "session",
        "-u",
        "adal99",
    )
    assert rows_of(out, "session_id", "pull_requests")[:2] == [("c4", "#3"), ("c1", "")]


def test_developer_rows_sum_over_repositories(tmp_path, work, monkeypatch, capsys):
    build_world(tmp_path, monkeypatch, other=True)
    repofile = tmp_path / "repos.txt"
    repofile.write_text(f"{URL}\n{OTHER_URL}\n")
    out, _ = run(
        monkeypatch, capsys, work, "-rf", str(repofile), *FULL, "-g", "-a", "developer"
    )
    assert out.splitlines()[0] == ",".join(DEVELOPER_FIELDNAMES + list(PR_COLUMNS))
    rows = {r["username"]: r for r in table(out)}
    # carol: no transcript in acme/proj (2 PRs uncovered); in acme/other a
    # session of 2 messages on c-work covers #1, opened by 'Carol'
    carol = rows["carol"]
    assert (carol["github_username"], carol["sessions"], carol["repositories"]) == (
        "carol",
        "1",
        "2",
    )
    assert counts(carol) == ("3", "2", "0")
    assert carol["email"] == "cj@example.com"
    assert counts(rows["adal99"]) == ("7", "3", "1")
    assert rows["adal99"]["repositories"] == "1"
    assert set(rows) == {"adal99", "Bob Builder", "carol", "Dan", "Erin"}
    # the default output keeps a row per repository
    out, _ = run(monkeypatch, capsys, work, "-rf", str(repofile), *FULL, "-g", "-c")
    assert rows_of(out, "repository", "username") == [
        ("acme/proj", "adal99"),
        ("acme/proj", "Bob Builder"),
        ("acme/proj", "carol"),
        ("acme/proj", "Dan"),
        ("acme/other", "carol"),
    ]


# ─── When GitHub cannot be used ──────────────────────────────────────────────


def test_unavailable_repository_has_empty_columns(tmp_path, work, monkeypatch, capsys):
    build_world(
        tmp_path,
        monkeypatch,
        routes={
            "graphql:acme/proj": {"error": "gh: API rate limit exceeded (HTTP 403)\n"}
        },
    )
    out, err = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g")
    assert "aistats: no GitHub statistics for https://github.com/acme/proj:" in err
    assert "rate limit" in err
    # Ada's two git names are not combined: no GitHub user is known
    assert summary(out)[:2] == [
        ("Ada Lovelace", "", "1", "1", "", "", ""),
        ("adal99", "", "3", "6", "", "", ""),
    ]
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-f", "json")
    row = json.loads(out)[1]
    assert row["github_username"] is None
    assert [row[c] for c in PR_COLUMNS] == [None, None, None]
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-a", "session")
    assert {r["pull_requests"] for r in table(out)} == {""}
    out, _ = run(
        monkeypatch, capsys, work, "-r", URL, *FULL, "-g", "-a", "developer", "-c"
    )
    assert [counts(r) for r in table(out)] == [("", "", "")] * 4


def test_repository_not_on_github(tmp_path, work, monkeypatch, capsys):
    remote = Remote(tmp_path, "acme", "local")
    remote.commit(
        "main",
        fx.saved(
            "Dan", "claude", "d1", "main", prompts(2, 1), *DAN, "2026-03-20T00:00:00Z"
        ),
    )
    calls = install_fake_gh(tmp_path, monkeypatch, {})
    out, err = run(monkeypatch, capsys, work, "-r", remote.path, *FULL, "-g")
    assert f"no GitHub statistics for {remote.path}: not a github.com repository" in err
    assert summary(out) == [("Dan", "", "1", "1", "", "", "")]
    assert calls() == [["auth", "status"]]


def test_gh_not_signed_in(world, work, monkeypatch, capsys, tmp_path):
    (tmp_path / "unsigned").mkdir()
    calls = install_fake_gh(tmp_path / "unsigned", monkeypatch, auth_ok=False)
    out, err, code = run(monkeypatch, capsys, work, "-r", URL, "-g", ok=False)
    assert code == 1 and out == ""
    assert err.strip() == (
        "aistats: --github needs the GitHub CLI (gh) to be signed in. "
        "Run 'gh auth login', or run without --github."
    )
    assert calls() == [["auth", "status"]]
    assert not (work / "repos").exists()  # checked before cloning


def test_gh_not_installed(work, monkeypatch, capsys, tmp_path):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    out, err, code = run(monkeypatch, capsys, work, "-r", URL, "-g", ok=False)
    assert code == 1 and out == ""
    assert err.startswith("aistats: --github needs the GitHub CLI (gh), which is not")


# ─── Without --github ────────────────────────────────────────────────────────

# the output of aistats before --github existed, for the world above
BEFORE = """\
repository,username,email,github_username,sessions,active_days,human_messages,human_words,interruptions,rejections,manual_approvals,tool_calls,agent_breaches
acme/proj,Ada Lovelace,111+adal99@users.noreply.github.com,,1,1,1,2,0,0,0,0,0
acme/proj,adal99,ada@example.com,,3,3,6,12,0,0,0,0,0
acme/proj,Bob Builder,bob@example.com,,1,1,1,2,0,0,0,0,0
acme/proj,Dan,dan@example.com,,1,1,2,4,0,0,0,0,0
acme/proj,Erin,erin@example.com,,0,0,0,0,0,0,0,0,0
"""


def test_without_github_nothing_changes(world, work, monkeypatch, capsys):
    _remote, calls = world
    out, err = run(monkeypatch, capsys, work, "-r", URL, *FULL)
    assert out == BEFORE and err == ""
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-a", "developer")
    assert out.splitlines()[0] == ",".join(DEVELOPER_FIELDNAMES)
    assert "prs_opened" not in out and "carol" not in out
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "-a", "session")
    assert out.splitlines()[0] == ",".join(SESSION_FIELDNAMES)
    # --min-messages alone changes nothing, and GitHub is never asked
    out, _ = run(monkeypatch, capsys, work, "-r", URL, *FULL, "--min-messages", "5")
    assert out == BEFORE
    assert calls() == []
