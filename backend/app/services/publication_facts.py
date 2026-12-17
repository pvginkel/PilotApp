"""A publication's facts from its boundary on: the Transcript's Launches with
their Component Versions and Prompts, its Compactions, Calls, Tool Calls,
Events and Context Parts; the Calls it lost, logged (DB decision 81 point
4); and the rows a replay at rest writes, logged (DB decision 81 point 2)
(`PublicationService`)."""

import logging
import uuid
from collections.abc import Iterator
from collections.abc import Set as AbstractSet
from contextlib import contextmanager
from datetime import datetime
from typing import Any, get_args

from pilot_collection.publication import (
    CallTokenKind,
    LabelsPublicationSchema,
    PublicationSchema,
    PublishedBoundarySchema,
    PublishedCallSchema,
    PublishedLaunchSchema,
)
from sqlalchemy import any_, delete, func, or_, select, tuple_
from sqlalchemy.engine import Row

from app.models import (
    Call,
    Compaction,
    ContextPart,
    Event,
    HookRun,
    Launch,
    LaunchComponent,
    Prompt,
    ToolCall,
)
from app.services import bulk_write
from app.services.call_caches import caches
from app.services.label_write import PROMPT
from app.services.label_write_rows import UNLABELLED, call_labels
from app.services.price_service import costs
from app.services.publication_rows import RowsLayer, _array, _Replay, _Surplus

logger = logging.getLogger(__name__)

_TOKEN_KINDS: tuple[CallTokenKind, ...] = get_args(CallTokenKind)

type _Publication = PublicationSchema | LabelsPublicationSchema
"""A collector's publication of one Transcript, in any of its forms."""

type _Version = tuple[str, str]
"""A Component Version as a call names it: its Component's code and its
version."""

type _Held = Row[uuid.UUID, int, datetime, int, str, str | None, str | None]
"""A Transcript as Pilot holds it (`PublicationService._held`): its id, its
`file_size`, `file_modified_at` and `replayed_size`, the collector's `version`
it was read under, and the labeller's version it was `labelled_under` and its
`records_stamp`."""


def _name(publication: _Publication) -> str:
    """The Transcript as a message names it: its conversation, and its
    sub-agent where it is one's thread."""
    if publication.agent_id is None:
        return publication.session_id
    return f"{publication.session_id}/{publication.agent_id}"


