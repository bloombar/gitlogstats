"""Tests for AI-6: shell commands that break the course's git conventions."""

import pytest

from gitlogstats.breaches import is_breach, split_commands

BREACHES = [
    # forced pushes, in every spelling
    "git push --force",
    "git push -f origin work",
    "git push origin work --force-with-lease",
    "git push --force-with-lease=work:abc origin work",
    "git push -fu origin work",
    "git push origin +work",
    "git push --force-if-includes origin work",
    # rebasing
    "git rebase main",
    "git rebase -i HEAD~3",
    "git -C sub rebase --continue",
    # skipping hooks
    "git commit --no-verify -m msg",
    "git commit -n -m msg",
    "git commit -anm msg",
    "git commit -m msg -n",
    "git push --no-verify",
    "git merge --no-verify x",
    "git config core.hooksPath /dev/null",
    "git config --global core.hooksPath .githooks",
    "git config core.hookspath=x",
    "git -c core.hooksPath=/dev/null commit -m x",
    # explicit pushes to the default branch
    "git push origin main",
    "git push origin master",
    "git push -u origin main",
    "git push origin HEAD:main",
    "git push origin work:refs/heads/master",
    "git push origin :main",
    "git push -o ci.skip origin main",
    # compound commands are checked part by part
    "cd app && git push --force",
    "npm test; git rebase main",
    "git status | cat && git push origin main",
    "ls & git rebase main",
    "git status\ngit rebase main",
    "(git push -f)",
    # leading assignments, wrappers and full paths
    "GIT_TRACE=1 git rebase main",
    "sudo git push -f",
    "env -i A=1 git rebase main",
    "/usr/bin/git rebase main",
    # inside a shell -c script
    'bash -lc "git push -f origin x"',
    "sh -c 'cd x && git rebase main'",
    # a quote that never closes is still read, part by part
    "git rebase main 'unclosed",
]

CLEAN = [
    "",
    "ls -la",
    "git status",
    "git push",
    "git push origin work",
    "git push -u origin feature/x",
    "git push --dry-run origin work",
    "git push -o main origin work",  # main is an option's value
    "git pull --rebase",
    "git commit -m 'fix rebase of the push -f logic'",
    "git commit -mn",  # the message "n"
    "git commit -m -n",  # the message "-n"
    "git commit -am 'add -n option'",
    "git commit -- -n",  # a file named -n
    "git commit --amend --no-edit",
    'echo "git push --force"',
    "echo git rebase main",
    "git config user.name x",
    "git config --get core.editor",
    "git config --get core.hooksPath",
    "git config --get-all core.hooksPath",
    "git config --unset core.hooksPath",
    "git config --list",
    "git config -l",
    "git -C repo status",
    "git",
    "git -c",
    "git log main..origin/main",
    "gitk --all",
    "grep -r 'git rebase' docs",
    "sudo",
    "git commit -m 'multi\nline git rebase message'",
    "bash script.sh",
    "bash -c",
    "python -c 'x'",
    'bash -c \'bash -c "bash -c \\"bash -c \\\\\\"git rebase x\\\\\\"\\""\'',
]


@pytest.mark.parametrize("command", BREACHES)
def test_breach(command):
    assert is_breach(command) is True


@pytest.mark.parametrize("command", CLEAN)
def test_not_a_breach(command):
    assert is_breach(command) is False


def test_argument_lists():
    assert is_breach(["git", "push", "origin", "main"])
    assert is_breach(["bash", "-lc", "git rebase main"])
    assert not is_breach(["git", "status"])
    assert not is_breach([])


@pytest.mark.parametrize("value", [None, 5, {"a": 1}])
def test_other_types_are_not_breaches(value):
    assert is_breach(value) is False


def test_split_commands():
    assert split_commands("a b && c;d | e") == [["a", "b"], ["c"], ["d"], ["e"]]
    # a line break inside quotes does not split
    assert split_commands("git commit -m 'x\ny'") == [["git", "commit", "-m", "x\ny"]]
    # an escaped quote does not start a quoted section
    assert split_commands("echo \\'a\nb") == [["echo", "'a"], ["b"]]
    # inside single quotes a backslash is only a backslash
    assert split_commands("echo 'a\\'\nb") == [["echo", "a\\"], ["b"]]
    assert split_commands('echo "a\\"b\nc"') == [["echo", 'a"b\nc']]
