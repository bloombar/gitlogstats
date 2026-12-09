"""Synthetic AI agent transcripts for the aistats tests.

Each builder returns the records of one made-up session, in the structure the
real tools write. Every parsing rule of AI-2 to AI-4 has a record here, and the
expected counts are written by hand next to them. All times are UTC.
"""

import json


def ts(day, hour=0, minute=0, second=0, month=3, year=2026):
    """An ISO timestamp as the tools write them."""
    return f"{year}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}.000Z"


def lines(records):
    """The records as the text of a .jsonl file."""
    return "".join(json.dumps(record) + "\n" for record in records)


# ─── Claude Code ─────────────────────────────────────────────────────────────


def c_user(when, content, **extra):
    record = {
        "type": "user",
        "timestamp": when,
        "sessionId": "s",
        "isSidechain": False,
        "message": {"role": "user", "content": content},
    }
    record.update(extra)
    return record


def c_tool_use(when, tool_id, name, command=None, sidechain=False):
    block = {"type": "tool_use", "id": tool_id, "name": name, "input": {}}
    if command is not None:
        block["input"]["command"] = command
    return {
        "type": "assistant",
        "timestamp": when,
        "sessionId": "s",
        "isSidechain": sidechain,
        "message": {"role": "assistant", "content": [block]},
    }


def c_result(when, tool_id, text="ok", **extra):
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": text}
    return c_user(when, [block], **extra)


def c_queued(when, prompt, mode="prompt", attachment_time=None):
    attachment = {"type": "queued_command", "commandMode": mode, "prompt": prompt}
    if attachment_time:
        attachment["timestamp"] = attachment_time
    return {
        "type": "attachment",
        "timestamp": when,
        "sessionId": "s",
        "isSidechain": False,
        "attachment": attachment,
    }


REFUSED = (
    "The user doesn't want to proceed with this tool use. The tool use was rejected."
)

# Expected counts of claude_core(): the human messages and what else it holds.
CLAUDE_CORE = dict(
    sessions=1,
    active_days=3,  # human messages on March 2, 3 and 4
    human_messages=7,
    human_words=21,  # 5 + 3 + 2 + 4 + 0 + 4 + 3
    interruptions=2,
    rejections=3,
    manual_approvals=1,  # a1 only: a2 was answered by a saved rule
    tool_calls=6,
    agent_breaches=3,
)


