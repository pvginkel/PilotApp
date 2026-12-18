"""The helpers the walk's tests share."""

import json
import os
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from dependency_injector import providers
from flask import Flask
from pilot_collection.publication import LabelsPublicationSchema, PublicationSchema
from pilot_collector import home as collector_home
from pilot_collector import labeller as running
from pilot_collector import reader, walk
from pilot_collector.settings import Settings
from pilot_collector.walk import Walker
from pilot_scenario import SCENARIO, labeller, labeller_records
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.extensions import db
from app.models import (
    Call,
    Compaction,
    ComponentVersion,
    Event,
    HookRun,
    Launch,
    LaunchComponent,
    Prompt,
    Segment,
    ToolCall,
    Transcript,
    Walk,
    WorkUnitKind,
    WorkUnitKindNesting,
)
from tests.support.publications import COLLECTOR_TOKEN

UNTIL = datetime(2026, 11, 12, 9, 30, tzinfo=UTC)


"""When the scenario's last line was written."""


RECIPES = "8766dbc8-267a-5322-9a1d-cc49ad56eedd"


"""The scenario's conversation with a sub-agent and two saved outputs."""


SCALER = f"{RECIPES}/6d6212072d4d5b429"


"""Its sub-agent's thread."""


RIDES = "037915e7-de88-5550-9746-3e7a4472413a"


"""The scenario's other conversation, the last to be written."""


SCENARIOS = {RECIPES, SCALER, RIDES}


TOURS = "5e1f7a3c-9b24-4d68-8c05-b3a6d9e2f417"


"""Claude Code's id of a conversation the scenario has not."""


OLDER = "0.9.0"


"""A version of the collector's before this one."""


LOGGER = "pilot_collector.walk_calls"


PUBLICATIONS = "app.services.publication_facts"


"""The logger of Pilot's side of a publication."""


MIRROR = "mirror"


"""The folder of the home's that serves the mirror's repositories, each as
`<owner>/<name>.git`."""


UNLABELLED = {"COLLECTOR_LABELLER": labeller.command("--speaks", "2")}


"""The settings of a collector whose labeller speaks a contract it does
not, so that its walk labels nothing."""


def _settings(pilot_url: str, home: Path, **given: Any) -> Settings:
    """The collector's settings for that Pilot and home, the stub labeller
    its labeller and the mirror a folder of the home's, but for `given`."""
    named: dict[str, Any] = {
        "COLLECTOR_PILOT_URL": pilot_url,
        "COLLECTOR_TOKEN": COLLECTOR_TOKEN,
        "COLLECTOR_HOME": home,
        "COLLECTOR_LABELLER": labeller.command(),
        "COLLECTOR_MIRROR_URL": f"file://{home / MIRROR}",
        "COLLECTOR_CLONES": home / "clones",
    }
    return Settings(**(named | given))


def _configure(app: Flask, interval: float = 30.0, settling: float = 600.0) -> None:
    """The walk's two settings as Pilot's inventory hands them over."""
    container = app.container
    settings = container.app_config().model_copy(
        update={
            "collector_walk_interval_seconds": interval,
            "collector_settling_seconds": settling,
        }
    )
    container.app_config.override(providers.Object(settings))


def _path(home: Path, name: str, folder: str = "-work-RecipeBox") -> Path:
    """Where the transcript of that name is filed."""
    session, _, agent = name.partition("/")
    if agent:
        return (
            home / "projects" / folder / session / "subagents" / f"agent-{agent}.jsonl"
        )
    return home / "projects" / folder / f"{session}.jsonl"


def _file(home: Path, name: str) -> Path:
    """A scenario's transcript's file."""
    return _path(home, name, "-work-BikeLog" if name == RIDES else "-work-RecipeBox")


def _copied(home: Path, name: str = TOURS, of: str = RIDES) -> Path:
    """A file the home did not have: another conversation's lines under an
    id of its own, written now."""
    path = _path(home, name, "-work-BikeLog")
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_file(home, of), path)
    return path


def _aged(path: Path, minutes: float) -> None:
    """Set the file's time to that long ago."""
    at = time.time_ns() - int(minutes * 60 * 10**9)
    os.utime(path, ns=(at, at))


def _grown(path: Path) -> None:
    """Append a line Claude Code writes beside a conversation's chain."""
    with path.open("ab") as file:
        file.write(
            json.dumps({"type": "custom-title", "customTitle": "Menus"}).encode()
        )
        file.write(b"\n")


def _lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def _written(path: Path, lines: list[dict[str, Any]]) -> None:
    path.write_bytes(b"".join(json.dumps(line).encode() + b"\n" for line in lines))


def _line_nested_past_reading(path: Path) -> None:
    with path.open("ab") as file:
        file.write(b"[" * 100_000 + b"]" * 100_000 + b"\n")


