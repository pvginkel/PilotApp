"""The stub labeller (F122.5): the appended labelling with its boundary, its checkpoint and the answer `whole`, over files built for a rule."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from scenario_labeller_support import RIDES, UNTIL, _item

from pilot_scenario import SCENARIO, Builder, labeller_labels, labeller_records


def _line(kind: str, **fields: Any) -> dict[str, Any]:
    return {"type": kind, "timestamp": "2026-11-12T09:00:00.000Z", **fields}


def _asked(
    message_id: str, *tools: dict[str, Any], model: str = "claude-opus-4-5"
) -> dict[str, Any]:
    """An assistant line of that message, with those `tool_use` blocks."""
    return _line(
        "assistant",
        message={
            "id": message_id,
            "model": model,
            "content": [{"type": "text", "text": "Stir."}, *tools],
        },
    )


def _tool(tool_use_id: str, name: str = "Read", **given: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_use_id, "name": name, "input": given}


def _result(
    tool_use_id: str, error: bool = False, text: str = "Done."
) -> dict[str, Any]:
    return _line(
        "user",
        message={
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": tool_use_id,
                    "content": [{"type": "text", "text": text}],
                    "is_error": error,
                }
            ],
        },
    )


def _said(text: str) -> dict[str, Any]:
    return _line("user", message={"role": "user", "content": text})


def _file(*lines: dict[str, Any]) -> bytes:
    return b"".join(json.dumps(line).encode() + b"\n" for line in lines)


def _whole(
    content: bytes,
    records: dict[str, Any] | None = None,
    launches: dict[str, int] | None = None,
) -> dict[str, Any]:
    return labeller_labels.label(
        content,
        _item("t.jsonl", content, launches=launches),
        {"session_id": RIDES},
        frozenset(),
        records or {},
    )


def _appended(
    content: bytes,
    held: dict[str, Any],
    records: dict[str, Any] | None = None,
    version: str = labeller_records.VERSION,
    launches: dict[str, int] | None = None,
) -> dict[str, Any]:
    """The labels of `content` from the boundary and checkpoint of the
    answer `held`."""
    handed = _item("t.jsonl", content, launches=launches)
    calls = [call["id"] for call in handed["calls"]]
    start = calls.index(held["boundary"]["call"])
    item = handed | {
        "mode": "appended",
        "from": held["boundary"],
        "checkpoint": held["checkpoint"],
        "calls": handed["calls"][start:],
    }
    return labeller_labels.label(
        content, item, {"session_id": RIDES}, frozenset(), records or {}, version
    )


def _merged(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Pilot's merge of a Call's labels and what hangs on it: those before
    the appended answer's first Call kept, the rest the answer's; and the
    Segments before the answer's first, then the answer's."""
    ids = [call["id"] for call in before["labels"]["calls"]]
    kept = set(ids[: ids.index(after["labels"]["calls"][0]["id"])])
    merged = {
        name: [
            row
            for row in before["labels"][name]
            if row.get("call", row.get("id")) in kept
        ]
        + after["labels"][name]
        for name in ("calls", "events", "context_parts")
    }
    start = after["labels"]["segments"][0]["position"]
    merged["segments"] = [
        segment
        for segment in before["labels"]["segments"]
        if segment["position"] < start
    ] + after["labels"]["segments"]
    return merged


def _cuts(content: bytes) -> Iterator[int]:
    """Each byte a Call's first line starts at, past the first Call's."""
    seen: set[str] = set()
    at = 0
    for raw in content.splitlines(keepends=True):
        line = json.loads(raw)
        if line.get("type") == "assistant" and line["message"]["id"] not in seen:
            if seen:
                yield at
            seen.add(line["message"]["id"])
        at += len(raw)


