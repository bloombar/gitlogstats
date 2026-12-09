"""AI-6: find shell commands run by an AI agent that break the course's git
conventions.

The conventions are: no forced pushes, no rebasing, no skipping git hooks
(``--no-verify``, ``core.hooksPath``) and no explicit pushes to the default
branch (``main`` or ``master``). Commands are read conservatively: they are
split into their simple commands (at ``&&``, ``||``, ``;``, ``|``, ``&`` and
line breaks outside quotes) and each one is checked on its own, so ``git`` in
the text of an ``echo`` or a commit message is never mistaken for a command.
"""

import os
import re
import shlex

# commands that merely run another command; skipped to find the real one
WRAPPERS = {"sudo", "env", "command", "time", "nohup", "exec", "nice", "builtin"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
# the options of git itself that take their value as the next word
GIT_OPTIONS_WITH_VALUE = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--config-env",
    "--exec-path",
}
# options of git push that take their value as the next word
PUSH_OPTIONS_WITH_VALUE = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
# git config options that only read or remove a setting
READ_ONLY_CONFIG = ("--get", "--list", "-l", "--unset")
DEFAULT_BRANCHES = {"main", "master"}
ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SHELL_C_RE = re.compile(r"^-[A-Za-z]*c[A-Za-z]*$")
FALLBACK_SPLIT_RE = re.compile(r"&&|\|\||[;|&()\n]")


def _line_breaks_to_semicolons(command):
    """
    Turn the line breaks outside quotes into ';', which shlex would otherwise
    treat as plain spaces. Line breaks inside quotes (a multi-line commit
    message) and escaped ones are kept.
    @param command: a shell command line
    @returns: the same command, with unquoted line breaks replaced
    """
    out = []
    quote = None
    escaped = False
    for char in command:
        if escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif quote:
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == "\n":
            char = ";"
        out.append(char)
    return "".join(out)


def split_commands(command):
    """
    Split a shell command line into its simple commands, each a list of words.
    Uses shlex; a line shlex cannot read (an unbalanced quote) is split on the
    operators with plain whitespace splitting instead.
    @param command: a shell command line
    @returns: a list of word lists, empty ones left out
    """
    command = _line_breaks_to_semicolons(command)
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return [
            part.split() for part in FALLBACK_SPLIT_RE.split(command) if part.split()
        ]
    parts = [[]]
    for token in tokens:
        if all(char in ";&|()" for char in token):
            parts.append([])
        else:
            parts[-1].append(token)
    return [part for part in parts if part]


def _command_word(words):
    """
    The position of the command in a simple command, after any ``NAME=value``
    assignments and wrappers such as ``sudo`` or ``env``.
    @param words: the words of one simple command
    @returns: the index of the command word, or None if there is none
    """
    i = 0
    while i < len(words):
        word = words[i]
        if ASSIGNMENT_RE.match(word):
            i += 1
        elif os.path.basename(word) in WRAPPERS:
            i += 1
            # the wrapper's own options and assignments, e.g. `env -i A=1 git`
            while i < len(words) and (
                words[i].startswith("-") or ASSIGNMENT_RE.match(words[i])
            ):
                i += 1
        else:
            return i
    return None


# short options of git commit that take a value, so that any letters after
# them in the same word are the value, e.g. -mn is the message "n"
COMMIT_SHORT_WITH_VALUE = "mFcCt"


def _commit_skips_hooks(args):
    """
    Whether git commit's arguments include -n, the short form of --no-verify,
    alone or among other short options (e.g. -an).
    @param args: the words after ``commit``
    @returns: a bool
    """
    expects_value = False
    for arg in args:
        if expects_value:
            expects_value = False
            continue
        if arg == "--":
            return False
        if not arg.startswith("-") or arg.startswith("--"):
            continue
        for position, letter in enumerate(arg[1:], start=1):
            if letter == "n":
                return True
            if letter in COMMIT_SHORT_WITH_VALUE:
                # the value is the rest of this word, or the next word
                expects_value = position == len(arg) - 1
                break
    return False


def _git_breach(args):
    """
    Whether one git command breaks the conventions.
    @param args: the words after ``git``
    @returns: a bool
    """
    i = 0
    while i < len(args) and args[i].startswith("-"):
        option = args[i]
        if option == "-c" and i + 1 < len(args):
            # `git -c core.hooksPath=... commit` skips the hooks too
            if args[i + 1].lower().startswith("core.hookspath"):
                return True
        i += 2 if option in GIT_OPTIONS_WITH_VALUE else 1
    if i >= len(args):
        return False
    subcommand, rest = args[i], args[i + 1 :]
    if "--no-verify" in rest:
        return True
    if subcommand == "commit" and _commit_skips_hooks(rest):
        return True
    if subcommand == "rebase":
        return True
    if subcommand == "config":
        if any(arg.startswith(READ_ONLY_CONFIG) for arg in rest):
            return False  # reading or removing the setting is no breach
        return any(
            arg.lower() == "core.hookspath" or arg.lower().startswith("core.hookspath=")
            for arg in rest
        )
    if subcommand == "push":
        return _push_breach(rest)
    return False


def _push_breach(args):
    """
    Whether the arguments of ``git push`` force the push or push to the
    default branch.
    @param args: the words after ``git push``
    @returns: a bool
    """
    positional = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in PUSH_OPTIONS_WITH_VALUE:
            i += 2
            continue
        if arg == "--force" or arg.startswith(("--force-with-lease", "--force-if")):
            return True
        # -f, also in a cluster such as -fu
        if re.match(r"^-[A-Za-z]+$", arg) and "f" in arg:
            return True
        if not arg.startswith("-"):
            positional.append(arg)
        i += 1
    # the first word is the remote; the rest are refspecs such as main,
    # HEAD:main, refs/heads/main or +feature (a forced update)
    for refspec in positional[1:]:
        if refspec.startswith("+"):
            return True
        target = refspec.rsplit(":", 1)[-1]
        if target.startswith("refs/heads/"):
            target = target[len("refs/heads/") :]
        if target in DEFAULT_BRANCHES:
            return True
    return False


def _words_breach(words, depth=0):
    """
    Whether one simple command breaks the conventions, looking inside
    ``bash -c "..."`` as well.
    @param words: the words of one simple command
    @param depth: how deep inside shell -c scripts this is (bounded)
    @returns: a bool
    """
    start = _command_word(words)
    if start is None:
        return False
    name = os.path.basename(words[start])
    if name == "git":
        return _git_breach(words[start + 1 :])
    if name in SHELLS and depth < 3:
        for i in range(start + 1, len(words) - 1):
            if SHELL_C_RE.match(words[i]):
                return is_breach(words[i + 1], depth + 1)
    return False


def is_breach(command, depth=0):
    """
    AI-6: whether an agent's shell command breaks the git conventions. A
    command counts once, however many of its parts break them.
    @param command: the command, as a string or a list of words (argv)
    @param depth: how deep inside shell -c scripts this is (bounded)
    @returns: a bool
    """
    if isinstance(command, (list, tuple)):
        words = [str(word) for word in command]
        return _words_breach(words, depth)
    if not isinstance(command, str):
        return False
    return any(_words_breach(words, depth) for words in split_commands(command))
