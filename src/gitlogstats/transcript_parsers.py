"""AI-2, AI-3, AI-4: read the saved transcript of one AI agent session.

Each parser is a pure function over the parsed records of a transcript (an
iterable of dicts) and returns a Parsed: the timestamped events that the
engagement statistics count (AI-5). A metric a tool does not record yields no
events, so it counts as 0. Records of an unexpected shape are skipped, never
fatal.
"""

import datetime
import json
import re
from collections import namedtuple

from .breaches import is_breach

# the kinds of event
HUMAN = "human"  # a prompt typed by the human; the value is its word count
INTERRUPT = "interrupt"  # the human stopped the agent mid-turn
REJECT = "reject"  # the human refused a tool call
APPROVE = "approve"  # the human approved a tool call when asked
TOOL = "tool"  # a tool call by an agent
BREACH = "breach"  # an agent shell command that breaks the git conventions

# an event: when it happened (a naive local datetime), its kind and its value
Event = namedtuple("Event", ["when", "kind", "value"])
# the result of parsing a transcript: its events, and the first and last moments
# of any record (naive local datetimes, None for a transcript without times)
Parsed = namedtuple("Parsed", ["events", "first", "last"])

TIMESTAMP_RE = re.compile(
    r"^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:\.(\d+))?"
    r"(Z|[+-]\d\d(?::?\d\d)?)?$"
)


def parse_timestamp(value):
    """
    Read a record's timestamp as a naive local datetime, the way git log
    --date=format-local shows commit times, so the date range (FILT-9) means
    the same here. ISO 8601 text is accepted, with a 'Z' or numeric offset (a
    time without one is taken as UTC), and so is a number of seconds or
    milliseconds since 1970.
    @param value: a string or number
    @returns: a naive datetime in the local time zone, or None if unreadable
    """
    zone = datetime.timezone.utc
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            seconds = value / 1000 if value > 1e11 else value
            moment = datetime.datetime.fromtimestamp(seconds, zone)
        elif isinstance(value, str):
            match = TIMESTAMP_RE.match(value.strip())
            if not match:
                return None
            year, month, day, hour, minute, second = (
                int(g) for g in match.groups()[:6]
            )
            micro = int((match.group(7) or "0")[:6].ljust(6, "0"))
            offset = match.group(8)
            if offset and offset != "Z":
                digits = offset[1:].replace(":", "").ljust(4, "0")
                delta = datetime.timedelta(
                    hours=int(digits[:2]), minutes=int(digits[2:4])
                )
                zone = datetime.timezone(-delta if offset[0] == "-" else delta)
            moment = datetime.datetime(
                year, month, day, hour, minute, second, micro, tzinfo=zone
            )
        else:
            return None
        return moment.astimezone().replace(tzinfo=None)
    except (ValueError, OverflowError, OSError):
        return None


def count_words(text):
    """
    @param text: any text
    @returns: the number of whitespace-separated words in it
    """
    return len(text.split())


class _Collector:
    """Gathers the events of one transcript, in the order they occur, and the
    first and last moments of its records. A record without a time of its own
    is placed at the time of the record before it."""

    def __init__(self):
        self.events = []
        self.first = None
        self.last = None
        self._now = None

    def see(self, record_time):
        """
        Note a record's timestamp.
        @param record_time: the record's timestamp value, if it has one
        @returns: the moment to give the record's events, or None
        """
        moment = parse_timestamp(record_time)
        if moment is None:
            return self._now
        self._now = moment
        if self.first is None or moment < self.first:
            self.first = moment
        if self.last is None or moment > self.last:
            self.last = moment
        return moment

    def add(self, when, kind, value=1):
        """
        Add one event; one without a moment cannot be placed in a date range
        and is dropped.
        """
        if when is not None:
            self.events.append(Event(when, kind, value))

    def result(self):
        """@returns: the Parsed transcript."""
        return Parsed(self.events, self.first, self.last)


def _dicts(records):
    """@returns: only the records that are JSON objects"""
    return (record for record in records if isinstance(record, dict))


# ─── Claude Code (AI-2) ─────────────────────────────────────────────────────

SYSTEM_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)
COMMAND_NAME_RE = re.compile(r"<command-name>.*?</command-name>", re.DOTALL)
COMMAND_ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)
# text that is not typed by the human even though it arrives as a user message
CLAUDE_NOT_HUMAN_PREFIXES = (
    "<task-notification>",
    "<local-command-stdout>",
    "<local-command-caveat>",
    "[Request interrupted by user",
    "This session is being continued from a previous conversation",
    "Stop hook feedback:",
)
INTERRUPTED_PREFIX = "[Request interrupted by user"
CLAUDE_REJECTION_TEXT = "The user doesn't want to proceed with this tool use"
# a person's answer to a permission prompt is recorded with a source starting
# with "user"; a reasonType of "rule" means a saved rule (an earlier "always
# allow" or "allow for this session") answered it, which Claude Code also
# records with a user source
CLAUDE_USER_SOURCE_PREFIX = "user"
CLAUDE_RULE_REASON = "rule"