class TestAppendedLabelling:
    @pytest.mark.parametrize(
        "content",
        [
            *(
                pytest.param(file.content, id=file.path.rsplit("/", 1)[-1])
                for file in Builder(SCENARIO, UNTIL).files()
                if file.path.endswith(".jsonl")
            ),
            pytest.param(
                _file(
                    _asked("m1", _tool("t1")),
                    _asked("m2"),
                    _result("t1"),
                    _asked("m3", _tool("t2", "Edit")),
                    _result("t2"),
                    _asked("m4"),
                ),
                id="a result after the next call",
            ),
            pytest.param(
                _file(
                    _asked(
                        "m1", _tool("t1", "Bash", command="x", run_in_background=True)
                    ),
                    _result("t1"),
                    _asked("m2", _tool("t2")),
                    _result("t2"),
                    _said("<task-notification>t1</task-notification>"),
                    _asked("m3"),
                    _asked(
                        "m4", _tool("t3", "Bash", command="y", run_in_background=True)
                    ),
                    _result("t3"),
                    _asked("m5"),
                    _asked("m6"),
                    _asked("m7"),
                    _asked("m8"),
                ),
                id="background commands",
            ),
        ],
    )
    def test_labelled_at_every_cut_and_appended_from_its_boundary_it_is_the_whole(
        self, content: bytes
    ) -> None:
        """The replay: a file labelled whole as it stood just before any of
        its Calls, then on from the boundary and checkpoint that handed back,
        merged as Pilot merges it, is the file labelled whole."""
        whole = _whole(content)
        cuts = list(_cuts(content))
        assert cuts
        for cut in cuts:
            before = _whole(content[:cut])
            after = _appended(content, before)

            assert after["answer"] == "labels", (cut, after)
            merged = _merged(before, after)
            for name in ("calls", "segments", "events", "context_parts"):
                assert merged[name] == whole["labels"][name], (cut, name)
            assert (after["boundary"], after["stamp"]) == (
                whole["boundary"],
                whole["stamp"],
            )

    def test_a_later_launch_is_labelled_so_at_every_cut_and_appended(self) -> None:
        """A main thread's first Call of a later Launch is woken by the
        return, takes the recipe card the prompt before it carries, and
        closes a background stretch an earlier Launch opened; labelled at
        every cut and appended from its boundary, it is the whole."""
        card = "# Recipe card — stew\n\n## Pot (four)\nHalve it.\n"
        content = _file(
            _said(card),
            _asked("m1", _tool("t1", "Bash", command="x", run_in_background=True)),
            _result("t1"),
            _asked("m2"),
            _said(card),
            _asked("m3"),
        )
        launches = {"m3": 2}

        whole = _whole(content, launches=launches)

        causes = {call["id"]: call["wait_cause"] for call in whole["labels"]["calls"]}
        assert causes["m3"] == "return"
        assert [part["call"] for part in whole["labels"]["context_parts"]] == [
            "m1",
            "m3",
        ]
        assert whole["boundary"]["call"] == "m3"
        for cut in _cuts(content):
            before = _whole(content[:cut], launches=launches)
            after = _appended(content, before, launches=launches)

            assert after["answer"] == "labels", (cut, after)
            merged = _merged(before, after)
            for name in ("calls", "segments", "events", "context_parts"):
                assert merged[name] == whole["labels"][name], (cut, name)
            assert (after["boundary"], after["stamp"]) == (
                whole["boundary"],
                whole["stamp"],
            )

    def test_a_result_that_came_after_the_next_call_holds_the_boundary_at_its_call(
        self,
    ) -> None:
        late = _file(_asked("m1", _tool("t1")), _asked("m2"), _result("t1"))

        assert _whole(late)["boundary"] == {"call": "m1", "byte": 0}
        grown = late + _file(_asked("m3"))
        assert _whole(grown)["boundary"]["call"] == "m3"
        after = _appended(grown, _whole(late))
        assert after["answer"] == "labels"
        assert [call["id"] for call in after["labels"]["calls"]] == ["m1", "m2", "m3"]

    def test_a_background_command_holds_the_boundary_until_its_notification(
        self,
    ) -> None:
        started = _file(
            _asked(
                "m1", _tool("t1", "Bash", command="sleep 60", run_in_background=True)
            ),
            _result("t1", text="Running in the background."),
            _asked("m2"),
            _asked("m3"),
        )
        assert _whole(started)["boundary"]["call"] == "m1"

        notified = started + _file(
            _said(
                "<task-notification><tool-use-id>t1</tool-use-id></task-notification>"
            ),
            _asked("m4"),
        )
        labelled = _whole(notified)

        assert labelled["boundary"]["call"] == "m4"
        assert labelled["labels"]["calls"][-1]["wait_cause"] == "timer"

    def test_a_background_command_no_notification_names_is_let_go_after_three_calls(
        self,
    ) -> None:
        lines = [
            _asked(
                "m1", _tool("t1", "Bash", command="sleep 60", run_in_background=True)
            ),
            _result("t1"),
            _asked("m2"),
            _asked("m3"),
        ]

        assert _whole(_file(*lines))["boundary"]["call"] == "m1"
        assert _whole(_file(*lines, _asked("m4")))["boundary"]["call"] == "m4"

    def test_a_file_with_no_counted_call_hands_back_no_boundary(self) -> None:
        labelled = _whole(_file(_asked("m1", model="<synthetic>")))

        assert (labelled["boundary"], labelled["checkpoint"]) == (None, None)
        assert labelled["labels"]["calls"][0]["segment"] == 1

    def _held(self) -> tuple[bytes, dict[str, Any]]:
        content = _file(_asked("m1", _tool("t1")), _result("t1"), _asked("m2"))
        return content, _whole(content)

    def test_one_from_a_checkpoint_that_does_not_read_is_answered_whole(self) -> None:
        content, held = self._held()

        for checkpoint in (
            "not one",
            held["checkpoint"].replace("1:1.0.0:", "1:2.0.0:"),
        ):
            after = _appended(content, held | {"checkpoint": checkpoint})
            assert after == {
                "session_id": RIDES,
                "agent_id": None,
                "answer": "whole",
                "why": "checkpoint",
            }

    def test_one_under_a_minor_or_a_patch_of_its_major_goes_on(self) -> None:
        content, held = self._held()

        for version in ("1.3.0", "1.0.1"):
            assert _appended(content, held, version=version)["answer"] == "labels"

    def test_one_whose_stamp_now_differs_is_answered_whole(self) -> None:
        content, held = self._held()

        after = _appended(
            content,
            held,
            {
                "groups": [
                    {"key": "g", "name": "G", "summary": "", "conversations": [RIDES]}
                ]
            },
        )

        assert after["why"] == "stamp"

    def test_one_whose_boundary_line_moved_is_answered_whole(self) -> None:
        content, held = self._held()

        after = _appended(_file(_said("An early word.")) + content, held)

        assert after["why"] == "boundary"

    def test_one_whose_calls_do_not_continue_the_checkpoints_is_answered_whole(
        self,
    ) -> None:
        content, held = self._held()
        grown = content + _file(_asked("m3"))
        handed = _item("t.jsonl", grown)
        appended = handed | {
            "mode": "appended",
            "from": held["boundary"],
            "checkpoint": held["checkpoint"],
        }

        for calls in (handed["calls"][2:], handed["calls"][1:2]):
            after = labeller_labels.label(
                grown,
                appended | {"calls": calls},
                {"session_id": RIDES},
                frozenset(),
                {},
            )
            assert after["why"] == "calls"

    def test_a_result_owed_at_the_boundary_that_comes_later_is_behind(self) -> None:
        owing = _file(_asked("m1", _tool("t1")), _asked("m2"))
        held = _whole(owing)
        assert held["boundary"]["call"] == "m2"

        after = _appended(owing + _file(_result("t1"), _asked("m3")), held)

        assert after["why"] == "behind"


