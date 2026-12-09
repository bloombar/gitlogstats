"""AI-1: read the AI agent transcripts that students saved in their repository.

A hook saves each session's transcript under ``ai/transcripts/``, as
``<git username>/<tool>/<session id>--<branch>.jsonl`` with a
``.meta.json`` beside it saying who saved it. The same session is saved on
every branch it is used on, so one session can have several copies. This
module finds the copies on every branch pushed to the remote, keeps the best
copy of each session (AI-7) and parses it with the tool's parser (AI-2 to
AI-4). Files are read with git itself; no branch is ever checked out.
"""

import datetime
import json
import re
import subprocess
from collections import namedtuple

from .transcript_parsers import PARSERS, parse_timestamp

TRANSCRIPT_DIR = "ai/transcripts"
REMOTE_PREFIX = "refs/remotes/origin/"

# one session, with who it belongs to (from its meta file) and what it contains
Session = namedtuple(
    "Session",
    [
        "tool",
        "session_id",
        "username",
        "email",
        "branches",  # where it was saved, from the meta files
        "parsed",  # the transcript_parsers.Parsed
    ],
)


class BranchNotFound(Exception):
    """The branch asked for with -b has not been pushed to the remote."""


def _git(repo_dir, *args):
    """
    Run a git command in a repository.
    @returns: the standard output, as bytes
    @raises subprocess.CalledProcessError: if git fails
    """
    return subprocess.run(
        ["git", "-C", repo_dir, *args], capture_output=True, check=True
    ).stdout


def remote_branches(repo_dir):
    """
    AI-1: the branches pushed to the remote, as the clone knows them.
    @param repo_dir: a clone
    @returns: the branch names, e.g. ['main', 'feature/x'], sorted
    """
    out = _git(repo_dir, "for-each-ref", "--format=%(refname)", REMOTE_PREFIX).decode(
        "utf-8", "replace"
    )
    names = [line[len(REMOTE_PREFIX) :] for line in out.splitlines() if line]
    return sorted(name for name in names if name != "HEAD")


def list_files(repo_dir, branch):
    """
    List the transcript files of one branch, at any depth under ai/transcripts.
    @param repo_dir: a clone
    @param branch: a branch name, without 'origin/'
    @returns: a list of (path, blob id)
    """
    out = _git(
        repo_dir,
        "ls-tree",
        "-r",
        "-z",
        REMOTE_PREFIX + branch,
        "--",
        TRANSCRIPT_DIR,
    ).decode("utf-8", "replace")
    files = []
    for entry in out.split("\0"):
        if not entry:
            continue
        info, _, path = entry.partition("\t")
        fields = info.split()
        if len(fields) == 3 and fields[1] == "blob":
            files.append((path, fields[2]))
    return files


def slug(text):
    """
    The folder name the hook gives a git user name.
    @param text: a git user name
    @returns: the name with every run of unsafe characters replaced by '-'
    """
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-") or "unknown"


def _user_folder(path):
    """
    @param path: a file path under ai/transcripts
    @returns: the student's folder name in it, or None if the path has none
        (ai/transcripts/<tool>/<file>)
    """
    parts = path.split("/")
    return parts[2] if len(parts) >= 5 else None


def _read_jsonl(data):
    """
    Parse the records of a transcript; a line that is not JSON is skipped.
    @param data: the file's bytes
    @returns: (the records, the number of lines skipped)
    """
    records, skipped = [], 0
    for line in data.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except ValueError:
            skipped += 1
    return records, skipped


