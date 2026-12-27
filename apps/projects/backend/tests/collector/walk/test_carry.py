"""The collector's walk against Pilot's routes (F152.2): what Pilot's record
then holds of a file that grew, published appended where no labeller
answers (F152.15)."""

import json
import logging
import re
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pilot_collector
import pytest
from flask import Flask
from pilot_collector.walk import Walker
from pilot_scenario import Builder, Scenario, labeller_records, script
from pilot_scenario.transcript import stamp
from sqlalchemy import select
from sqlalchemy.orm import aliased

from app.models import ToolCall, Transcript
from tests.collector.walk.support import (
    LOGGER,
    NO_CHECKPOINT,
    PUBLICATIONS,
    RECIPES,
    RIDES,
    SCALER,
    TOURS,
    UNTIL,
    _added,
    _aged,
    _calls,
    _calls_of,
    _configure,
    _copied,
    _facts,
    _file,
    _grown,
    _held,
    _labelled_under,
    _line,
    _line_nested_past_reading,
    _lines,
    _path,
    _record,
    _replays,
    _resumed,
    _sent,
    _set_aside,
    _settings,
    _stands,
    _whole_instead,
    _written,
)


def _of_the_lines(facts: dict[str, Any]) -> dict[str, Any]:
    """`facts` but for what the run records give and the file's lines do
    not: the Work Unit a Launch ran, which the records name by the
    conversation."""
    return facts | {
        "launches": [
            {name: value for name, value in row.items() if name != "work_unit_id"}
            for row in facts["launches"]
        ]
    }


def _nested() -> Scenario:
    """A conversation whose main thread's call starts `tracing`, whose own
    calls start `counting` and then a fork the script has no thread of."""
    tracing = script.SubAgent(
        name="tracing",
        type="general-purpose",
        steps=(
            script.Call(
                at=8,
                tokens=script.Tokens(input=40, output=6),
                tools=(
                    script.ToolUse(
                        "Agent",
                        "Count the spokes",
                        took=10,
                        characters=90,
                        spawns="counting",
                    ),
                ),
            ),
            script.Call(
                at=22,
                tokens=script.Tokens(cache_read=40, output=3),
                tools=(
                    script.ToolUse("Agent", "Try the twill", took=9, characters=60),
                ),
            ),
        ),
    )
    counting = script.SubAgent(
        name="counting",
        type="Explore",
        steps=(script.Call(at=12, tokens=script.Tokens(input=30, output=2)),),
    )
    agent = script.ToolUse(
        "Agent", "Trace the warp", took=40, characters=200, spawns="tracing"
    )
    first = script.Prompt(
        at=0,
        source="typed",
        characters=20,
        steps=(
            script.Call(at=4, tokens=script.Tokens(input=20, output=5), tools=(agent,)),
        ),
    )
    return Scenario(
        name="nested",
        people=("cleo",),
        projects=(),
        kinds=(),
        units=(),
        sessions=(
            script.Session(
                name="nested",
                directory="/tmp/looms",
                person="cleo",
                launches=(
                    script.Launch(
                        versions=(("claude-code", "2.1.317"),), prompts=(first,)
                    ),
                ),
                sub_agents=(tracing, counting),
            ),
        ),
    )


FORK = "f0f1f2f3f4f5f6f70"


"""Claude Code's id of the fork `tracing` started."""


def _forked(home: Path, parent: Path, spawning: str, kind: str) -> None:
    """A sub-agent's file and record beside its parent's, started by the
    call `spawning` of the parent's, its record naming its type `kind`: a
    fork's, the parent's lines copied through the one that holds that call,
    then the fork's own, the call's result and a Call."""
    copies: list[dict[str, Any]] = []
    for line in _lines(parent):
        copies.append(line | {"agentId": FORK})
        content = line.get("message", {}).get("content")
        if line["type"] == "assistant" and any(
            block["type"] == "tool_use" and block["id"] == spawning for block in content
        ):
            break
    spawned = copies[-1]
    at = datetime.fromisoformat(spawned["timestamp"])
    returned = {
        "parentUuid": spawned["uuid"],
        "isSidechain": True,
        "agentId": FORK,
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": spawning, "content": "Twill."}
            ],
        },
        "uuid": f"{FORK}-returned",
        "timestamp": stamp(at + timedelta(seconds=1)),
        "cwd": spawned["cwd"],
        "sessionId": spawned["sessionId"],
        "version": spawned["version"],
    }
    own = {name: fact for name, fact in spawned.items() if name != "requestRef"} | {
        "parentUuid": returned["uuid"],
        "uuid": f"{FORK}-own",
        "timestamp": stamp(at + timedelta(seconds=3)),
        "message": spawned["message"]
        | {"id": "msg_fork", "content": [{"type": "text", "text": "Twill it is."}]},
    }
    path = parent.with_name(f"agent-{FORK}.jsonl")
    _written(path, [*copies, returned, own])
    record = {"agentType": kind, "description": "Try the twill", "toolUseId": spawning}
    path.with_name(f"agent-{FORK}.meta.json").write_text(json.dumps(record))