def claude_core():
    """A Claude Code session with a record for every rule, March 2 to 4."""
    return [
        # human messages: a string (5 words) ...
        c_user(ts(2, 9, 0), "fix the login bug please"),
        # ... text blocks with an image and a block of only a system reminder (3)
        c_user(
            ts(2, 9, 1),
            [
                {"type": "text", "text": "add two tests"},
                {"type": "image", "source": {"type": "base64", "data": "x"}},
                {
                    "type": "text",
                    "text": "<system-reminder>ignore this reminder</system-reminder>",
                },
            ],
        ),
        # NOT human: only a system reminder; a background task notice; command
        # output and its caveat; a hook's feedback; a compaction summary; a meta
        # message; a subagent's prompt
        c_user(
            ts(2, 9, 2),
            "<system-reminder>Only a reminder here</system-reminder>",
        ),
        c_user(ts(2, 9, 3), "<task-notification>task one finished</task-notification>"),
        c_user(ts(2, 9, 4), "caveat text here", isMeta=True),
        c_user(
            ts(2, 9, 5),
            "This session is being continued from a previous conversation that ran "
            "out of context. Summary follows.",
        ),
        c_user(ts(2, 9, 6), "do the delegated thing", isSidechain=True),
        c_user(ts(2, 9, 7), "<local-command-stdout>output here</local-command-stdout>"),
        c_user(
            ts(2, 9, 8), "<local-command-caveat>do not respond</local-command-caveat>"
        ),
        c_user(ts(2, 9, 9), "Stop hook feedback: please keep going"),
        # a queued background-task notice is not human either
        c_queued(ts(2, 9, 10), "background work finished", mode="task-notification"),
        # tool calls: a forced push (breach), the same call written twice (once),
        # a status check, a Read, a subagent's rebase (breach), a harmless echo
        # of a breach, and a push to main inside a compound command (breach)
        c_tool_use(ts(2, 9, 11), "tu1", "Bash", "git push --force origin work"),
        c_tool_use(ts(2, 9, 11), "tu1", "Bash", "git push --force origin work"),
        c_tool_use(ts(2, 9, 12), "tu2", "Bash", "git status"),
        c_tool_use(ts(2, 9, 13), "tu3", "Read"),
        c_tool_use(ts(2, 9, 14), "tu4", "Bash", "git rebase -i main", sidechain=True),
        c_tool_use(ts(2, 9, 15), "tu5", "Bash", 'echo "git push -f"'),
        c_tool_use(ts(2, 9, 16), "tu6", "Bash", "git push origin main && ls"),
        {
            "type": "assistant",
            "timestamp": ts(2, 9, 17),
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "done"}],
            },
        },
        # refusals: text and permission record on one call (once); text alone;
        # a permission record alone; an automatic (config) refusal is not human
        c_result(
            ts(2, 9, 20),
            "r1",
            REFUSED,
            permissionDecision={"decision": "reject", "source": "user_temporary"},
        ),
        c_result(ts(2, 9, 21), "r2", REFUSED),
        c_user(
            ts(2, 9, 22),
            [],
            uuid="u3",
            permissionDecision={"decision": "reject", "source": "user_permanent"},
        ),
        c_result(
            ts(2, 9, 23),
            "r4",
            permissionDecision={"decision": "reject", "source": "config"},
        ),
        # approvals: answers to a prompt are manual; config and saved rules
        # are not; the same call written twice counts once
        c_result(
            ts(2, 9, 24),
            "a1",
            permissionDecision={"decision": "accept", "source": "user_temporary"},
        ),
        c_result(
            ts(2, 9, 25),
            "a2",
            permissionDecision={
                "decision": "accept",
                "source": "user_permanent",
                "reasonType": "rule",
            },
        ),
        c_result(
            ts(2, 9, 26),
            "a3",
            permissionDecision={"decision": "accept", "source": "config"},
        ),
        c_result(
            ts(2, 9, 27),
            "a1",
            permissionDecision={"decision": "accept", "source": "user_temporary"},
        ),
        # interruptions: both wordings; a meta record does not count
        c_user(
            ts(2, 9, 30), [{"type": "text", "text": "[Request interrupted by user]"}]
        ),
        c_user(ts(2, 9, 31), "[Request interrupted by user for tool use]"),
        c_user(ts(2, 9, 32), "[Request interrupted by user]", isMeta=True),
        # a system reminder inside a message is removed, leaving 2 words
        c_user(
            ts(3, 10, 0),
            "hello <system-reminder>noise noise noise</system-reminder> there",
        ),
        # slash commands: only the arguments are words (4), none for /clear (0)
        c_user(
            ts(3, 10, 1),
            "<command-message>review</command-message>\n<command-name>/review"
            "</command-name>\n<command-args>the diff of main</command-args>",
        ),
        c_user(
            ts(3, 10, 2),
            "<command-name>/clear</command-name>\n<command-args></command-args>",
        ),
        # a prompt typed while the agent was busy (4 words)
        c_queued(ts(3, 10, 3), "also check the docs", attachment_time=ts(3, 10, 3)),
        # and as a list of blocks, with no time of its own (3 words)
        c_queued(ts(4, 10, 0), [{"type": "text", "text": "queued list prompt"}]),
        {
            "type": "assistant",
            "timestamp": ts(4, 10, 5),
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "ok"}],
            },
        },
    ]


def claude_extra():
    """What Claude session c1 holds on feat, later: one more message (3 words)."""
    return [c_user(ts(6, 23, 30), "one more thing")]


def claude_small(when, text, tool_command=None):
    """A short Claude session: one message and, optionally, one Bash call."""
    records = [c_user(when, text)]
    if tool_command:
        records.append(c_tool_use(when, "t1", "Bash", tool_command))
    return records