class TestItsRules:
    def test_a_tool_calls_command_class_its_effect_and_its_breach(self) -> None:
        labelled = _whole(
            _file(
                _asked(
                    "m1",
                    _tool(
                        "t1", "Bash", command="cd /work && timeout 9 python scale.py"
                    ),
                    _tool("t2", "Bash", command="cat ~/.pantry/token"),
                    _tool("t3", "mcp__larder__place_order", order="o-17"),
                ),
                _result("t1"),
                _result("t2"),
                _result("t3"),
            )
        )

        assert labelled["labels"]["tool_calls"] == [
            {
                "tool_use_id": "t1",
                "command_class": "script",
                "effect_kind": None,
                "effect_subject": None,
                "rules": [],
            },
            {
                "tool_use_id": "t2",
                "command_class": None,
                "effect_kind": None,
                "effect_subject": None,
                "rules": ["no_pantry_token"],
            },
            {
                "tool_use_id": "t3",
                "command_class": None,
                "effect_kind": "order_placed",
                "effect_subject": "o-17",
                "rules": [],
            },
        ]

    def test_a_wait_on_the_oven_gives_its_bakes(self) -> None:
        labelled = _whole(
            _file(
                _asked(
                    "m1", _tool("t1", "Bash", command="watch_oven Bread --hash abc123")
                ),
                _result("t1", text="Bread #12 RISEN\nRolls #3 FLAT\n"),
            )
        )

        assert labelled["labels"]["ci_waits"] == [
            {"tool_use_id": "t1", "job": "Bread", "number": 12},
            {"tool_use_id": "t1", "job": "Rolls", "number": 3},
        ]
        assert [
            (b["job"], b["result"], b["commit"]) for b in labelled["ci_builds"]
        ] == [
            ("Bread", "RISEN", "abc123"),
            ("Rolls", "FLAT", None),
        ]

    def test_a_prompts_recipe_card_is_the_first_calls_context_parts(self) -> None:
        card = "# Recipe card — stew\n\n## Pot (four)\nHalve it.\n\n## Spices\nLess.\n"

        labelled = _whole(_file(_said(card), _asked("m1"), _said(card), _asked("m2")))

        assert labelled["labels"]["context_parts"] == [
            {
                "call": "m1",
                "kind": "recipe_card",
                "name": "Pot",
                "characters": len("## Pot (four)\nHalve it.\n\n"),
            },
            {
                "call": "m1",
                "kind": "recipe_card",
                "name": "Spices",
                "characters": len("## Spices\nLess.\n"),
            },
        ]
        assert [call["wait_cause"] for call in labelled["labels"]["calls"]] == [
            "lighting",
            "guest",
        ]