def _stands(path: Path) -> tuple[int, datetime]:
    """The file's size and time as a publication names them."""
    status = path.stat()
    return status.st_size, collector_home.modified_at(status)


def _record(app: Flask) -> DbSession:
    with app.app_context():
        return DbSession(db.engine)


def _held(app: Flask) -> dict[str, dict[str, Any]]:
    """Each Transcript Pilot holds, by its name, with its collection
    record."""
    with _record(app) as record:
        rows = record.execute(
            select(
                Transcript.session_id,
                Transcript.agent_id,
                Transcript.file_size,
                Transcript.file_modified_at,
                Transcript.replayed_size,
                Transcript.collected_at,
                ComponentVersion.version,
            ).join(ComponentVersion, ComponentVersion.id == Transcript.read_under_id)
        ).all()
    return {
        row.session_id
        if row.agent_id is None
        else f"{row.session_id}/{row.agent_id}": {
            "stands": (row.file_size, row.file_modified_at),
            "replayed_size": row.replayed_size,
            "collected_at": row.collected_at,
            "collector": row.version,
        }
        for row in rows
    }


def _walks(app: Flask) -> int:
    """How many walks' ends Pilot stamped."""
    with _record(app) as record:
        return record.scalar(select(func.count()).select_from(Walk))


def _calls(app: Flask, session_id: str) -> int:
    """How many Calls Pilot holds of that conversation's main thread."""
    with _record(app) as record:
        return record.scalar(
            select(func.count())
            .select_from(Call)
            .join(Transcript, Transcript.id == Call.transcript_id)
            .where(Transcript.session_id == session_id, Transcript.agent_id.is_(None))
        )


def _read_under(monkeypatch: pytest.MonkeyPatch, version: str) -> None:
    """Have the collector be that version of itself."""
    monkeypatch.setattr(reader, "VERSION", version)
    monkeypatch.setattr(walk, "VERSION", version)


def _set_aside(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The walk's lines for the transcripts it set aside."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER and "is set aside" in record.getMessage()
    ]