def _blocks(content):
    """@returns: the content blocks of a Claude message, as dicts"""
    if isinstance(content, list):
        return [block for block in content if isinstance(block, dict)]
    return []


def _claude_text(content):
    """
    The text of a message, without its system reminders.
    @param content: a string, or a list of content blocks
    @returns: the text, stripped, "" if none
    """
    if isinstance(content, str):
        text = content
    else:
        text = "\n".join(
            block["text"]
            for block in _blocks(content)
            if block.get("type") == "text" and isinstance(block.get("text"), str)
        )
    return SYSTEM_REMINDER_RE.sub("", text).strip()


def _claude_human_words(text):
    """
    The number of words of a human message, or None if the text is not
    something a human typed.
    @param text: the message text, from _claude_text
    @returns: a word count, or None
    """
    if not text or text.startswith(CLAUDE_NOT_HUMAN_PREFIXES):
        return None
    if COMMAND_NAME_RE.search(text):  # a slash command: only its arguments count
        args = COMMAND_ARGS_RE.search(text)
        return count_words(args.group(1)) if args else 0
    return count_words(text)


def _flatten(content):
    """@returns: all the text inside a tool result's content"""
    if isinstance(content, str):
        return content
    return "\n".join(
        block["text"]
        for block in _blocks(content)
        if isinstance(block.get("text"), str)
    )


def parse_claude(records):
    """
    AI-2: parse a Claude Code transcript.
    @param records: the parsed JSON records, in order
    @returns: a Parsed
    """
    out = _Collector()
    seen_tool_calls = set()
    rejected = set()
    approved = set()
    for number, record in enumerate(_dicts(records)):
        when = out.see(record.get("timestamp"))
        kind = record.get("type")
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if kind == "attachment":
            _claude_queued_prompt(out, record, when)
        elif kind == "assistant":
            for block in _blocks(content):
                if block.get("type") != "tool_use":
                    continue
                call_id = block.get("id")
                if call_id is not None:
                    if call_id in seen_tool_calls:
                        continue  # the same call written twice
                    seen_tool_calls.add(call_id)
                out.add(when, TOOL)
                command = (block.get("input") or {}).get("command")
                if block.get("name") == "Bash" and is_breach(command):
                    out.add(when, BREACH)
        elif kind == "user":
            _claude_user(out, record, content, when, number, rejected, approved)
    return out.result()


def _claude_queued_prompt(out, record, record_when):
    """
    A prompt the human typed while the agent was busy (AI-2).
    @param out: the _Collector
    @param record: an attachment record
    @param record_when: the record's own moment
    """
    attachment = record.get("attachment")
    if not isinstance(attachment, dict):
        return
    if attachment.get("type") != "queued_command":
        return
    if attachment.get("commandMode") != "prompt":
        return  # e.g. "task-notification": a background task, not the human
    words = _claude_human_words(_claude_text(attachment.get("prompt")))
    if words is not None:
        when = parse_timestamp(attachment.get("timestamp")) or record_when
        out.add(when, HUMAN, words)


def _claude_user(out, record, content, when, number, rejected, approved):
    """
    Count what a Claude user record holds: a human message, an interruption,
    a refused or manually approved tool call (AI-2).
    @param out: the _Collector
    @param record: a user record
    @param content: its message content
    @param when: its moment
    @param number: its position in the transcript, to tell calls apart
    @param rejected: the ids of the tool calls already counted as refused
    @param approved: the ids of the tool calls already counted as approved
    """
    blocks = _blocks(content)
    results = [block for block in blocks if block.get("type") == "tool_result"]
    result_ids = [block.get("tool_use_id") for block in results]
    key = tuple(result_ids) if result_ids else (record.get("uuid") or ("line", number))

    # a refused tool call, by the text of its result or by the permission record
    decision = record.get("permissionDecision")
    decision = decision if isinstance(decision, dict) else {}
    source = str(decision.get("source") or "")
    by_person = (
        source.startswith(CLAUDE_USER_SOURCE_PREFIX)
        and decision.get("reasonType") != CLAUDE_RULE_REASON
    )
    refused = any(
        CLAUDE_REJECTION_TEXT in _flatten(block.get("content")) for block in results
    ) or (decision.get("decision") == "reject" and by_person)
    if refused and key not in rejected:
        rejected.add(key)
        out.add(when, REJECT)
    if decision.get("decision") == "accept" and by_person and key not in approved:
        approved.add(key)
        out.add(when, APPROVE)

    if results or record.get("isMeta"):
        return
    text = _claude_text(content)
    if text.startswith(INTERRUPTED_PREFIX):
        out.add(when, INTERRUPT)
    if record.get("isSidechain"):
        return  # a subagent's prompt was written by the main agent
    words = _claude_human_words(text)
    if words is not None:
        out.add(when, HUMAN, words)


# ─── GitHub Copilot in VS Code (AI-3) ───────────────────────────────────────