def _parents(app: Flask, session_id: str) -> dict[str, tuple[str | None, str] | None]:
    """Each sub-agent's thread of that conversation Pilot holds, by its
    sub-agent's id: the thread of the Tool Call Pilot joined it to, by its
    sub-agent's id, none for a main thread, and the call's `tool_use_id`;
    none where Pilot joined it to none."""
    holder = aliased(Transcript)
    with _record(app) as record:
        rows = record.execute(
            select(Transcript.agent_id, holder.agent_id, ToolCall.tool_use_id)
            .outerjoin(ToolCall, ToolCall.id == Transcript.spawned_by_id)
            .outerjoin(holder, holder.id == ToolCall.transcript_id)
            .where(
                Transcript.session_id == session_id, Transcript.agent_id.is_not(None)
            )
        ).all()
    return {
        agent: None if tool_use_id is None else (holder_agent, tool_use_id)
        for agent, holder_agent, tool_use_id in rows
    }


class TestASubAgentsSpawningCall:
    """F152.5: a sub-agent's spawning call, as its record names it."""

    @pytest.mark.parametrize(
        ("kind", "copied"),
        [("fork", False), ("general-purpose", True)],
        ids=["a fork", "a sub-agent whose copies are its own"],
    )
    def test_each_is_joined_to_the_call_that_started_it_in_one_thread(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        kind: str,
        copied: bool,
    ) -> None:
        """A nested sub-agent's is its parent sub-agent's call; a fork's
        copies of its parent's lines are no facts of its, so a call it copied
        stands in its parent's thread alone. Read as its own, the copy is a
        second thread holding it, and Pilot joins no sub-agent to it."""
        builder = Builder(_nested(), UNTIL)
        builder.write(home)
        main, tracing, counting = builder.publications()
        a1 = main["calls"][0]["tool_calls"][0]["tool_use_id"]
        b1, f1 = (
            asked["tool_use_id"]
            for call in tracing["calls"]
            for asked in call["tool_calls"]
        )
        parent = home / next(
            file.path for file in builder.files() if tracing["agent_id"] in file.path
        )
        _forked(home, parent, f1, kind)

        walker.walk()

        assert _parents(committed_app, main["session_id"]) == {
            tracing["agent_id"]: (None, a1),
            counting["agent_id"]: None if copied else (tracing["agent_id"], b1),
            FORK: (tracing["agent_id"], f1),
        }
        calls = _calls_of(committed_app, f"{main['session_id']}/{FORK}")
        assert calls == (3 if copied else 1)
        assert _labelled_under(committed_app)[f"{main['session_id']}/{FORK}"][0] == (
            labeller_records.VERSION
        )


