"""Tests for AI-2, AI-3 and AI-4: reading one session's transcript."""

import datetime
import json
import time
from collections import Counter

import pytest

import ai_fixtures as fx
from gitlogstats.transcript_parsers import (
    APPROVE,
    BREACH,
    HUMAN,
    INTERRUPT,
    REJECT,
    TOOL,
    parse_claude,
    parse_codex,
    parse_copilot,
    parse_timestamp,
)


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    """Read times as UTC, so the days in the fixtures are the local days."""
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset is not available on this platform")
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def totals(parsed):
    """The counts of a Parsed in the shape of the expected-count dicts."""
    kinds = Counter(event.kind for event in parsed.events)
    humans = [e for e in parsed.events if e.kind == HUMAN]
    return dict(
        active_days=len({e.when.date() for e in humans}),
        human_messages=len(humans),
        human_words=sum(e.value for e in humans),
        interruptions=kinds[INTERRUPT],
        rejections=kinds[REJECT],
        manual_approvals=kinds[APPROVE],
        tool_calls=kinds[TOOL],
        agent_breaches=kinds[BREACH],
    )


def expected(counts):
    return {k: v for k, v in counts.items() if k != "sessions"}


# ─── Timestamps ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "value, result",
    [
        ("2026-03-02T09:00:00Z", datetime.datetime(2026, 3, 2, 9, 0)),
        (
            "2026-03-02T09:00:00.123456789Z",
            datetime.datetime(2026, 3, 2, 9, 0, 0, 123456),
        ),
        ("2026-03-02T09:00:00.5+00:00", datetime.datetime(2026, 3, 2, 9, 0, 0, 500000)),
        ("2026-03-02T09:00:00+02:00", datetime.datetime(2026, 3, 2, 7, 0)),
        ("2026-03-02T09:00:00-0530", datetime.datetime(2026, 3, 2, 14, 30)),
        ("2026-03-02T09:00:00+02", datetime.datetime(2026, 3, 2, 7, 0)),
        ("2026-03-02 09:00:00", datetime.datetime(2026, 3, 2, 9, 0)),  # no zone: UTC
        (1772442000, datetime.datetime(2026, 3, 2, 9, 0)),
        (1772442000000, datetime.datetime(2026, 3, 2, 9, 0)),
        ("yesterday", None),
        ("2026-13-45T00:00:00Z", None),
        (None, None),
        (True, None),
        ([], None),
        (1e30, None),
    ],
)
def test_parse_timestamp(value, result):
    assert parse_timestamp(value) == result


def test_timestamps_become_local_time(monkeypatch):
    """The same conversion as git's --date=format-local: to the local zone."""
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    assert parse_timestamp("2026-03-03T03:00:00Z") == datetime.datetime(
        2026, 3, 2, 19, 0
    )
    monkeypatch.setenv("TZ", "Pacific/Auckland")
    time.tzset()
    assert parse_timestamp("2026-03-03T03:00:00Z") == datetime.datetime(
        2026, 3, 3, 16, 0
    )


# ─── Claude Code ─────────────────────────────────────────────────────────────


def test_claude_core_counts():
    parsed = parse_claude(fx.claude_core())
    assert totals(parsed) == expected(fx.CLAUDE_CORE)
    assert parsed.first == datetime.datetime(2026, 3, 2, 9, 0)
    assert parsed.last == datetime.datetime(2026, 3, 4, 10, 5)


def human_counts(records):
    parsed = parse_claude(records)
    return [e.value for e in parsed.events if e.kind == HUMAN]