# ─── GitHub Copilot ──────────────────────────────────────────────────────────


def p_event(kind, when, **data):
    return {"type": kind, "data": data, "id": "i", "parentId": None, "timestamp": when}


def p_tool(when, name, arguments):
    return p_event(
        "tool.execution_start",
        when,
        toolName=name,
        arguments=arguments,
        toolCallId="c",
    )


COPILOT_CORE = dict(
    sessions=1,
    active_days=2,
    human_messages=2,
    human_words=7,
    interruptions=1,
    rejections=0,
    manual_approvals=0,
    tool_calls=5,
    agent_breaches=3,
)


def copilot_core():
    """A Copilot session with a record for every rule, March 2 and 3."""
    return [
        p_event(
            "session.start", ts(2, 9, 30), sessionId="p1", producer="copilot-agent"
        ),
        p_event("user.message", ts(2, 9, 31), content="refactor the parser module"),
        p_event("assistant.turn_start", ts(2, 9, 31, 5), turnId="t1"),
        p_event("assistant.turn_end", ts(2, 9, 31, 10), turnId="t1"),
        p_event("user.message", ts(2, 9, 32), content="   "),  # blank: not human
        # tool calls: arguments as a dict and as JSON text, three breaches
        p_tool(
            ts(2, 9, 33), "run_in_terminal", {"command": "git push --force-with-lease"}
        ),
        p_tool(
            ts(2, 9, 34),
            "run_in_terminal",
            json.dumps({"command": "git commit --no-verify -m x"}),
        ),
        p_tool(ts(2, 9, 35), "read_file", {"filePath": "a.py"}),
        p_tool(ts(2, 9, 36), "run_in_terminal", {"command": "git push origin master"}),
        p_tool(ts(2, 9, 37), "run_in_terminal", "not json{"),
        # a turn that never ends, and is not the last one: an interruption
        p_event("assistant.turn_start", ts(2, 9, 38), turnId="t2"),
        p_event("assistant.turn_start", ts(2, 9, 39), turnId="t3"),
        p_event("assistant.turn_end", ts(2, 9, 39, 30), turnId="t3"),
        # a message with tool requests is not a tool call; the execution is
        p_event(
            "assistant.message",
            ts(2, 9, 40),
            content="working",
            toolRequests=[{"toolCallId": "c", "name": "read_file"}],
        ),
        p_event("user.message", ts(3, 11, 59), content="add a test"),
        # the last turn never ends, because the transcript was saved mid-turn
        p_event("assistant.turn_start", ts(3, 12, 0), turnId="t4"),
    ]


def copilot_extra():
    """What Copilot session p1 holds on feat, later: one more message (4 words)."""
    return [p_event("user.message", ts(7, 8, 0), content="ship it now please")]


# ─── OpenAI Codex ────────────────────────────────────────────────────────────


def x_record(kind, when, **payload):
    return {"timestamp": when, "type": kind, "payload": payload}


def x_call(when, name, arguments):
    return x_record(
        "response_item", when, type="function_call", name=name, arguments=arguments
    )


def x_message(when, role, text):
    return x_record(
        "response_item",
        when,
        type="message",
        role=role,
        content=[{"type": "input_text", "text": text}],
    )