class FactsLayer(RowsLayer):
    """Writes the Transcript's facts from the boundary on."""

    @contextmanager
    def _replayed(
        self, publication: PublicationSchema, held: _Held | None
    ) -> Iterator[None]:
        """Log the rows the block writes under the Transcript where the call
        is its replay at rest (DB decision 81 point 2; F152.16): a whole one
        of the file Pilot holds, at that size and time and read under that
        collector's version, part of it taken in appended calls since the
        last whole one. `held` is the Transcript as Pilot held it before the
        call. Pilot holds no boundary, so each row written is logged, by its
        table, with how much of the file was taken in parts; a whole call of
        a file that changed, or read under another version, writes rows that
        say nothing of the appended calls, and is not logged. The labels'
        rows are logged beside the facts' where the call's labelling is under
        the labeller's version and stamp Pilot held: under another, what the
        labels improve is no replay's difference."""
        if (
            publication.appended is not None
            or held is None
            or held.replayed_size == held.file_size
            or (held.file_size, held.file_modified_at, held.version)
            != (
                publication.file_size,
                publication.file_modified_at,
                publication.collector.version,
            )
        ):
            yield
            return
        labelling = publication.labelling
        self._replay = _Replay(
            labelling is not None
            and (held.labelled_under, held.records_stamp)
            == (labelling.version, labelling.stamp)
        )
        try:
            yield
        finally:
            facts, labels = self._replay.end()
            self._replay = None
        wrote: list[str] = []
        if facts:
            wrote.append(f"rows that differ from what Pilot held: {_tables(facts)}")
        if labels:
            differ = "labels that differ" + ("" if facts else " from what Pilot held")
            wrote.append(f"{differ}: {_tables(labels)}")
        if wrote:
            logger.warning(
                "The replay at rest of transcript %s, %d of its %d bytes taken in"
                " parts, wrote %s",
                _name(publication),
                held.file_size - held.replayed_size,
                held.file_size,
                ", and ".join(wrote),
            )

    def _facts(
        self,
        thread_id: uuid.UUID,
        publication: PublicationSchema,
        named: tuple[dict[_Version, int], dict[str, int]],
        boundary: PublishedBoundarySchema,
        ids: dict[str, int],
        carves: tuple[dict[str, int], dict[str, int]],
    ) -> None:
        """The rows under the Transcript from the boundary on as the call
        has them, the Events and Context Parts the collector's alone, and
        its Tool Calls' Commits and File Edits. `named` is the id of each
        Component Version and of each Repository the call names. `ids`
        comes with the Calls before the boundary that the call's name as
        their predecessor. `carves` are the characters the labelled Context
        Parts carve out of each Call's opening prompt, by its `message_id`:
        those Pilot held, and those it holds after the call."""
        versions, repositories = named
        surplus: _Surplus = {}
        calls = publication.calls
        prompts = self._launches(thread_id, publication, versions, surplus, boundary)
        compactions = self._compactions(thread_id, publication, surplus, boundary)
        stale = self._calls(
            thread_id, publication, (prompts, compactions), boundary, ids
        )
        made = self._tool_calls(thread_id, calls, ids, boundary)
        # Must follow `_tool_calls`, which moves a Tool Call the call names
        # off a Call that goes here, and `_calls`, after which no Call the
        # call names points at a Call, a Prompt or a Compaction that goes.
        self._lose_calls(publication, stale)
        for entity, gone in surplus.items():
            self._remove(entity, gone)
        self._commits.write(calls, made, repositories, _name(publication), self._wrote)
        self._hung(
            Event,
            thread_id,
            ids,
            boundary,
            {
                call.message_id: [
                    {"kind_code": event.kind, "at": event.at, "detail": event.detail}
                    for event in call.events
                ]
                for call in calls
            },
        )
        parts: dict[str, list[dict[str, Any]]] = {}
        for call in calls:
            rows = parts[call.message_id] = [
                {
                    "kind_code": part.kind,
                    "name": part.name,
                    "characters": part.characters,
                }
                for part in call.context_parts
            ]
            opening = _opening(rows)
            if opening is not None:
                rows[opening]["characters"] -= carves[1].get(call.message_id, 0)
        self._hung(ContextPart, thread_id, ids, boundary, parts, carves)

    def _launches(
        self,
        thread_id: uuid.UUID,
        publication: PublicationSchema,
        versions: dict[_Version, int],
        surplus: _Surplus,
        boundary: PublishedBoundarySchema,
    ) -> dict[int, int]:
        """The Transcript's Launches from the boundary's on as the call has
        them, each with its versions, its Prompts and their Hook Runs, the
        first with its Prompts from the boundary's on; the id of each Prompt
        from the boundary's on and of each before it that one of the call's
        Calls names, by its place among the Transcript's Prompts in the
        file's order. A held Launch, Prompt or Hook Run past the call's last
        is left to `surplus`."""
        launches = publication.launches
        since = list(
            self.db.scalars(
                select(Launch.id)
                .where(Launch.transcript_id == thread_id)
                .order_by(Launch.id)
                .offset(boundary.launch - 1)
            )
        )
        rows = self._placed(
            Launch,
            {thread_id: since},
            {
                thread_id: [
                    {"started_at": launch.started_at, "ended_at": launch.ended_at}
                    for launch in launches
                ]
            },
            surplus,
            "transcript_id",
        )[thread_id]
        self._components(rows, launches, versions)

        named = sorted(
            {
                call.prompt
                for call in publication.calls
                if call.prompt is not None and call.prompt < boundary.prompt
            }
        )
        ranked = (
            select(
                Prompt.id,
                Prompt.launch_id,
                func.row_number()
                .over(order_by=(Prompt.launch_id, Prompt.id))
                .label("place"),
            )
            .where(Prompt.transcript_id == thread_id)
            .subquery()
        )
        before: dict[int, int] = {}
        received: dict[int, list[int]] = {}
        for held in self.db.execute(
            select(ranked.c.id, ranked.c.launch_id, ranked.c.place)
            .where(
                or_(
                    ranked.c.launch_id == any_(_array(rows[: len(since)])),
                    ranked.c.place == any_(_array(named)),
                )
            )
            .order_by(ranked.c.place)
        ):
            # The Prompts before the boundary's: those under the Launches
            # before it, and those the boundary's Launch keeps.
            if held.place < boundary.prompt:
                before[held.place] = held.id
            else:
                received.setdefault(held.launch_id, []).append(held.id)
        placed = self._placed(
            Prompt,
            received,
            {
                row: [
                    {
                        "received_at": prompt.received_at,
                        "source_code": prompt.source,
                        "characters": prompt.characters,
                    }
                    for prompt in launch.prompts
                ]
                for row, launch in zip(rows, launches, strict=True)
            },
            surplus,
            "launch_id",
            transcript_id=thread_id,
        )
        carried = [prompt_id for row in rows for prompt_id in placed[row]]

        published = [prompt for launch in launches for prompt in launch.prompts]
        self._placed(
            HookRun,
            self._grouped(
                select(HookRun.id, HookRun.prompt_id)
                .where(HookRun.prompt_id == any_(_array(carried)))
                .order_by(HookRun.id)
            ),
            {
                prompt_id: [run.model_dump() for run in prompt.hook_runs]
                for prompt_id, prompt in zip(carried, published, strict=True)
            },
            surplus,
            "prompt_id",
        )
        return before | dict(enumerate(carried, start=boundary.prompt))

    def _components(
        self,
        rows: list[int],
        launches: list[PublishedLaunchSchema],
        versions: dict[_Version, int],
    ) -> None:
        """Each Launch of `rows` with the versions its launch in the call
        ran with, one of each Component; one of a Component the launch no
        longer names goes."""
        key = ("launch_id", "component_code")
        held = set(
            self.db.execute(
                select(LaunchComponent.launch_id, LaunchComponent.component_code).where(
                    LaunchComponent.launch_id == any_(_array(rows))
                )
            ).all()
        )
        used = [
            {
                "launch_id": row,
                "component_code": component.component,
                "component_version_id": versions[
                    component.component, component.version
                ],
            }
            for row, launch in zip(rows, launches, strict=True)
            for component in launch.components
        ]
        gone = sorted(held - {bulk_write.key_of(row, key) for row in used})
        if gone:
            self.db.execute(
                delete(LaunchComponent).where(
                    tuple_(
                        LaunchComponent.launch_id, LaunchComponent.component_code
                    ).in_(gone)
                )
            )
            self._wrote(LaunchComponent, gone)
        self._differing(
            LaunchComponent,
            [row for row in used if bulk_write.key_of(row, key) in held],
            key,
        )
        self._inserted(
            LaunchComponent,
            [row for row in used if bulk_write.key_of(row, key) not in held],
            key,
        )

    def _compactions(
        self,
        thread_id: uuid.UUID,
        publication: PublicationSchema,
        surplus: _Surplus,
        boundary: PublishedBoundarySchema,
    ) -> dict[int, int]:
        """The Transcript's Compactions from the boundary's on as the call
        has them; the id of each from the boundary's on and of each before
        it that one of the call's Calls names, by its place among the
        Transcript's Compactions in the file's order. A held one past the
        call's last is left to `surplus`."""
        named = sorted(
            {
                call.compaction
                for call in publication.calls
                if call.compaction is not None and call.compaction < boundary.compaction
            }
        )
        ranked = (
            select(
                Compaction.id,
                func.row_number().over(order_by=Compaction.id).label("place"),
            )
            .where(Compaction.transcript_id == thread_id)
            .subquery()
        )
        before: dict[int, int] = {}
        since: list[int] = []
        for held in self.db.execute(
            select(ranked.c.id, ranked.c.place)
            .where(
                or_(
                    ranked.c.place >= boundary.compaction,
                    ranked.c.place == any_(_array(named)),
                )
            )
            .order_by(ranked.c.place)
        ):
            if held.place < boundary.compaction:
                before[held.place] = held.id
            else:
                since.append(held.id)
        placed = self._placed(
            Compaction,
            {thread_id: since},
            {
                thread_id: [
                    {
                        "at": compaction.at,
                        "trigger_code": compaction.trigger,
                        "tokens_before": compaction.tokens_before,
                        "tokens_after": compaction.tokens_after,
                        "duration_ms": compaction.duration_ms,
                    }
                    for compaction in publication.compactions
                ]
            },
            surplus,
            "transcript_id",
        )[thread_id]
        return before | dict(enumerate(placed, start=boundary.compaction))

    def _calls(
        self,
        thread_id: uuid.UUID,
        publication: PublicationSchema,
        places: tuple[dict[int, int], dict[int, int]],
        boundary: PublishedBoundarySchema,
        ids: dict[str, int],
    ) -> list[int]:
        """The Transcript's Calls from the boundary on as the call has them,
        their `position` their place in the file; `places` gives the id of
        each Prompt and each Compaction the call's Calls name, by its place.
        `ids`, which comes with the Calls before the boundary that they
        name, gains the id of each Call the call names, by its `message_id`;
        returned are the ids of the Calls Pilot held from the boundary on
        that it no longer names. A Call Pilot has not met takes an id before
        it is written, so that one written beside it names it as its
        predecessor. Each is written with its cost and its other caches, and
        a new one with its labels where the call carries a labelling, its
        Segments written before (`LabelWrite.segments`): its row is written
        once."""
        calls = publication.calls
        prompts, compactions = places
        held: dict[str, int] = dict(
            self.db.execute(
                select(Call.message_id, Call.id).where(
                    Call.transcript_id == thread_id, Call.position >= boundary.call
                )
            ).all()
        )
        named = {call.message_id for call in calls}
        unmet = [call.message_id for call in calls if call.message_id not in held]
        ids.update(
            (message_id, call_id)
            for message_id, call_id in held.items()
            if message_id in named
        )
        ids.update(
            zip(unmet, bulk_write.next_ids(self.db, Call, len(unmet)), strict=True)
        )

        written: list[dict[str, Any]] = []
        for position, call in enumerate(calls, start=boundary.call):
            facts: dict[str, Any] = {
                "id": ids[call.message_id],
                "transcript_id": thread_id,
                "position": position,
                "prompt_id": prompts[call.prompt] if call.prompt else None,
                "predecessor_id": ids[call.predecessor] if call.predecessor else None,
                "compaction_id": (
                    compactions[call.compaction] if call.compaction else None
                ),
                "sent_at": call.sent_at,
                "completed_at": call.completed_at,
                "model_code": call.model,
                "requested_model_code": call.requested_model,
                "effort": call.effort,
                "stop_reason_code": call.stop_reason,
                "thinking_tokens": call.thinking_tokens,
                "attributed_skill": call.attributed_skill,
                "attributed_plugin": call.attributed_plugin,
                "miss_cause_code": call.miss_cause,
            }
            for kind in _TOKEN_KINDS:
                facts[f"{kind}_tokens"] = call.tokens.get(kind, 0)
            written.append(facts)
        priced = costs(self.db, written)
        derived = caches(self.db, written)
        labelled = (
            None
            if publication.labelling is None
            else call_labels(publication.labelling)
        )
        met: list[dict[str, Any]] = []
        new: list[dict[str, Any]] = []
        for call, facts in zip(calls, written, strict=True):
            facts["cost"] = priced[facts["id"]]
            facts |= derived[facts["id"]]
            if call.message_id in held:
                met.append(
                    {
                        name: value
                        for name, value in facts.items()
                        if name != "transcript_id"
                    }
                )
            elif labelled is None:
                new.append({"message_id": call.message_id, **facts})
            else:
                labels = labelled.get(call.message_id, UNLABELLED)
                new.append({"message_id": call.message_id, **facts, **labels})
                if any(value is not None for value in labels.values()):
                    self._labelled(Call, [facts["id"]])
        # A held Call's predecessor may be one written here: the new rows
        # stand before a held one names them.
        self._inserted(Call, new)
        self._differing(Call, met)
        return [
            call_id for message_id, call_id in held.items() if message_id not in named
        ]

    def _lose_calls(self, publication: PublicationSchema, lost: list[int]) -> None:
        """Remove the Calls the call no longer names, with what hangs on
        them, and log their number (DB decision 81 point 4)."""
        if lost:
            self._remove(Call, lost)
            logger.warning(
                "Transcript %s no longer has %d of the calls Pilot held",
                _name(publication),
                len(lost),
            )

    def _tool_calls(
        self,
        thread_id: uuid.UUID,
        calls: list[PublishedCallSchema],
        ids: dict[str, int],
        boundary: PublishedBoundarySchema,
    ) -> dict[str, int]:
        """The Tool Calls the call names, each under the Call that requested
        it; one held under a Call from the boundary on that it no longer
        names is removed. Returned is the id of each, by its
        `tool_use_id`."""
        held: dict[str, int] = dict(
            self.db.execute(
                select(ToolCall.tool_use_id, ToolCall.id)
                .join(Call, Call.id == ToolCall.call_id)
                .where(
                    ToolCall.transcript_id == thread_id,
                    Call.position >= boundary.call,
                )
            ).all()
        )
        named: dict[str, int] = {}
        met: list[dict[str, Any]] = []
        new: list[dict[str, Any]] = []
        for call in calls:
            for requested in call.tool_calls:
                facts: dict[str, Any] = {
                    "call_id": ids[call.message_id],
                    "tool_code": requested.tool,
                    "first_argument": requested.first_argument,
                    "requested_at": requested.requested_at,
                    "returned_at": requested.returned_at,
                    "failed": requested.failed,
                    "exit_code": requested.exit_code,
                    "interrupted": requested.interrupted,
                    "denial_kind_code": requested.denial_kind,
                    "result_characters": requested.result_characters,
                    "saved_characters": requested.saved_characters,
                }
                tool_call_id = held.get(requested.tool_use_id)
                if tool_call_id is None:
                    new.append(
                        {
                            "transcript_id": thread_id,
                            "tool_use_id": requested.tool_use_id,
                            **facts,
                        }
                    )
                else:
                    met.append({"id": tool_call_id, **facts})
                    named[requested.tool_use_id] = tool_call_id
        for row, tool_call_id in zip(
            new, bulk_write.next_ids(self.db, ToolCall, len(new)), strict=True
        ):
            row["id"] = tool_call_id
            named[row["tool_use_id"]] = tool_call_id
        self._differing(ToolCall, met)
        self._inserted(ToolCall, new)
        self._remove(
            ToolCall,
            [
                tool_call_id
                for tool_use_id, tool_call_id in held.items()
                if tool_use_id not in named
            ],
        )
        return named

    def _hung(
        self,
        entity: type[Any],
        thread_id: uuid.UUID,
        ids: dict[str, int],
        boundary: PublishedBoundarySchema,
        facts: dict[str, list[dict[str, Any]]],
        carves: tuple[dict[str, int], dict[str, int]] | None = None,
    ) -> None:
        """The collector's rows of `entity`, an Event's or a Context Part's,
        under each Call as `facts` has them by the Call's `message_id`, in
        the file's order; a held one past the last its Call has is removed.
        The labelled rows stand. `carves`, for the Context Parts, are what
        `_facts` takes them as."""
        held = self._grouped(
            select(entity.id, entity.call_id)
            .join(Call, Call.id == entity.call_id)
            .where(
                Call.transcript_id == thread_id,
                Call.position >= boundary.call,
                entity.labelled.is_(False),
            )
            .order_by(entity.id)
        )
        given = {ids[message_id]: rows for message_id, rows in facts.items()}
        moved: AbstractSet[int] = frozenset()
        if carves is not None and self._replay is not None:
            moved = self._carve_moved(
                held,
                {
                    ids[message_id]: (
                        rows,
                        carves[0].get(message_id, 0),
                        carves[1].get(message_id, 0),
                    )
                    for message_id, rows in facts.items()
                },
            )
        surplus: _Surplus = {}
        self._placed(entity, held, given, surplus, "call_id", moved)
        self._remove(entity, surplus.get(entity, []))

    def _carve_moved(
        self,
        held: dict[int, list[int]],
        given: dict[int, tuple[list[dict[str, Any]], int, int]],
    ) -> set[int]:
        """The ids of the held opening prompts' parts that the collector
        counted again, `given` by their Call's id as the rows of its Context
        Parts' facts, carved by `after` characters, and the `before` the
        held part is carved by: a change of their characters is their
        labels'."""
        moved: list[dict[str, Any]] = []
        for call_id, (rows, before, after) in given.items():
            opening = _opening(rows)
            under = held.get(call_id, [])
            if opening is None or opening >= len(under):
                continue
            moved.append(
                rows[opening]
                | {
                    "id": under[opening],
                    "characters": rows[opening]["characters"] + after - before,
                }
            )
        if not moved:
            return set()
        values = bulk_write.given(
            moved,
            bulk_write.types(ContextPart, ["id", "kind_code", "name", "characters"]),
        )
        return set(
            self.db.scalars(
                select(ContextPart.id)
                .join(values, values.c.id == ContextPart.id)
                .where(
                    ContextPart.kind_code == PROMPT,
                    tuple_(
                        ContextPart.kind_code,
                        ContextPart.name,
                        ContextPart.characters,
                    ).is_not_distinct_from(
                        tuple_(values.c.kind_code, values.c.name, values.c.characters)
                    ),
                )
            )
        )


def _opening(parts: list[dict[str, Any]]) -> int | None:
    """The place of a Call's opening prompt among its Context Parts' facts,
    none where it carries no prompt."""
    return next(
        (place for place, part in enumerate(parts) if part["kind_code"] == PROMPT),
        None,
    )


def _tables(rows: dict[str, int]) -> str:
    return ", ".join(f"{table} {count}" for table, count in rows.items())