@pytest.mark.parametrize(
    "record, words",
    [
        (fx.c_user(fx.ts(2), "one two three"), [3]),
        (
            fx.c_user(
                fx.ts(2),
                [{"type": "text", "text": "a b"}, {"type": "text", "text": "c"}],
            ),
            [3],
        ),
        (
            fx.c_user(
                fx.ts(2), "x <system-reminder>\nmany\nwords\n</system-reminder> y"
            ),
            [2],
        ),
        # each exclusion, alone
        (fx.c_user(fx.ts(2), "<system-reminder>only</system-reminder>"), []),
        (fx.c_user(fx.ts(2), "   \n "), []),
        (fx.c_user(fx.ts(2), []), []),
        (fx.c_user(fx.ts(2), [{"type": "image"}]), []),
        (fx.c_user(fx.ts(2), "<task-notification>done</task-notification>"), []),
        (fx.c_user(fx.ts(2), "<local-command-stdout>x</local-command-stdout>"), []),
        (fx.c_user(fx.ts(2), "<local-command-caveat>x</local-command-caveat>"), []),
        (fx.c_user(fx.ts(2), "[Request interrupted by user]"), []),
        (fx.c_user(fx.ts(2), "[Request interrupted by user for tool use]"), []),
        (
            fx.c_user(
                fx.ts(2), "This session is being continued from a previous conversation"
            ),
            [],
        ),
        (fx.c_user(fx.ts(2), "Stop hook feedback: keep going"), []),
        (fx.c_user(fx.ts(2), "typed by a person", isMeta=True), []),
        (fx.c_user(fx.ts(2), "typed by the main agent", isSidechain=True), []),
        (
            fx.c_user(
                fx.ts(2),
                [{"type": "tool_result", "tool_use_id": "t", "content": "a b"}],
            ),
            [],
        ),
        # a system reminder before an excluded text does not hide the exclusion
        (
            fx.c_user(
                fx.ts(2), "<system-reminder>r</system-reminder>\n<task-notification>x"
            ),
            [],
        ),
        # the same words, no longer at the start, are a human message
        (fx.c_user(fx.ts(2), "see <task-notification> in the log"), [5]),
        # slash commands
        (
            fx.c_user(
                fx.ts(2),
                "<command-name>/x</command-name><command-args>a b c</command-args>",
            ),
            [3],
        ),
        (fx.c_user(fx.ts(2), "<command-name>/x</command-name>"), [0]),
        # other record types are not human
        (
            {
                "type": "assistant",
                "timestamp": fx.ts(2),
                "message": {"content": "a b c"},
            },
            [],
        ),
        ({"type": "system", "timestamp": fx.ts(2), "content": "a b"}, []),
        ({"type": "user", "timestamp": fx.ts(2), "message": "not an object"}, []),
        ({"type": "user", "timestamp": fx.ts(2)}, []),
    ],
)
def test_claude_human_messages(record, words):
    assert human_counts([record]) == words


def test_claude_queued_commands():
    prompt = fx.c_queued(fx.ts(2, 1), "typed while busy")
    assert human_counts([prompt]) == [3]
    # a list of text blocks
    assert human_counts([fx.c_queued(fx.ts(2), [{"type": "text", "text": "a b"}])]) == [
        2
    ]
    # not human: a task notice, whatever its text; empty text; excluded text
    assert (
        human_counts([fx.c_queued(fx.ts(2), "typed", mode="task-notification")]) == []
    )
    assert human_counts([fx.c_queued(fx.ts(2), "  ")]) == []
    assert human_counts([fx.c_queued(fx.ts(2), "<task-notification>x")]) == []
    assert human_counts([fx.c_queued(fx.ts(2), "x", mode=None)]) == []
    # other attachments, and malformed ones
    other = fx.c_queued(fx.ts(2), "x")
    other["attachment"]["type"] = "file"
    assert human_counts([other, {"type": "attachment", "attachment": "text"}]) == []
    assert human_counts([{"type": "attachment", "timestamp": fx.ts(2)}]) == []


def test_claude_queued_prompt_uses_its_own_time():
    record = fx.c_queued(fx.ts(5), "typed while busy", attachment_time=fx.ts(4, 7))
    (event,) = parse_claude([record]).events
    assert event.when == datetime.datetime(2026, 3, 4, 7, 0)
    # without one, the record's time; a bad one is ignored too
    for attachment_time in (None, "not a time"):
        record = fx.c_queued(fx.ts(5), "typed", attachment_time=attachment_time)
        assert parse_claude([record]).events[0].when == datetime.datetime(2026, 3, 5)