def codex_legacy():
    """A Codex session in legacy history mode, March 2, with every rule."""
    return [
        x_record("session_meta", ts(2, 11, 0), id="x1", cwd="/p", cli_version="0"),
        x_record(
            "event_msg", ts(2, 11, 1), type="user_message", message="build the cli tool"
        ),
        # the same message as the model saw it: not counted a second time
        x_message(ts(2, 11, 1, 1), "user", "build the cli tool"),
        x_call(
            ts(2, 11, 2),
            "shell",
            json.dumps({"command": ["bash", "-lc", "git push -f origin x"]}),
        ),
        x_call(ts(2, 11, 3), "exec_command", json.dumps({"cmd": "git rebase main"})),
        x_call(ts(2, 11, 4), "shell_command", json.dumps({"command": "git status"})),
        x_record(
            "response_item",
            ts(2, 11, 5),
            type="local_shell_call",
            action={"type": "exec", "command": ["git", "push", "origin", "main"]},
        ),
        x_record(
            "response_item", ts(2, 11, 6), type="custom_tool_call", name="x", input="{}"
        ),
        x_call(ts(2, 11, 7), "apply_patch", "{}"),
        x_call(ts(2, 11, 8), "shell", "garbage"),
        x_record("response_item", ts(2, 11, 9), type="reasoning", summary=[]),
        x_record("event_msg", ts(2, 11, 10), type="turn_aborted", reason="interrupted"),
        x_record("event_msg", ts(2, 11, 11), type="turn_aborted", reason="replaced"),
        x_record("event_msg", ts(2, 11, 30), type="task_complete"),
    ]


CODEX_LEGACY = dict(
    sessions=1,
    active_days=1,
    human_messages=1,
    human_words=4,
    interruptions=1,
    rejections=0,
    manual_approvals=0,
    tool_calls=7,
    agent_breaches=3,
)


def codex_items():
    """A Codex session that records user messages as completed items, March 10."""

    def item(when, kind, text):
        return x_record(
            "event_msg",
            when,
            type="item_completed",
            item={"type": kind, "id": "i", "content": [{"type": "text", "text": text}]},
        )

    return [
        x_record("session_meta", ts(10, 8, 0), id="x2"),
        item(ts(10, 8, 1), "UserMessage", "implement the feature now"),
        item(ts(10, 8, 2), "AgentMessage", "done"),  # not a user message
        item(ts(10, 8, 3), "UserMessage", "  "),  # blank
        x_message(ts(10, 8, 4), "user", "implement the feature now"),  # not again
        x_call(ts(10, 8, 5), "shell", json.dumps({"command": ["ls"]})),
        x_record("event_msg", ts(10, 8, 10), type="task_complete"),
    ]


def codex_fallback():
    """A Codex session with only model messages, March 12: injected context
    is not human."""
    return [
        x_record("session_meta", ts(12, 14, 0), id="x3"),
        x_message(
            ts(12, 14, 1), "user", "<environment_context>cwd</environment_context>"
        ),
        x_message(
            ts(12, 14, 1, 1), "user", "<user_instructions>be nice</user_instructions>"
        ),
        x_message(ts(12, 14, 1, 2), "user", "# AGENTS.md instructions for /p"),
        x_message(ts(12, 14, 1, 3), "user", "<permissions instructions>none"),
        x_message(
            ts(12, 14, 1, 4), "user", "<user_shell_command>ls</user_shell_command>"
        ),
        x_message(ts(12, 14, 1, 5), "assistant", "hello i am the model"),
        x_message(ts(12, 14, 2), "user", "please write docs"),
        x_record("event_msg", ts(12, 14, 5), type="task_complete"),
    ]


# ─── Saved files ─────────────────────────────────────────────────────────────


def meta(
    tool,
    session_id,
    name,
    email,
    last_saved,
    records,
    branches=("main",),
    **extra,
):
    """The text of a .meta.json file, as the hook writes it."""
    document = {
        "schema_version": 1,
        "tool": tool,
        "session_id": session_id,
        "git_user_name": name,
        "git_user_email": email,
        "repository_url": "https://example.com/owner/proj.git",
        "branches": list(branches),
        "first_saved": last_saved,
        "last_saved": last_saved,
        "saves": 1,
        "copy": {"records": records},
    }
    document.update(extra)
    return json.dumps(document, indent=2) + "\n"


def saved(folder, tool, session_id, branch, records, name, email, last_saved, **extra):
    """The two files the hook saves for a session on a branch.
    @returns: {path: text}"""
    base = f"ai/transcripts/{folder}/{tool}/{session_id}--{branch}"
    return {
        base + ".jsonl": lines(records),
        base
        + ".meta.json": meta(
            tool, session_id, name, email, last_saved, len(records), **extra
        ),
    }