class TestAFileThatGrows:
    """F152.15, F152.16."""

    @pytest.mark.parametrize(
        ("name", "read_whole"),
        [(RECIPES, 0), (SCALER, 0), (RIDES, 6)],
        ids=["a main thread", "a sub-agent's thread", "a thread that goes back"],
    )
    def test_grown_a_line_at_a_time_pilot_holds_what_one_whole_publication_gives(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        name: str,
        read_whole: int,
    ) -> None:
        """The file is published at every line it grows by, a main thread's
        through a second process's lines, labelled by the stub. Once Pilot
        holds a Call of it every step is appended, its labels from the
        labeller's boundary on with it, the size at its last whole
        publication staying put; until then the labeller hands back no
        checkpoint, and each step is labelled whole. The steps published
        whole instead are those from a line that goes back in the chain,
        behind the boundary, until the boundary has passed it. What Pilot
        then holds, labels and all, is what the whole file's publication
        gives: its replay at rest writes no row, and the same lines under
        another id, published whole, are held alike (F152.16)."""
        path = _file(home, name)
        lines = path.read_bytes().splitlines(keepends=True)
        main = "/" not in name
        if main:
            lines += _resumed(lines)
        path.write_bytes(b"")
        sent = _sent(walker, monkeypatch)
        replayed: int | None = None
        last: str | None = None
        behind = False
        called = False
        steps = {"appended": 0, "whole instead": 0, "before a call": 0}

        with caplog.at_level(logging.INFO, LOGGER):
            walker.walk()
            for line in lines:
                _added(path, line)
                added = json.loads(line)
                follows, last = last, added.get("uuid", last)
                del sent[:]

                walked = walker.walk()

                held = _held(committed_app).get(name)
                if replayed is None:
                    if held is not None:
                        assert (walked.published, walked.appended) == (1, 0)
                        replayed = held["replayed_size"]
                    called = _a_call(added)
                    continue
                assert held is not None and held["stands"] == _stands(path)
                assert (walked.published, walked.labelled) == (1, 1)
                assert all(each.labelling is not None for each in sent)
                if walked.appended:
                    behind = False
                    steps["appended"] += 1
                    assert [each.appended is not None for each in sent] == [True]
                else:
                    if called:
                        assert behind or added["parentUuid"] not in (None, follows)
                        behind = True
                        steps["whole instead"] += 1
                    else:
                        steps["before a call"] += 1
                    assert [each.appended is not None for each in sent] == [False]
                    replayed = held["stands"][0]
                assert held["replayed_size"] == replayed
                called = called or _a_call(added)
        first = steps_before_the_first(lines)
        before = steps_to_the_first_call(lines) - first
        assert steps == {
            "appended": len(lines) - read_whole - first - before,
            "whole instead": read_whole,
            "before a call": before,
        }
        assert _whole_instead(caplog).count(NO_CHECKPOINT) == before
        assert [
            reason for reason in _whole_instead(caplog) if reason != NO_CHECKPOINT
        ] == ["a line follows one before its boundary that is not the last there"] * (
            read_whole
        )

        grown = _facts(committed_app, name)
        assert len(grown["launches"]) == (2 if main else 0)
        crossed = [
            row["compaction_id"] for row in grown["calls"] if row["compaction_id"]
        ]
        assert crossed == ([1, 2] if name == RECIPES else [])
        assert len(grown["compactions"]) == len(crossed)
        assert all(
            row["predecessor_id"] for row in grown["calls"] if row["compaction_id"]
        )
        assert [row["kind_code"] for row in grown["events"] if not row["labelled"]] == (
            ["api_retry"] * 2 if name == RECIPES else []
        )
        assert [
            (run["prompt_id"], run["command"], run["failed"])
            for run in grown["hook_runs"]
        ] == {
            RECIPES: [(1, "tidy_up.sh", False), (2, "tidy_up.sh", False)],
            SCALER: [],
            RIDES: [
                (1, "log_ride.sh", False),
                (1, "sync_notes.sh", True),
                (5, "log_ride.sh", False),
                (5, "sync_notes.sh", True),
            ],
        }[name]
        assert (
            sorted(
                row["denial_kind_code"]
                for row in grown["tool_calls"]
                if row["denial_kind_code"]
            )
            == {RECIPES: [], SCALER: ["hook", "rule"], RIDES: ["person"] * 2}[name]
        )
        assert replayed is not None and replayed < path.stat().st_size
        _configure(committed_app, settling=0.0)
        with caplog.at_level(logging.WARNING, PUBLICATIONS):
            walked = walker.walk()
        assert (walked.published, walked.appended) == (1, 0)
        assert _replays(caplog) == []
        assert _held(committed_app)[name]["replayed_size"] == path.stat().st_size
        assert _facts(committed_app, name) == grown

        other = f"{TOURS}/a1" if not main else TOURS
        _path(home, other, "-work-BikeLog").parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, _path(home, other, "-work-BikeLog"))
        assert walker.walk().published == 1
        assert _of_the_lines(_facts(committed_app, other)) == _of_the_lines(grown)

    def test_the_walks_line_counts_the_appended_among_the_published(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        walker.walk()
        _grown(_file(home, RIDES))
        _copied(home)

        with caplog.at_level(logging.INFO, LOGGER):
            walker.walk()

        assert (
            "A walk over 4 transcripts: 2 published, 1 of them appended, 0 labels"
            " alone and 2 labelled, 0 set aside,"
            " 0 left for the next walk, in "
        ) in caplog.text

    def test_a_sub_agents_thread_that_grew_is_published_appended(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        walker.walk()
        before = _held(committed_app)[SCALER]
        calls = len(_facts(committed_app, SCALER)["calls"])
        sent = _sent(walker, monkeypatch)
        _grown(_file(home, SCALER))

        walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 1)
        (publication,) = sent
        assert publication.appended is not None
        assert publication.appended.builds_on.model_dump() == {
            "file_size": before["stands"][0],
            "file_modified_at": before["stands"][1],
            "collector": pilot_collector.VERSION,
        }
        assert publication.appended.boundary.model_dump() == {
            "call": calls,
            "launch": 1,
            "prompt": 1,
            "compaction": 1,
        }
        assert publication.launches == []
        held = _held(committed_app)[SCALER]
        assert held["stands"] == _stands(_file(home, SCALER))
        assert held["replayed_size"] == before["stands"][0]


def steps_before_the_first(lines: list[bytes]) -> int:
    """How many of a file's first lines it takes before the collector reads
    it, one that names a working directory among them, and so before its
    first publication, which is whole."""
    return next(
        place for place, line in enumerate(lines, start=1) if "cwd" in json.loads(line)
    )


def _a_call(line: dict[str, Any]) -> bool:
    """Whether the line is a Call's: a response's, not one Claude Code wrote
    itself."""
    return line["type"] == "assistant" and line["message"]["model"] != "<synthetic>"


def steps_to_the_first_call(lines: list[bytes]) -> int:
    """How many of a file's first lines it takes to its first Call's, that
    one among them: the labeller hands back a checkpoint from there on."""
    return next(
        place for place, line in enumerate(lines, start=1) if _a_call(json.loads(line))
    )


class TestAFilePublishedWholeInstead:
    """Where a transcript the collector holds a carry of is published whole
    in the same walk (F152.15, F152.17)."""

    def test_a_collector_that_restarted_holds_no_carry(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        walker: Walker,
        stop: threading.Event,
    ) -> None:
        walker.walk()
        _grown(_file(home, RIDES))

        walked = Walker(walker._pilot, _settings(pilot_url, home), stop).walk()

        assert (walked.published, walked.appended) == (1, 0)
        held = _held(committed_app)[RIDES]
        assert (
            held["replayed_size"] == held["stands"][0] == _stands(_file(home, RIDES))[0]
        )

    def test_a_carry_built_on_another_file_than_pilot_holds_is_not_used(
        self,
        committed_app: Flask,
        pilot_url: str,
        home: Path,
        walker: Walker,
        stop: threading.Event,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Another collector published the transcript in between."""
        path = _file(home, RIDES)
        walker.walk()
        _grown(path)
        Walker(walker._pilot, _settings(pilot_url, home), stop).walk()
        _grown(path)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
        assert _whole_instead(caplog) == ["Pilot does not hold it as it was last read"]
        held = _held(committed_app)[RIDES]
        assert held["replayed_size"] == held["stands"][0] == _stands(path)[0]
        _grown(path)
        assert walker.walk().appended == 1

    def test_a_line_that_reaches_behind_the_boundary_makes_it_whole(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A prompt typed after the conversation was taken back to its
        first line."""
        path = _file(home, RIDES)
        first = next(line for line in _lines(path) if "uuid" in line)
        walker.walk()
        prompts = len(_facts(committed_app, RIDES)["prompts"])
        _added(
            path,
            _line(
                type="user",
                uuid="b1c6a0de-52f7-4d3b-9a08-6e4f1d7c2a95",
                parentUuid=first["uuid"],
                timestamp="2026-11-12T09:40:00.000Z",
                cwd=first["cwd"],
                version=first["version"],
                promptSource="typed",
                message={"role": "user", "content": "Start over."},
            ),
        )

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
        assert _whole_instead(caplog) == [
            "a line follows one before its boundary that is not the last there"
        ]
        held = _held(committed_app)[RIDES]
        assert held["replayed_size"] == held["stands"][0] == _stands(path)[0]
        assert len(_facts(committed_app, RIDES)["prompts"]) == prompts + 1

    def test_a_result_for_a_request_behind_the_boundary_makes_it_whole(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = _file(home, RIDES)
        walker.walk()
        asked = _facts(committed_app, RIDES)["tool_calls"][0]
        last = [line for line in _lines(path) if "uuid" in line][-1]
        assert asked["call_id"] < _calls(committed_app, RIDES)
        _added(
            path,
            _line(
                type="user",
                uuid="b1c6a0de-52f7-4d3b-9a08-6e4f1d7c2a95",
                parentUuid=last["uuid"],
                timestamp="2026-11-12T09:40:00.000Z",
                cwd=last["cwd"],
                version=last["version"],
                message={
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": asked["tool_use_id"],
                            "content": "Once more.",
                        }
                    ],
                },
            ),
        )

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
        assert _whole_instead(caplog) == [
            "a tool's result names a request no line from its boundary on makes"
        ]
        assert _facts(committed_app, RIDES)["tool_calls"][0] == asked

    def test_a_file_that_lost_its_end_no_longer_continues_its_carry(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = _file(home, RIDES)
        walker.walk()
        calls = _calls(committed_app, RIDES)
        lines = path.read_bytes().splitlines(keepends=True)
        path.write_bytes(b"".join(lines[:-4]))

        with caplog.at_level(logging.INFO):
            walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
        assert _whole_instead(caplog) == [
            "its file is no larger than the one last read"
        ]
        lost = calls - _calls(committed_app, RIDES)
        assert lost > 0
        assert (
            f"Transcript {RIDES} no longer has {lost} of the calls Pilot held"
            in caplog.text
        )

    def test_a_file_at_the_same_size_at_another_time_no_longer_continues_it(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = _file(home, RIDES)
        walker.walk()
        _aged(path, minutes=3)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
        assert _whole_instead(caplog) == [
            "its file is no larger than the one last read"
        ]
        assert _held(committed_app)[RIDES]["stands"] == _stands(path)

    def test_a_file_with_other_bytes_before_its_old_end_is_followed(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The last response's output tokens are other digits, and the file
        grew: Pilot then holds what the file says."""
        path = _file(home, RIDES)
        walker.walk()
        held = path.read_bytes()
        *_, counted = re.finditer(rb'"output_tokens": ?(\d+)', held)
        tokens = int(counted[1])
        other = int("7" * len(counted[1])) if tokens % 10 != 7 else tokens - 1
        assert len(str(other)) == len(counted[1])
        path.write_bytes(
            held[: counted.start(1)] + str(other).encode() + held[counted.end(1) :]
        )
        _grown(path)
        assert _facts(committed_app, RIDES)["calls"][-1]["output_tokens"] == tokens

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
        assert _whole_instead(caplog) == ["its file has other bytes before its old end"]
        assert _facts(committed_app, RIDES)["calls"][-1]["output_tokens"] == other
        held_now = _held(committed_app)[RIDES]
        assert held_now["replayed_size"] == held_now["stands"][0] == _stands(path)[0]

    def test_a_grown_file_the_reader_raises_on_is_read_whole_and_set_aside(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = _file(home, RIDES)
        walker.walk()
        held = _held(committed_app)
        _line_nested_past_reading(path)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.set_aside, walked.ended) == (0, 1, True)
        (reason,) = _whole_instead(caplog)
        assert reason.startswith(
            "reading it from its boundary on raised RecursionError: "
        )
        (logged,) = _set_aside(caplog)
        assert logged.startswith(
            f"The transcript {RIDES}, {path}, is set aside until its file changes:"
            " reading it raised RecursionError: "
        )
        assert _held(committed_app) == held

    def test_an_appended_call_too_large_for_pilot_is_tried_whole_and_set_aside(
        self,
        committed_app: Flask,
        home: Path,
        walker: Walker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = _file(home, RIDES)
        walker.walk()
        held = _held(committed_app)
        committed_app.config["MAX_CONTENT_LENGTH"] = 100
        _grown(path)

        with caplog.at_level(logging.INFO, LOGGER):
            walked = walker.walk()

        assert (walked.published, walked.set_aside, walked.ended) == (0, 1, True)
        (reason,) = _whole_instead(caplog)
        assert reason.startswith("Pilot refused it appended with 413: ")
        (logged,) = _set_aside(caplog)
        assert "Pilot refused it with 413: " in logged
        assert _held(committed_app) == held

        committed_app.config["MAX_CONTENT_LENGTH"] = None
        _grown(path)
        walked = walker.walk()

        assert (walked.published, walked.appended) == (1, 0)