def test_claude_interruptions():
    count = lambda records: sum(
        e.kind == INTERRUPT for e in parse_claude(records).events
    )
    assert count([fx.c_user(fx.ts(2), "[Request interrupted by user]")]) == 1
    assert (
        count([fx.c_user(fx.ts(2), "[Request interrupted by user for tool use]")]) == 1
    )
    assert (
        count([fx.c_user(fx.ts(2), "[Request interrupted by user]", isMeta=True)]) == 0
    )
    assert count([fx.c_user(fx.ts(2), "I [Request interrupted by user]")]) == 0
    assistant = {
        "type": "assistant",
        "timestamp": fx.ts(2),
        "message": {"content": "[Request interrupted by user]"},
    }
    assert count([assistant]) == 0


def test_claude_rejections_count_each_call_once():
    count = lambda records: sum(e.kind == REJECT for e in parse_claude(records).events)
    deny = {"decision": "reject", "source": "user_temporary"}
    assert count([fx.c_result(fx.ts(2), "a", fx.REFUSED)]) == 1  # the text alone
    assert count([fx.c_result(fx.ts(2), "a", "fine", permissionDecision=deny)]) == 1
    assert count([fx.c_result(fx.ts(2), "a", fx.REFUSED, permissionDecision=deny)]) == 1
    # the text and the permission record in two records, for one call
    assert (
        count(
            [
                fx.c_result(fx.ts(2), "a", fx.REFUSED),
                fx.c_result(fx.ts(2), "a", "x", permissionDecision=deny),
            ]
        )
        == 1
    )
    assert (
        count(
            [
                fx.c_result(fx.ts(2), "a", fx.REFUSED),
                fx.c_result(fx.ts(2), "b", fx.REFUSED),
            ]
        )
        == 2
    )
    # a refusal by configuration is not the human's
    auto = {"decision": "reject", "source": "config"}
    assert count([fx.c_result(fx.ts(2), "a", "fine", permissionDecision=auto)]) == 0
    # nor is a refusal by a saved rule
    saved = {"decision": "reject", "source": "user_permanent", "reasonType": "rule"}
    assert count([fx.c_result(fx.ts(2), "a", "fine", permissionDecision=saved)]) == 0
    # the result's content may be a list of text blocks
    block = fx.c_result(
        fx.ts(2), "a", [{"type": "text", "text": fx.REFUSED}, {"type": "image"}]
    )
    assert count([block]) == 1
    # a record with neither a result nor an id still counts, once per record
    bare = fx.c_user(fx.ts(2), [], permissionDecision=deny)
    assert count([bare, dict(bare)]) == 2  # no id: two different records


def test_claude_manual_approvals():
    def count(source, decision="accept", repeat=1, **more):
        answer = {"decision": decision, "source": source, **more}
        record = fx.c_result(fx.ts(2), "a", permissionDecision=answer)
        return sum(e.kind == APPROVE for e in parse_claude([record] * repeat).events)

    assert count("user_temporary") == 1
    assert count("user_permanent") == 1
    assert count("user_permanent", repeat=3) == 1  # the same call
    assert count("config") == 0
    assert count("user_temporary", decision="reject") == 0
    assert count("hook") == 0
    # answered by a saved rule, not by the person (shape seen in real sessions)
    assert count("user_permanent", reasonType="rule", ruleSource="userSettings") == 0
    assert count("user_temporary", reasonType="rule") == 0
    assert count("user_temporary", grantScope="once") == 1
    assert count("user_temporary", grantScope="session") == 1


def test_claude_tool_calls_and_breaches():
    def kinds(records):
        return Counter(e.kind for e in parse_claude(records).events)

    bash = fx.c_tool_use(fx.ts(2), "a", "Bash", "git rebase main")
    assert kinds([bash]) == {TOOL: 1, BREACH: 1}
    assert kinds(
        [fx.c_tool_use(fx.ts(2), "a", "Bash", "git rebase main", sidechain=True)]
    ) == {TOOL: 1, BREACH: 1}
    # a command that is not run by the Bash tool is not a shell command
    assert kinds([fx.c_tool_use(fx.ts(2), "a", "Write", "git rebase main")]) == {
        TOOL: 1
    }
    assert kinds([fx.c_tool_use(fx.ts(2), "a", "Bash")]) == {TOOL: 1}
    # two calls with different ids, and a call repeated
    assert kinds([bash, fx.c_tool_use(fx.ts(2), "b", "Bash", "ls"), bash])[TOOL] == 2
    # without ids every block is a call
    anonymous = fx.c_tool_use(fx.ts(2), None, "Read")
    anonymous["message"]["content"][0].pop("id")
    assert kinds([anonymous, anonymous])[TOOL] == 2
    # text blocks and a non-list content hold no call
    assert (
        kinds(
            [{"type": "assistant", "timestamp": fx.ts(2), "message": {"content": "x"}}]
        )
        == {}
    )


