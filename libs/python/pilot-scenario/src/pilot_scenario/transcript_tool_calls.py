"""A tool call as a thread's lines carry it (F122.3): its `tool_use`
request, the result the model was given, in Claude Code's own words where
the output was saved or the call was denied or failed, and the tool's own
record of it; and the invented words a line's text is made of."""

from dataclasses import dataclass
from typing import Any

from pilot_scenario.script import ToolUse

SESSION_HOME = "/home/ubuntu/.claude"
"""The home as a session's own process names it: where a result's text says
its output was saved, wherever the home is mounted for a reader."""

_WORDS = "Stir the pot and taste the broth before the salt goes in. "

_GUARD = "guard_pantry.sh"
"""The hook command whose block of a tool call its result names."""

_REJECTED = (
    "The user doesn't want to proceed with this tool use. The tool use was rejected. "
)
"""How the result opens of a tool call the person rejected."""

_BRANCH = "main"
"""The branch a commit is made on."""


@dataclass(frozen=True)
class Spawned:
    """A sub-agent as the tool call that started it names it."""

    agent_id: str
    type: str


def text(length: int) -> str:
    """Invented words, `length` characters of them."""
    if length < 0:
        raise ValueError(
            "A result is shorter than Claude Code's own words around it: it "
            f"needs {-length} more characters"
        )
    return (_WORDS * (length // len(_WORDS) + 1))[:length]


def _kilobytes(size: int) -> str:
    """A size as Claude Code says one a result was too large at."""
    return f"{round(size / 1024, 1):g}KB"


def request(
    use: ToolUse, tool_use_id: str, spawned: Spawned | None, task: str | None
) -> dict[str, Any]:
    """A `tool_use` block: the request of one tool, its argument the first
    of its input, an Agent call's its description, written after its
    type."""
    asked: dict[str, Any]
    if use.argument is None:
        asked = {}
    elif use.tool == "Bash":
        asked = {"command": use.argument, "description": text(32)}
    elif use.tool == "Read":
        asked = {"file_path": use.argument}
    elif use.tool == "Edit":
        old, new = _edit(use)
        asked = {
            "file_path": use.argument,
            "old_string": old,
            "new_string": new,
            "replace_all": False,
        }
    elif use.tool == "Write":
        asked = {"file_path": use.argument, "content": _written(use.added, "new")}
    elif use.tool == "Skill":
        asked = {"skill": use.argument}
    elif use.tool == "Agent":
        asked = {
            "subagent_type": "general-purpose" if spawned is None else spawned.type,
            "description": use.argument,
            "prompt": task,
        }
    else:
        asked = {"query": use.argument}
    return {
        "type": "tool_use",
        "id": tool_use_id,
        "name": use.tool,
        "input": asked,
        "caller": {"type": "direct"},
    }


def _written(lines: int, kind: str) -> str:
    """A file's text of that many lines, invented, the `kind` of text it is
    in each."""
    return "".join(f"{text(28)}{kind} {line}\n" for line in range(lines))


def _edit(use: ToolUse) -> tuple[str, str]:
    """An Edit's old and new text: the lines it removed and added, else a
    line of invented words each."""
    if not use.added and not use.removed:
        return text(24), text(40)
    return _written(use.removed, "old"), _written(use.added, "new")


def _patch(use: ToolUse) -> list[dict[str, Any]]:
    """The patch between a file's text before and after an Edit or a Write
    over it: one hunk of the lines it removed and added, none where it
    changed none."""
    if not use.added and not use.removed:
        return []
    old, new = _written(use.removed, "old"), _written(use.added, "new")
    return [
        {
            "oldStart": 1,
            "oldLines": use.removed,
            "newStart": 1,
            "newLines": use.added,
            "lines": [f"-{line}" for line in old.splitlines()]
            + [f"+{line}" for line in new.splitlines()],
        }
    ]


def _result(use: ToolUse, saved: str | None) -> str:
    """The result the model was given, `use.characters` long: the words the
    script gives it; else Claude Code's own where the output was saved to disk
    or a command failed, and invented ones."""
    length = use.characters or 0
    if use.gave is not None:
        if len(use.gave) != length:
            raise ValueError(
                f"A result's words are {len(use.gave)} characters, not {length}"
            )
        return use.gave
    head, foot = "", ""
    if use.denied == "hook":
        head = f"PreToolUse:{use.tool} hook error: [{_GUARD}]: "
    elif use.denied == "person":
        head = _REJECTED
    elif use.denied == "rule":
        head = f"Permission to use {use.tool} has been denied. "
    elif use.tool == "Skill":
        head = f"Launching skill: {use.argument}"
    elif saved is not None and use.saved is not None:
        path = f"{SESSION_HOME}/{saved}"
        if use.server is None:
            head = (
                f"<persisted-output>\nOutput too large ({_kilobytes(use.saved)})."
                f" Full output saved to: {path}\n\nPreview (first 2KB):\n"
            )
            foot = "\n...\n</persisted-output>"
        else:
            head = (
                f"Error: result ({use.saved:,} characters) exceeds maximum allowed"
                f" tokens. Output has been saved to {path}.\n"
            )
    elif use.failed and use.exit_code is not None:
        head = f"Exit code {use.exit_code}\n"
    elif use.commits:
        head = "".join(
            f"[{_BRANCH} {made.sha}] {made.subject}\n" for made in use.commits
        )
    return head + text(length - len(head) - len(foot)) + foot


def _record(
    use: ToolUse,
    result: str,
    saved: str | None,
    spawned: Spawned | None,
    task: str | None,
) -> Any:
    """`toolUseResult`, the tool's own record of its result."""
    if use.denied == "person":
        return "User rejected tool use"
    if use.failed:
        return f"Error: {result}"
    if use.tool == "Bash":
        record: dict[str, Any] = {
            "stdout": result,
            "stderr": "",
            "interrupted": use.interrupted,
            "isImage": False,
            "noOutputExpected": False,
        }
        if saved is not None and use.saved is not None:
            record |= {
                "persistedOutputPath": f"{SESSION_HOME}/{saved}",
                "persistedOutputSize": use.saved,
            }
        if use.commits:
            made = {"sha": use.commits[-1].sha, "kind": "committed", "branch": _BRANCH}
            record["gitOperation"] = {"commit": made}
        return record
    if use.tool == "Read":
        lines = result.count("\n") + 1
        return {
            "type": "text",
            "file": {
                "filePath": use.argument,
                "content": result,
                "numLines": lines,
                "startLine": 1,
                "totalLines": lines,
            },
        }
    if use.tool == "Edit":
        old, new = _edit(use)
        return {
            "filePath": use.argument,
            "oldString": old,
            "newString": new,
            "originalFile": old,
            "structuredPatch": _patch(use),
            "userModified": False,
            "replaceAll": False,
        }
    if use.tool == "Write":
        content = _written(use.added, "new")
        if use.created:
            return {
                "type": "create",
                "filePath": use.argument,
                "content": content,
                "structuredPatch": [],
                "originalFile": None,
            }
        return {
            "type": "update",
            "filePath": use.argument,
            "content": content,
            "structuredPatch": _patch(use),
            "originalFile": _written(use.removed, "old"),
        }
    if use.tool == "Skill":
        return {"success": True, "commandName": use.argument}
    if use.tool == "Agent" and spawned is not None:
        return {
            "status": "completed",
            "prompt": task,
            "agentId": spawned.agent_id,
            "agentType": spawned.type,
            "content": [{"type": "text", "text": result}],
            "totalDurationMs": (use.took or 0) * 1000,
        }
    return result