def _verbs(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The verb of each call of the labeller's from here on, in their
    order."""
    verbs: list[str] = []
    run = running.subprocess.run

    def called(command: list[str], **given: Any) -> Any:
        if command[0] != "git":
            verbs.append(command[-1])
        return run(command, **given)

    monkeypatch.setattr(running.subprocess, "run", called)
    return verbs


def _kinds(app: Flask) -> tuple[list[tuple[str, int | None]], set[tuple[str, str]]]:
    """The Work Unit Kinds Pilot holds, each with its place, in their
    order, and the nestings."""
    with _record(app) as record:
        kinds = record.execute(
            select(WorkUnitKind.code, WorkUnitKind.position).order_by(
                WorkUnitKind.position, WorkUnitKind.code
            )
        ).all()
        nestings = record.execute(
            select(WorkUnitKindNesting.inner_code, WorkUnitKindNesting.outer_code)
        ).all()
    return [tuple(kind) for kind in kinds], {tuple(pair) for pair in nestings}


def _scenarios_kinds(
    kinds: tuple[str, ...] = SCENARIO.kinds,
) -> tuple[list[tuple[str, int]], set[tuple[str, str]]]:
    """Those the stub declares for kinds of work `kinds`: the scenario's,
    each but the widest in the one before it."""
    return (
        [(kind, place) for place, kind in enumerate(kinds, start=1)],
        set(zip(kinds[1:], kinds, strict=False)),
    )


def _records(home: Path) -> Path:
    """The stub labeller's run records on the home."""
    return home / "plugins" / "data" / labeller_records.DATA / labeller_records.RECORDS


def _with_kinds(home: Path, *kinds: str) -> None:
    """Have the run records name those kinds of work."""
    records = json.loads(_records(home).read_text())
    _records(home).write_text(json.dumps(records | {"kinds": list(kinds)}))


def _labelled_under(app: Flask) -> dict[str, tuple[str | None, str | None]]:
    """Each Transcript Pilot holds, by its name, with the labeller's version
    its labels were written under and their stamp."""
    with _record(app) as record:
        rows = record.execute(
            select(
                Transcript.session_id,
                Transcript.agent_id,
                ComponentVersion.version,
                Transcript.records_stamp,
            ).outerjoin(
                ComponentVersion, ComponentVersion.id == Transcript.labelled_under_id
            )
        ).all()
    return {
        row.session_id
        if row.agent_id is None
        else f"{row.session_id}/{row.agent_id}": (row.version, row.records_stamp)
        for row in rows
    }


def _labels(app: Flask) -> dict[str, tuple[Any, ...]]:
    """What Pilot holds of each Transcript's labels, by its name: its
    adopted project, its Segments' kinds and its Calls' classes."""
    with _record(app) as record:
        held: dict[str, tuple[Any, ...]] = {}
        for thread in record.scalars(select(Transcript)):
            name = (
                thread.session_id
                if thread.agent_id is None
                else f"{thread.session_id}/{thread.agent_id}"
            )
            held[name] = (
                thread.adopted_project_id,
                list(
                    record.scalars(
                        select(Segment.kind_code)
                        .where(Segment.transcript_id == thread.id)
                        .order_by(Segment.position)
                    )
                ),
                list(
                    record.scalars(
                        select(Call.call_class_code)
                        .where(Call.transcript_id == thread.id)
                        .order_by(Call.position)
                    )
                ),
            )
    return held


def _stub(walker: Walker, monkeypatch: pytest.MonkeyPatch, *options: str) -> None:
    """Have the walker's labeller be the stub, run with `options`."""
    monkeypatch.setattr(walker._labeller, "_named", labeller.command(*options))


def _named(publication: PublicationSchema | LabelsPublicationSchema) -> str:
    if publication.agent_id is None:
        return publication.session_id
    return f"{publication.session_id}/{publication.agent_id}"


def _refused_labels(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The walk's lines for the transcripts whose labels Pilot refused."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER
        and record.getMessage().startswith("Pilot refused the labels of ")
    ]


NO_CHECKPOINT = "the labeller handed back no checkpoint of its last reading"


"""Why a transcript is labelled whole whose last reading held no Call."""


def _whole_instead(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Why the walk published a transcript whole that it held a carry of:
    each of its lines' reasons."""
    told = "is published whole, not from its boundary on: "
    return [
        record.getMessage().partition(told)[2]
        for record in caplog.records
        if record.name == LOGGER and told in record.getMessage()
    ]


def _replays(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Pilot's lines for a replay at rest that wrote a row."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == PUBLICATIONS and "replay at rest" in record.getMessage()
    ]


def _sent(walker: Walker, monkeypatch: pytest.MonkeyPatch) -> list[PublicationSchema]:
    """The publications the walker sends Pilot from here on, in their
    order, refused or not."""
    sent: list[PublicationSchema] = []
    publish = walker._pilot.publish

    def kept(publication: PublicationSchema) -> None:
        sent.append(publication)
        publish(publication)

    monkeypatch.setattr(walker._pilot, "publish", kept)
    return sent


def _resumed(lines: list[bytes]) -> list[bytes]:
    """The lines a second process of the conversation writes an hour after
    the first wrote `lines`: the same lines, every id of a line, a response
    and a request in them another."""
    read = [json.loads(line) for line in lines]
    ids = {line["uuid"] for line in read if "uuid" in line}
    for line in read:
        if line["type"] == "api-request":
            ids.add(line["id"])
        if line["type"] == "assistant":
            ids.add(line["message"]["id"])
            ids.update(
                block["id"]
                for block in line["message"]["content"]
                if block["type"] == "tool_use"
            )

    def later(value: Any, key: str | None = None) -> Any:
        if isinstance(value, dict):
            return {name: later(under, name) for name, under in value.items()}
        if isinstance(value, list):
            return [later(under) for under in value]
        if key == "timestamp":
            at = datetime.fromisoformat(value) + timedelta(hours=1)
            return at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if isinstance(value, str) and value in ids:
            return f"{value}-resumed"
        return value

    return [json.dumps(later(line)).encode() + b"\n" for line in read]


def _added(path: Path, *lines: bytes) -> None:
    with path.open("ab") as file:
        file.write(b"".join(lines))


def _line(**fields: Any) -> bytes:
    """A line of a thread's chain, as Claude Code writes one."""
    return json.dumps(fields).encode() + b"\n"


def _thread(record: DbSession, name: str) -> Transcript:
    session_id, _, agent_id = name.partition("/")
    return record.scalars(
        select(Transcript).where(
            Transcript.session_id == session_id,
            Transcript.agent_id.is_not_distinct_from(agent_id or None),
        )
    ).one()


def _row(row: Any, **places: Any) -> dict[str, Any]:
    """A row's facts with no id of Pilot's: `places` stand for those that
    name another row."""
    facts = {
        column.name: getattr(row, column.name)
        for column in row.__table__.columns
        if column.name not in ("id", "transcript_id")
    }
    return facts | places


def _facts(app: Flask, name: str) -> dict[str, Any]:
    """What Pilot holds of the transcript of that name, in the file's
    order, each row named by its place: the same for two transcripts whose
    files hold the same lines. A Call's Launch is named by its place among
    the transcript's own, and left out where it is its main thread's: that
    one is read from another file."""
    with _record(app) as record:
        thread = _thread(record, name)
        launches = record.scalars(
            select(Launch).where(Launch.transcript_id == thread.id).order_by(Launch.id)
        ).all()
        launch = {row.id: place for place, row in enumerate(launches, start=1)}
        components = record.execute(
            select(
                LaunchComponent.launch_id,
                LaunchComponent.component_code,
                ComponentVersion.version,
            )
            .join(
                ComponentVersion,
                ComponentVersion.id == LaunchComponent.component_version_id,
            )
            .where(LaunchComponent.launch_id.in_(list(launch)))
        ).all()
        prompts = record.scalars(
            select(Prompt).where(Prompt.transcript_id == thread.id).order_by(Prompt.id)
        ).all()
        prompt = {row.id: place for place, row in enumerate(prompts, start=1)}
        hook_runs = record.scalars(
            select(HookRun)
            .where(HookRun.prompt_id.in_(list(prompt)))
            .order_by(HookRun.id)
        ).all()
        compactions = record.scalars(
            select(Compaction)
            .where(Compaction.transcript_id == thread.id)
            .order_by(Compaction.id)
        ).all()
        compaction = {row.id: place for place, row in enumerate(compactions, start=1)}
        calls = record.scalars(
            select(Call).where(Call.transcript_id == thread.id).order_by(Call.position)
        ).all()
        call = {row.id: row.position for row in calls}
        tool_calls = record.scalars(
            select(ToolCall)
            .where(ToolCall.transcript_id == thread.id)
            .order_by(ToolCall.id)
        ).all()
        events = record.scalars(
            select(Event)
            .join(Call, Call.id == Event.call_id)
            .where(Call.transcript_id == thread.id)
            .order_by(Event.id)
        ).all()
        return {
            "thread": (
                thread.working_directory,
                thread.repository_id,
                thread.environment_id,
            ),
            "launches": [_row(row) for row in launches],
            "components": sorted(
                (launch[launch_id], code, version)
                for launch_id, code, version in components
            ),
            "prompts": [_row(row, launch_id=launch[row.launch_id]) for row in prompts],
            "hook_runs": sorted(
                (_row(row, prompt_id=prompt[row.prompt_id]) for row in hook_runs),
                key=lambda run: run["prompt_id"],
            ),
            "compactions": [_row(row) for row in compactions],
            "calls": [
                _row(
                    row,
                    prompt_id=row.prompt_id and prompt[row.prompt_id],
                    predecessor_id=row.predecessor_id and call[row.predecessor_id],
                    compaction_id=row.compaction_id and compaction[row.compaction_id],
                    launch_id=launch.get(row.launch_id),
                )
                for row in calls
            ],
            "tool_calls": sorted(
                (_row(row, call_id=call[row.call_id]) for row in tool_calls),
                key=lambda asked: asked["call_id"],
            ),
            "events": sorted(
                (_row(row, call_id=call[row.call_id]) for row in events),
                key=lambda event: (event["call_id"], event["at"]),
            ),
        }


def _calls_of(app: Flask, name: str) -> int:
    """How many Calls Pilot holds of the transcript of that name."""
    with _record(app) as record:
        thread = _thread(record, name)
        return record.scalar(
            select(func.count())
            .select_from(Call)
            .where(Call.transcript_id == thread.id)
        )


def _requests(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The request of each `label` call of the labeller's from here on, in
    their order."""
    requests: list[dict[str, Any]] = []
    run = running.subprocess.run

    def called(command: list[str], **given: Any) -> Any:
        if command[-1] == "label":
            requests.append(json.loads(given["input"]))
        return run(command, **given)

    monkeypatch.setattr(running.subprocess, "run", called)
    return requests


def _modes(requests: list[dict[str, Any]]) -> list[list[str]]:
    """How each `label` call hands its transcripts: whole or appended."""
    return [
        [
            transcript["mode"]
            for conversation in request["conversations"]
            for transcript in conversation["transcripts"]
        ]
        for request in requests
    ]


def _responded(path: Path, message_id: str, *tools: dict[str, Any]) -> bytes:
    """A response of the thread's, after its last line, as Claude Code
    writes one: asking for `tools`, else saying a word."""
    lines = _lines(path)
    template = [line for line in lines if line["type"] == "assistant"][-1]
    last = [line for line in lines if "uuid" in line][-1]
    message = template["message"] | {
        "id": message_id,
        "content": [
            {"type": "tool_use", "id": tool["id"], "name": tool["name"]}
            | {"input": tool["input"]}
            for tool in tools
        ]
        or [{"type": "text", "text": "Simmer."}],
        "stop_reason": "tool_use" if tools else "end_turn",
    }
    line = {name: value for name, value in template.items() if name != "requestRef"} | {
        "parentUuid": last["uuid"],
        "uuid": f"{message_id}-line",
        "message": message,
        "requestId": f"req-{message_id}",
        "timestamp": _later(last["timestamp"]),
    }
    return _line(**line)


def _later(written: str) -> str:
    at = datetime.fromisoformat(written) + timedelta(seconds=5)
    return at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