def test_records_without_times_follow_the_record_before():
    records = [
        fx.c_user(fx.ts(3, 5), "first words here"),
        {"type": "user", "message": {"content": "no time of its own"}},
        "not a record",
        7,
    ]
    parsed = parse_claude(records)
    assert [e.when for e in parsed.events] == [datetime.datetime(2026, 3, 3, 5)] * 2
    # with nothing before it, a record cannot be placed, so its events are dropped
    parsed = parse_claude([{"type": "user", "message": {"content": "no time"}}])
    assert parsed.events == [] and parsed.first is None and parsed.last is None


# ─── GitHub Copilot ──────────────────────────────────────────────────────────


def test_copilot_core_counts():
    parsed = parse_copilot(fx.copilot_core())
    assert totals(parsed) == expected(fx.COPILOT_CORE)
    assert parsed.last == datetime.datetime(2026, 3, 3, 12, 0)


def test_copilot_interruptions_are_unfinished_turns_except_the_last():
    start = lambda turn, n: fx.p_event(
        "assistant.turn_start", fx.ts(2, 1, n), turnId=turn
    )
    end = lambda turn, n: fx.p_event("assistant.turn_end", fx.ts(2, 1, n), turnId=turn)
    count = lambda records: sum(
        e.kind == INTERRUPT for e in parse_copilot(records).events
    )
    assert count([start("a", 0), end("a", 1)]) == 0
    assert count([start("a", 0)]) == 0  # the last turn may still be running
    assert count([start("a", 0), start("b", 1)]) == 1
    assert count([start("a", 0), start("b", 1), end("b", 2)]) == 1
    assert (
        count([start("a", 0), end("a", 1), start("b", 2), start("c", 3), start("d", 4)])
        == 2
    )
    assert count([start("b", 1), end("b", 2), end("a", 0), start("a", 0)]) == 0
    # the time of an interruption is the start of its turn
    (event,) = parse_copilot([start("a", 7), start("b", 9)]).events
    assert event.when == datetime.datetime(2026, 3, 2, 1, 7)


def test_copilot_human_messages_and_tools():
    kinds = lambda records: Counter(e.kind for e in parse_copilot(records).events)
    message = lambda content: fx.p_event("user.message", fx.ts(2), content=content)
    assert kinds([message("a b")]) == {HUMAN: 1}
    assert kinds([message(""), message(" \n"), message(None), message(["a"])]) == {}
    assert kinds([{"type": "user.message", "timestamp": fx.ts(2), "data": "x"}]) == {}
    # only run_in_terminal runs shell commands
    tool = lambda name, arguments: fx.p_tool(fx.ts(2), name, arguments)
    assert kinds([tool("run_in_terminal", {"command": "git rebase x"})]) == {
        TOOL: 1,
        BREACH: 1,
    }
    assert kinds([tool("read_file", {"command": "git rebase x"})]) == {TOOL: 1}
    assert kinds([tool("run_in_terminal", '{"command": "git rebase x"}')]) == {
        TOOL: 1,
        BREACH: 1,
    }
    assert kinds([tool("run_in_terminal", "[1]")]) == {TOOL: 1}
    assert kinds([tool("run_in_terminal", None)]) == {TOOL: 1}


# ─── OpenAI Codex ────────────────────────────────────────────────────────────


def test_codex_legacy_counts():
    parsed = parse_codex(fx.codex_legacy())
    assert totals(parsed) == expected(fx.CODEX_LEGACY)


def test_codex_item_completed_messages():
    parsed = parse_codex(fx.codex_items())
    # the message as an item counts once; so do neither the model's copy of it,
    # the agent's own message nor a blank one
    assert totals(parsed) == dict(
        active_days=1,
        human_messages=1,
        human_words=4,
        interruptions=0,
        rejections=0,
        manual_approvals=0,
        tool_calls=1,
        agent_breaches=0,
    )