def _candidates(repo_dir, branches, log):
    """
    Read every transcript file, with its meta file, on the given branches.
    @param repo_dir: a clone
    @param branches: the branch names to read
    @param log: a function that reports a diagnostic message
    @returns: a list of dicts, one per transcript file that can be used
    """
    blobs = {}  # a file kept on several branches is read once

    def read(blob):
        if blob not in blobs:
            blobs[blob] = _git(repo_dir, "cat-file", "blob", blob)
        return blobs[blob]

    found = []
    for branch in branches:
        files = dict(list_files(repo_dir, branch))
        log(f"{branch}: {len(files)} files under {TRANSCRIPT_DIR}")
        for path in sorted(files):
            if not path.endswith(".jsonl"):
                continue
            where = f"{branch}:{path}"
            meta_path = path[: -len(".jsonl")] + ".meta.json"
            meta = None
            if meta_path in files:
                try:
                    meta = json.loads(read(files[meta_path]).decode("utf-8", "replace"))
                except ValueError:
                    meta = None
            if not isinstance(meta, dict):
                log(f"skipped {where}: no readable meta file")
                continue
            folder = path.split("/")
            tool = meta.get("tool") or (folder[-2] if len(folder) >= 2 else None)
            if not isinstance(tool, str) or tool not in PARSERS:
                log(f"skipped {where}: unknown tool {tool!r}")
                continue
            name = str(meta.get("git_user_name") or "")
            owner = _user_folder(path)
            if owner is not None and owner != slug(name or "unknown-user"):
                log(
                    f"{where}: the folder '{owner}' does not match the meta file's "
                    f"git user name '{name}'; credited to '{name}'"
                )
            session_id = str(
                meta.get("session_id") or path.rsplit("/", 1)[-1].split("--")[0]
            )
            records, skipped = _read_jsonl(read(files[path]))
            if skipped:
                log(f"{where}: skipped {skipped} lines that are not JSON")
            copy = meta.get("copy")
            counted = copy.get("records") if isinstance(copy, dict) else None
            found.append(
                {
                    "tool": tool,
                    "session_id": session_id,
                    "meta": meta,
                    "records": records,
                    "saved": parse_timestamp(meta.get("last_saved")),
                    "size": counted if isinstance(counted, int) else len(records),
                    "branch": branch,
                    "where": where,
                }
            )
    return found


def _newest(copies):
    """
    AI-7: choose the copy of a session to read: the one saved last, and among
    those saved at the same time, the one with the most records.
    @param copies: the candidates for one session
    @returns: one of them
    """
    return max(
        copies,
        key=lambda c: (c["saved"] or datetime.datetime.min, c["size"], c["where"]),
    )


def load_sessions(repo_dir, branch=None, log=lambda message: None):
    """
    AI-1, AI-7: read every session saved in a repository, once each.
    @param repo_dir: a clone
    @param branch: read this branch only, if given; otherwise every branch
        pushed to the remote
    @param log: a function that reports a diagnostic message (-v)
    @returns: a list of Session
    @raises BranchNotFound: if the branch was asked for but is not on the remote
    """
    branches = remote_branches(repo_dir)
    if branch is not None:
        if branch not in branches:
            raise BranchNotFound(branch)
        branches = [branch]
    groups = {}
    for candidate in _candidates(repo_dir, branches, log):
        key = (candidate["tool"], candidate["session_id"])
        groups.setdefault(key, []).append(candidate)
    sessions = []
    for (tool, session_id), copies in sorted(groups.items()):
        chosen = _newest(copies)
        for other in copies:
            if other is not chosen:
                log(f"dropped duplicate {other['where']} of {chosen['where']}")
        names = []
        for copy in copies:
            listed = copy["meta"].get("branches")
            if isinstance(listed, list):
                names += [str(b) for b in listed]
        meta = chosen["meta"]
        sessions.append(
            Session(
                tool=tool,
                session_id=session_id,
                username=str(meta.get("git_user_name") or ""),
                email=str(meta.get("git_user_email") or ""),
                branches=sorted(set(names)) or sorted({c["branch"] for c in copies}),
                parsed=PARSERS[tool](chosen["records"]),
            )
        )
        log(f"read {chosen['where']} ({tool} session {session_id})")
    return sessions
