"""Join an aistats CSV and a gitlogstats --github CSV into one CSV.

Used by ai-assignment-stats.sh. Both inputs have one row per developer per
repository. The output has one row per developer per repository too, with
the identity columns, every aistats count, and the GitHub collaboration and
conduct columns of gitlogstats. The git commit, line and file counts of
gitlogstats are left out on purpose: when AI agents write the code, those
counts measure the agents, not the students.

A developer is matched by the same key score-developers.ipynb uses: the
GitHub username, lower-cased and trimmed, or the git username when there is
no GitHub username. An aistats row with no GitHub username whose git username
is exactly the git username of one gitlogstats row in the same repository is
matched to that row. A developer found by only one of the two tools gets 0
for the other tool's counts. Rows with the same key in the same repository on
one side are added together.

Usage:
    python join-ai-stats.py AISTATS_CSV GITLOGSTATS_CSV > joined.csv
"""

import csv
import sys

# the identity columns, first in the output
IDENTITY_COLUMNS = ["username", "email", "github_username", "repository"]
# the gitlogstats columns kept: GitHub collaboration and conduct only
GITLOGSTATS_COLUMNS = [
    "prs_merged",
    "prs_closed_unmerged",
    "prs_self_merged",
    "pushes_to_default",
    "web_commits",
    "reviews_given",
    "reviews_with_comments",
]


def developer_key(row):
    """
    @param row: a CSV row (dict)
    @returns: the developer's key: GitHub username, else git username,
        lower-cased and trimmed
    """
    name = (row.get("github_username") or "").strip() or row.get("username") or ""
    return name.strip().lower()


def add_counts(total, row, columns):
    """
    Add the counts of `row` to `total`, column by column. A blank cell means
    unknown (e.g. GitHub could not be asked); it stays blank only while every
    added cell is blank.
    @param total: the running totals (dict), changed in place
    @param row: a CSV row (dict)
    @param columns: the count columns to add
    """
    for column in columns:
        value = (row.get(column) or "").strip()
        if value == "":
            total.setdefault(column, "")
        else:
            total[column] = (int(total.get(column) or 0)) + int(float(value))


def group_rows(rows, columns):
    """
    One entry per (developer key, repository), with the counts added up.
    @param rows: CSV rows (dicts)
    @param columns: the count columns to add
    @returns: dict from (key, repository) to a dict of identity and counts
    """
    groups = {}
    for row in rows:
        entry = groups.setdefault(
            (developer_key(row), row["repository"]),
            {
                "username": row.get("username", ""),
                "email": row.get("email") or row.get("git_email") or "",
                "github_username": (row.get("github_username") or "").strip(),
                "repository": row["repository"],
            },
        )
        add_counts(entry, row, columns)
    return groups


def match_by_git_username(ai_groups, git_groups):
    """
    Re-key an aistats entry that has no GitHub username to the gitlogstats
    entry of the same repository whose git username is exactly its own, when
    there is exactly one such entry, so a student aistats could not match to a
    GitHub user still gets one row.
    @param ai_groups: the output of group_rows for aistats, changed in place
    @param git_groups: the output of group_rows for gitlogstats
    """
    for (key, repository), entry in list(ai_groups.items()):
        if entry["github_username"]:
            continue
        matches = [
            git_key
            for git_key, git_entry in git_groups.items()
            if git_key[1] == repository
            and git_entry["username"] == entry["username"]
            and git_key != (key, repository)
        ]
        if len(matches) == 1 and matches[0] not in ai_groups:
            ai_groups[matches[0]] = ai_groups.pop((key, repository))


def join(ai_rows, ai_columns, git_rows):
    """
    @param ai_rows: the aistats rows (dicts)
    @param ai_columns: the aistats CSV header, in order
    @param git_rows: the gitlogstats --github rows (dicts)
    @returns: (output header, output rows)
    """
    ai_counts = [c for c in ai_columns if c not in IDENTITY_COLUMNS]
    git_counts = list(GITLOGSTATS_COLUMNS)
    # prs_opened comes from aistats; only an aistats without it (an older
    # version) takes it from gitlogstats instead
    if "prs_opened" not in ai_counts:
        git_counts.insert(0, "prs_opened")

    ai_groups = group_rows(ai_rows, ai_counts)
    git_groups = group_rows(git_rows, git_counts)
    match_by_git_username(ai_groups, git_groups)

    header = IDENTITY_COLUMNS + ai_counts + git_counts
    rows = []
    for key in sorted(set(ai_groups) | set(git_groups)):
        ai_entry = ai_groups.get(key, {})
        git_entry = git_groups.get(key, {})
        row = {}
        for column in IDENTITY_COLUMNS:
            row[column] = ai_entry.get(column) or git_entry.get(column) or ""
        for column in ai_counts:
            row[column] = ai_entry.get(column, 0)
        for column in git_counts:
            row[column] = git_entry.get(column, 0)
        rows.append(row)
    return header, rows


def read_csv(path):
    """
    @param path: a CSV file with a header row
    @returns: (header, rows as dicts)
    """
    with open(path, newline="", encoding="utf8") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def main(argv):
    """
    Print the joined CSV of the two CSV files named in argv.
    @param argv: [AISTATS_CSV, GITLOGSTATS_CSV]
    """
    if len(argv) != 2:
        sys.exit("usage: join-ai-stats.py AISTATS_CSV GITLOGSTATS_CSV")
    ai_columns, ai_rows = read_csv(argv[0])
    git_columns, git_rows = read_csv(argv[1])
    for name, columns, needed in [
        ("aistats", ai_columns, ["username", "repository"]),
        ("gitlogstats", git_columns, ["username", "repository"] + GITLOGSTATS_COLUMNS),
    ]:
        missing = [c for c in needed if c not in columns]
        if missing:
            sys.exit(f"join-ai-stats.py: the {name} CSV has no {', '.join(missing)}")
    header, rows = join(ai_rows, ai_columns, git_rows)
    writer = csv.DictWriter(sys.stdout, fieldnames=header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1:])