def test_codex_falls_back_to_model_messages_and_skips_injected_context():
    parsed = parse_codex(fx.codex_fallback())
    assert [(e.kind, e.value) for e in parsed.events] == [(HUMAN, 3)]
    assert parsed.first == datetime.datetime(2026, 3, 12, 14, 0)


def test_codex_never_counts_both_forms():
    legacy = fx.x_record("event_msg", fx.ts(2), type="user_message", message="a b")
    model = fx.x_message(fx.ts(2), "user", "c d e")
    assert [e.value for e in parse_codex([model, legacy, model]).events] == [2]
    assert [e.value for e in parse_codex([model, model]).events] == [3, 3]
    # a blank event message still makes the file one with event messages
    blank = fx.x_record("event_msg", fx.ts(2), type="user_message", message=" ")
    assert parse_codex([blank, model]).events == []


@pytest.mark.parametrize(
    "item, words",
    [
        ({"type": "UserMessage", "content": [{"type": "text", "text": "a b c"}]}, 3),
        ({"type": "user_message", "message": "a b"}, 2),
        ({"type": "UserMessage", "text": "a"}, 1),
        (
            {
                "type": "UserMessage",
                "content": [{"type": "image"}, "x", {"text": "a b"}],
            },
            2,
        ),
        ({"type": "UserMessage"}, None),
        ({"type": "UserMessage", "content": 5}, None),
        ({"type": "Reasoning", "content": "a b"}, None),
        ("a b", None),
    ],
)
def test_codex_item_shapes(item, words):
    record = fx.x_record("event_msg", fx.ts(2), type="item_completed", item=item)
    values = [e.value for e in parse_codex([record]).events]
    assert values == ([] if words is None else [words])


def test_codex_interruptions_and_tool_calls():
    kinds = lambda records: Counter(e.kind for e in parse_codex(records).events)
    aborted = lambda reason: fx.x_record(
        "event_msg", fx.ts(2), type="turn_aborted", reason=reason
    )
    assert kinds([aborted("interrupted")]) == {INTERRUPT: 1}
    assert kinds([aborted("replaced"), aborted(None)]) == {}
    call = lambda payload: fx.x_record("response_item", fx.ts(2), **payload)
    assert kinds(
        [
            call(
                {
                    "type": "function_call",
                    "name": "shell",
                    "arguments": '{"command": ["git", "rebase"]}',
                }
            )
        ]
    ) == {TOOL: 1, BREACH: 1}
    assert kinds(
        [
            call(
                {
                    "type": "function_call",
                    "name": "shell",
                    "arguments": '{"command": "git rebase"}',
                }
            )
        ]
    ) == {TOOL: 1, BREACH: 1}
    assert kinds(
        [
            call(
                {
                    "type": "function_call",
                    "name": "container.exec",
                    "arguments": {"cmd": "git rebase"},
                }
            )
        ]
    ) == {TOOL: 1, BREACH: 1}
    assert kinds(
        [call({"type": "local_shell_call", "action": {"command": ["git", "rebase"]}})]
    ) == {TOOL: 1, BREACH: 1}
    assert kinds([call({"type": "local_shell_call", "action": "x"})]) == {TOOL: 1}
    assert kinds([call({"type": "local_shell_call"})]) == {TOOL: 1}
    assert kinds(
        [call({"type": "custom_tool_call", "name": "shell", "input": "git rebase"})]
    ) == {TOOL: 1}
    assert kinds(
        [
            call(
                {
                    "type": "function_call",
                    "name": "other",
                    "arguments": '{"command": "git rebase"}',
                }
            )
        ]
    ) == {TOOL: 1}
    assert kinds(
        [call({"type": "function_call", "name": "shell", "arguments": "[]"})]
    ) == {TOOL: 1}
    assert kinds(
        [call({"type": "function_call", "name": "shell", "arguments": 7})]
    ) == {TOOL: 1}
    assert kinds(
        [call({"type": "function_call", "name": "shell", "arguments": "{}"})]
    ) == {TOOL: 1}
    assert kinds([call({"type": "message", "role": "assistant", "content": "x"})]) == {}
    # records of an unexpected shape are skipped
    assert (
        kinds([{"type": "event_msg", "payload": "x"}, {"type": "response_item"}, "x"])
        == {}
    )