def _copilot_command(arguments):
    """
    The shell command of a run_in_terminal call.
    @param arguments: the call's arguments: a dict, or JSON text of one
    @returns: the command, or None
    """
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return None
    if isinstance(arguments, dict):
        return arguments.get("command")
    return None


def parse_copilot(records):
    """
    AI-3: parse a GitHub Copilot (VS Code) transcript. Rejections and manual
    approvals are not recorded. An interruption is inferred: an assistant turn
    that starts and never ends, other than the last turn of the transcript,
    which may still have been running when the transcript was saved.
    @param records: the parsed JSON records, in order
    @returns: a Parsed
    """
    out = _Collector()
    turn_starts = []  # (turn id, moment) in order
    turn_ends = set()
    for record in _dicts(records):
        when = out.see(record.get("timestamp"))
        data = record.get("data")
        data = data if isinstance(data, dict) else {}
        kind = record.get("type")
        if kind == "user.message":
            content = data.get("content")
            if isinstance(content, str) and content.strip():
                out.add(when, HUMAN, count_words(content))
        elif kind == "assistant.turn_start":
            turn_starts.append((data.get("turnId"), when))
        elif kind == "assistant.turn_end":
            turn_ends.add(data.get("turnId"))
        elif kind == "tool.execution_start":
            out.add(when, TOOL)
            if data.get("toolName") == "run_in_terminal" and is_breach(
                _copilot_command(data.get("arguments"))
            ):
                out.add(when, BREACH)
    for turn_id, when in turn_starts[:-1]:
        if turn_id not in turn_ends:
            out.add(when, INTERRUPT)
    return out.result()


# ─── OpenAI Codex CLI (AI-4, experimental) ──────────────────────────────────

# context that Codex injects as user messages of its own
CODEX_NOT_HUMAN_PREFIXES = (
    "<environment_context>",
    "<user_instructions>",
    "<permissions instructions>",
    "# AGENTS.md instructions",
    "<user_shell_command>",
)
CODEX_TOOL_CALLS = {"function_call", "custom_tool_call", "local_shell_call"}
CODEX_SHELL_FUNCTIONS = {"shell", "exec_command", "shell_command", "container.exec"}


def _text_of(content):
    """
    The text in a Codex message's content, defensively.
    @param content: a string, or a list of blocks with a "text" value
    @returns: the text
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return ""


def _codex_user_item_text(item):
    """
    The text of a user message in an item_completed event.
    @param item: the event's item
    @returns: the text, or None if the item is not a user message
    """
    if not isinstance(item, dict):
        return None
    kind = str(item.get("type") or "").replace("_", "").lower()
    if kind != "usermessage":
        return None
    for key in ("content", "message", "text"):
        if key in item:
            return _text_of(item[key])
    return ""


def _codex_command(payload):
    """
    The shell command of a Codex tool call.
    @param payload: the payload of a response_item
    @returns: a string or list of words, or None if it is not a shell call
    """
    if payload.get("type") == "local_shell_call":
        action = payload.get("action")
        return action.get("command") if isinstance(action, dict) else None
    if payload.get("type") != "function_call":
        return None
    if payload.get("name") not in CODEX_SHELL_FUNCTIONS:
        return None
    arguments = payload.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return None
    if not isinstance(arguments, dict):
        return None
    return arguments.get("command") or arguments.get("cmd")


def parse_codex(records):
    """
    AI-4 (experimental): parse an OpenAI Codex CLI rollout. Rejections and
    manual approvals are not persisted. Human messages are read from the
    event messages when the file has any, and only otherwise from the model's
    user messages, so no message is counted twice.
    @param records: the parsed JSON records, in order
    @returns: a Parsed
    """
    out = _Collector()
    from_events = []  # (moment, words) of user_message / item_completed events
    from_response = []  # the same, from response_item messages
    for record in _dicts(records):
        when = out.see(record.get("timestamp"))
        payload = record.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        kind, subtype = record.get("type"), payload.get("type")
        if kind == "event_msg":
            text = None
            if subtype == "user_message":
                text = _text_of(payload.get("message"))
            elif subtype == "item_completed":
                text = _codex_user_item_text(payload.get("item"))
            if text is not None:
                from_events.append((when, count_words(text) if text.strip() else None))
            elif subtype == "turn_aborted" and payload.get("reason") == "interrupted":
                out.add(when, INTERRUPT)
        elif kind == "response_item":
            if subtype == "message" and payload.get("role") == "user":
                text = _text_of(payload.get("content")).strip()
                if text and not text.startswith(CODEX_NOT_HUMAN_PREFIXES):
                    from_response.append((when, count_words(text)))
            elif subtype in CODEX_TOOL_CALLS:
                out.add(when, TOOL)
                if is_breach(_codex_command(payload)):
                    out.add(when, BREACH)
    messages = from_events if from_events else from_response
    for when, words in messages:
        if words is not None:  # a blank message is not a human message
            out.add(when, HUMAN, words)
    return out.result()


PARSERS = {"claude": parse_claude, "copilot": parse_copilot, "codex": parse_codex}
