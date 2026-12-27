"""The Transcript a publication writes under: what Pilot holds of it, whether
an appended call continues it (DB decision 81 point 1), the Project that
adopts it (F152.8), the reference rows, Component Versions and Environment
the call names, and its own row, a sub-agent's thread joined to its spawning
Tool Call (`PublicationService`)."""

import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from pilot_collection.publication import (
    PublicationSchema,
    PublishedAppendedSchema,
    PublishedBoundarySchema,
    PublishedCallSchema,
    PublishedCompactionSchema,
    PublishedLaunchSchema,
)
from sqlalchemy import exists, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import aliased

from app.exceptions import (
    PublicationNotAppendableException,
    TranscriptNotAdoptableException,
)
from app.models import (
    Call,
    Compaction,
    CompactionTrigger,
    Component,
    ComponentVersion,
    ContextPartKind,
    DenialKind,
    Environment,
    EventKind,
    Launch,
    MissCause,
    Model,
    Prompt,
    PromptSource,
    StepTranscript,
    StopReason,
    Tool,
    ToolCall,
    Transcript,
)
from app.models import Session as AgentSession
from app.services.environment_service import reported_columns
from app.services.label_write import LABELLER
from app.services.price_service import price_as_family
from app.services.publication_facts import (
    FactsLayer,
    _Held,
    _name,
    _Publication,
    _Version,
)
from app.utils.after_commit import after_commit

COLLECTOR = "collector"
"""The Component a Transcript is read by."""


def _not_held(fact: str, place: int, did: str, held: datetime, first: datetime) -> str:
    """Why an appended call is refused whose first `fact` is another than
    the row Pilot holds at the boundary's place, told by its time."""
    return (
        f"the boundary's `{fact}` is {place}, where Pilot holds a {fact} {did} at"
        f" {held.astimezone(UTC).isoformat()}, and the call's first was {did} at"
        f" {first.astimezone(UTC).isoformat()}"
    )


class TranscriptLayer(FactsLayer):
    """Holds the Transcript a publication writes under, and what it names."""

    def _held(self, publication: _Publication) -> _Held | None:
        """The Transcript as Pilot holds it; None where it does not."""
        labeller = aliased(ComponentVersion)
        return self.db.execute(
            select(
                Transcript.id,
                Transcript.file_size,
                Transcript.file_modified_at,
                Transcript.replayed_size,
                ComponentVersion.version,
                labeller.version.label("labelled_under"),
                Transcript.records_stamp,
            )
            .join(ComponentVersion, ComponentVersion.id == Transcript.read_under_id)
            .outerjoin(labeller, labeller.id == Transcript.labelled_under_id)
            .where(
                Transcript.session_id == publication.session_id,
                Transcript.agent_id.is_not_distinct_from(publication.agent_id),
            )
        ).one_or_none()

    def _continued(
        self,
        publication: PublicationSchema,
        appended: PublishedAppendedSchema,
        held: _Held | None,
    ) -> dict[str, int]:
        """Check that an appended call continues what Pilot holds of its
        Transcript, `held` (`_held`), and return the id of each Call before
        its boundary that one of its Calls names as its predecessor, by
        `message_id`.

        It does where Pilot holds the Transcript as the call builds on it,
        at that size and time and read under that collector's version; where
        Pilot holds a row at every place before the boundary's; where the
        call carries every Launch, Prompt, Compaction and Call Pilot holds
        from there on, and no Call or Tool Call Pilot holds before; and
        where the call's first Launch, its first Prompt and its first
        Compaction are each the row Pilot holds at the boundary's place, if
        it holds one there, told by its time. The write that follows then
        removes none of those, touches nothing before the boundary, and
        gives no held row another's facts. Its labelling, where it carries
        one, continues the labels Pilot holds (`LabelWrite.gaps`).

        Raises:
            PublicationNotAppendableException: it does not; nothing is
                written.
        """
        name = _name(publication)
        base = appended.builds_on
        if held is None:
            raise PublicationNotAppendableException(name, ["Pilot does not hold it"])
        if (held.file_size, held.file_modified_at, held.version) != (
            base.file_size,
            base.file_modified_at,
            base.collector,
        ):
            raise PublicationNotAppendableException(
                name,
                [
                    "Pilot holds it at another size, time or collector's version"
                    " than the call builds on"
                ],
            )

        boundary = appended.boundary
        causes = self._launch_gaps(held.id, publication.launches, boundary)
        causes += self._compaction_gaps(held.id, publication.compactions, boundary)
        earlier = self._call_gaps(held.id, publication.calls, boundary, causes)
        if publication.labelling is not None:
            causes += self._labels.gaps(
                held.id,
                (held.labelled_under, held.records_stamp),
                publication.labelling,
                boundary,
            )
        if causes:
            raise PublicationNotAppendableException(name, causes)
        return earlier

    def _launch_gaps(
        self,
        thread_id: uuid.UUID,
        launches: list[PublishedLaunchSchema],
        boundary: PublishedBoundarySchema,
    ) -> list[str]:
        """Why an appended call's Launches and their Prompts do not continue
        the Transcript's as Pilot holds them, each in a line."""
        began: dict[int, datetime] = dict(
            self.db.execute(
                select(Launch.id, Launch.started_at)
                .where(Launch.transcript_id == thread_id)
                .order_by(Launch.id)
            ).all()
        )
        held = list(began)
        received: dict[int, int] = dict(
            self.db.execute(
                select(Prompt.launch_id, func.count())
                .where(Prompt.transcript_id == thread_id)
                .group_by(Prompt.launch_id)
            ).all()
        )
        before = held[: boundary.launch - 1]
        since = held[boundary.launch - 1 :]
        if len(before) < boundary.launch - 1:
            return [
                f"the boundary's `launch` is {boundary.launch}, and Pilot holds"
                f" {len(held)} launches"
            ]
        if len(launches) < len(since):
            return [
                f"the call carries {len(launches)} launches from its boundary on,"
                f" and Pilot holds {len(since)}"
            ]
        # The boundary's `prompt` is a place under the boundary's Launch, so
        # it is read only once that Launch is the one Pilot holds there.
        if since and launches[0].started_at != began[since[0]]:
            return [
                _not_held(
                    "launch",
                    boundary.launch,
                    "begun",
                    began[since[0]],
                    launches[0].started_at,
                )
            ]
        # The Prompts the boundary's Launch keeps: those before the
        # boundary's that lie under no Launch before it.
        kept = boundary.prompt - 1 - sum(received.get(row, 0) for row in before)
        under = received.get(since[0], 0) if since else 0
        if not 0 <= kept <= under:
            return [
                f"the boundary's `prompt` is {boundary.prompt}, which is neither"
                " a prompt Pilot holds under the boundary's launch nor the next"
                " under it"
            ]
        causes = [
            f"launch {boundary.launch + place}: the call carries fewer prompts"
            " than Pilot holds under it"
            for place, launch_id in enumerate(since)
            if len(launches[place].prompts) + (0 if place else kept)
            < received.get(launch_id, 0)
        ]
        if kept < under and launches[0].prompts:
            received_at = self.db.scalars(
                select(Prompt.received_at)
                .where(Prompt.launch_id == since[0])
                .order_by(Prompt.id)
                .offset(kept)
                .limit(1)
            ).one()
            first = launches[0].prompts[0].received_at
            if first != received_at:
                causes.append(
                    _not_held("prompt", boundary.prompt, "received", received_at, first)
                )
        return causes

    def _compaction_gaps(
        self,
        thread_id: uuid.UUID,
        compactions: list[PublishedCompactionSchema],
        boundary: PublishedBoundarySchema,
    ) -> list[str]:
        """Why an appended call's Compactions do not continue the
        Transcript's as Pilot holds them, each in a line."""
        held = self.db.scalars(
            select(Compaction.at)
            .where(Compaction.transcript_id == thread_id)
            .order_by(Compaction.id)
        ).all()
        since = held[boundary.compaction - 1 :]
        if len(held) < boundary.compaction - 1:
            return [
                f"the boundary's `compaction` is {boundary.compaction}, and Pilot"
                f" holds {len(held)} compactions"
            ]
        if len(compactions) < len(since):
            return [
                f"the call carries {len(compactions)} compactions from its"
                f" boundary on, and Pilot holds {len(since)}"
            ]
        if since and compactions[0].at != since[0]:
            return [
                _not_held(
                    "compaction",
                    boundary.compaction,
                    "made",
                    since[0],
                    compactions[0].at,
                )
            ]
        return []

    def _call_gaps(
        self,
        thread_id: uuid.UUID,
        calls: list[PublishedCallSchema],
        boundary: PublishedBoundarySchema,
        causes: list[str],
    ) -> dict[str, int]:
        """Add to `causes` why an appended call's Calls and their Tool Calls
        do not continue the Transcript's as Pilot holds them, each in a line;
        the id of each Call before the boundary that one of them names as
        its predecessor, by `message_id`."""
        carried = {call.message_id for call in calls}
        outside = {
            call.predecessor for call in calls if call.predecessor is not None
        } - carried
        held = self.db.execute(
            select(Call.message_id, Call.id, Call.position).where(
                Call.transcript_id == thread_id,
                (Call.position >= boundary.call)
                | Call.message_id.in_(sorted(carried | outside)),
            )
        ).all()
        before = self.db.scalars(
            select(func.count())
            .select_from(Call)
            .where(Call.transcript_id == thread_id, Call.position < boundary.call)
        ).one()
        if before < boundary.call - 1:
            causes.append(
                f"the boundary's `call` is {boundary.call}, and Pilot holds"
                f" {before} calls"
            )
        lacking = sum(
            row.position >= boundary.call and row.message_id not in carried
            for row in held
        )
        if lacking:
            causes.append(
                f"the call lacks {lacking} of the calls Pilot holds from its"
                " boundary on"
            )
        earlier: dict[str, int] = {
            row.message_id: row.id for row in held if row.position < boundary.call
        }
        for call in calls:
            if call.message_id in earlier:
                causes.append(
                    f"call `{call.message_id}`: Pilot holds it before the boundary"
                )
            if call.predecessor in outside and call.predecessor not in earlier:
                causes.append(
                    f"call `{call.message_id}`: `predecessor` `{call.predecessor}`"
                    " is no call Pilot holds before the boundary"
                )

        requested = [
            tool_call.tool_use_id for call in calls for tool_call in call.tool_calls
        ]
        if requested:
            causes.extend(
                f"tool call `{tool_use_id}`: Pilot holds it under a call before"
                " the boundary"
                for tool_use_id in self.db.scalars(
                    select(ToolCall.tool_use_id)
                    .join(Call, Call.id == ToolCall.call_id)
                    .where(
                        ToolCall.transcript_id == thread_id,
                        Call.position < boundary.call,
                        ToolCall.tool_use_id.in_(requested),
                    )
                    .order_by(ToolCall.id)
                )
            )
        return {
            message_id: earlier[message_id] for message_id in outside & earlier.keys()
        }

    def _adopted_by(self, publication: _Publication) -> uuid.UUID | None:
        """The id of the adopted Project of the group the call names, none
        where it names none. A Session of Pilot's ran the Transcript where
        one runs a Launch of it, or names its conversation, itself or by a
        step, while no Project has adopted it: one adopted before a Session
        named it stays adopted, its Launches off that Session
        (`launch_placement.place_launches`).

        Raises:
            TranscriptNotAdoptableException: a Session of Pilot's ran the
                Transcript (DB 539); nothing is written.
            NoServiceUserException: no Project holds the group, and the
                stage has no service user; nothing is written.
        """
        group = publication.group
        if group is None:
            return None
        conversation = publication.session_id
        ran = self.db.scalar(
            select(
                exists().where(
                    Launch.transcript_id == Transcript.id,
                    Transcript.session_id == conversation,
                    Launch.session_id.is_not(None),
                )
                | (
                    (
                        exists().where(AgentSession.conversation_id == conversation)
                        | exists().where(StepTranscript.session_id == conversation)
                    )
                    & ~exists().where(
                        Transcript.session_id == conversation,
                        Transcript.adopted_project_id.is_not(None),
                    )
                )
            )
        )
        if ran:
            raise TranscriptNotAdoptableException(_name(publication), group.key)
        return self.adoption_service.adopt(group.key, group.name, group.summary)

    def _meet_references(self, publication: PublicationSchema) -> None:
        """A row for each reference code the call names that Pilot has not
        met. The entities in one order and each one's codes in theirs, so
        that two publications wait on each other one way round only."""
        launches = publication.launches
        calls = publication.calls
        requested = [tool_call for call in calls for tool_call in call.tool_calls]
        events = [event for call in calls for event in call.events]
        self._meet(
            Component,
            [COLLECTOR, LABELLER if publication.labelling is not None else None]
            + [used.component for launch in launches for used in launch.components],
        )
        self._meet(
            CompactionTrigger,
            [compaction.trigger for compaction in publication.compactions],
        )
        self._meet(MissCause, [call.miss_cause for call in calls])
        price_as_family(
            self.db,
            self._meet(
                Model,
                [call.model for call in calls]
                + [call.requested_model for call in calls],
            ),
        )
        self._meet(
            PromptSource,
            [prompt.source for launch in launches for prompt in launch.prompts],
        )
        self._meet(StopReason, [call.stop_reason for call in calls])
        self._meet(
            ContextPartKind,
            [part.kind for call in calls for part in call.context_parts],
        )
        self._meet(DenialKind, [tool_call.denial_kind for tool_call in requested])
        self._meet(
            EventKind,
            [event.kind for event in events],
            {event.kind: {"is_error": event.is_error} for event in events},
        )
        self._meet(
            Tool,
            [tool_call.tool for tool_call in requested],
            {
                tool_call.tool: {"mcp_server": tool_call.mcp_server}
                for tool_call in requested
            },
        )

    def _meet(
        self,
        entity: type[Any],
        codes: Sequence[str | None],
        facts: Mapping[str, dict[str, Any]] | None = None,
    ) -> list[str]:
        """Write the reference entity's row of each code Pilot has not met,
        named by its code, with the `facts` the call gives of its category;
        returned are those codes."""
        named = {code for code in codes if code is not None}
        if not named:
            return []
        met: set[str] = set(
            self.db.scalars(select(entity.code).where(entity.code.in_(named)))
        )
        unmet = sorted(named - met)
        if unmet:
            after_commit(self.catalogue_service.drop)
            # The code is the arbiter: Event Kind's and Context Part Kind's
            # place in the labeller's list is unique and deferrable, which no
            # ON CONFLICT takes as one.
            self.db.execute(
                pg_insert(entity).on_conflict_do_nothing(index_elements=["code"]),
                [
                    {"code": code, "name": code} | (facts[code] if facts else {})
                    for code in unmet
                ],
            )
        return unmet

    def _versions(self, publication: PublicationSchema) -> dict[_Version, int]:
        """The id of each Component Version the call names. One Pilot has not
        met is written, and one it has takes the release time the call gives."""
        collector = publication.collector
        named: dict[_Version, datetime | None] = {
            (COLLECTOR, collector.version): collector.released_at
        }
        if publication.labelling is not None:
            named[LABELLER, publication.labelling.version] = None
        for launch in publication.launches:
            for used in launch.components:
                version = (used.component, used.version)
                named[version] = used.released_at or named.get(version)
        return self._version_ids(named)

    def _version_ids(
        self, named: dict[_Version, datetime | None]
    ) -> dict[_Version, int]:
        """The id of each Component Version of `named`. One Pilot has not met
        is written, and one it has takes the release time `named` gives."""
        held = self._held_versions(named)
        unmet = sorted(named.keys() - held.keys())
        if unmet:
            self.db.execute(
                pg_insert(ComponentVersion).on_conflict_do_nothing(
                    index_elements=["component_code", "version"]
                ),
                [
                    {
                        "component_code": component,
                        "version": version,
                        "released_at": named[component, version],
                    }
                    for component, version in unmet
                ],
            )
            held = self._held_versions(named)
        for version, released_at in named.items():
            if released_at is not None:
                held[version].released_at = released_at
        return {version: row.id for version, row in held.items()}

    def _held_versions(
        self, named: dict[_Version, datetime | None]
    ) -> dict[_Version, ComponentVersion]:
        rows = self.db.scalars(
            select(ComponentVersion).where(
                tuple_(ComponentVersion.component_code, ComponentVersion.version).in_(
                    list(named)
                )
            )
        )
        return {(row.component_code, row.version): row for row in rows}

    def _environment(self, env_id: str) -> None:
        """Write the Environment of that id where Pilot has none: as the
        fleet stream reports it, its name and exemption with it. One the
        stream has not given, and any while it is down, is named by its id
        and not exempt, with no `last_seen_at`: a row no report of the
        controller's has reached, which Pilot's first touch of the
        environment asks the controller about
        (`EnvironmentService.ensure_environment`)."""
        held = self.db.scalar(select(Environment.id).where(Environment.id == env_id))
        if held is None:
            report = self.fleet_consumer.environment(env_id)
            columns = (
                {"name": env_id, "exempt": False}
                if report is None
                else reported_columns(report, datetime.now(UTC))
            )
            self.db.execute(
                pg_insert(Environment)
                .values(id=env_id, **columns)
                .on_conflict_do_nothing(index_elements=["id"])
            )

    def _thread(
        self,
        publication: PublicationSchema,
        versions: dict[_Version, int],
        repositories: dict[str, int],
        adopted_by: uuid.UUID | None,
    ) -> uuid.UUID:
        """The Transcript's row as the call has it, its `replayed_size` its
        file's size after a whole call alone (DB 605), with its first and its
        last Call's time as the call leaves them; its id. One with a
        labelling is adopted by the Project `adopted_by`, under the
        labeller's version and stamp it names; one with none keeps its
        adoption and its labeller's version, and holds no stamp. A sub-agent's
        thread is under its main thread where Pilot holds that one, and a
        main thread first held takes the sub-agents' threads that came before
        it."""
        facts: dict[str, Any] = {
            "working_directory": publication.working_directory,
            "repository_id": None,
            "environment_id": None,
            "spawned_by_tool_use_id": publication.spawned_by,
            "agent_type": publication.agent_type,
            "description": publication.description,
            "file_size": publication.file_size,
            "file_modified_at": publication.file_modified_at,
            "collected_at": datetime.now(UTC),
            "read_under_id": versions[COLLECTOR, publication.collector.version],
            "records_stamp": None,
        }
        labelling = publication.labelling
        if labelling is not None:
            facts |= {
                "adopted_project_id": adopted_by,
                "labelled_under_id": versions[LABELLER, labelling.version],
                "records_stamp": labelling.stamp,
            }
        if publication.appended is None:
            facts["replayed_size"] = publication.file_size
        if publication.repository is not None:
            facts["repository_id"] = repositories[publication.repository]
        if publication.environment is not None:
            self._environment(publication.environment)
            facts["environment_id"] = publication.environment
        if publication.agent_id is not None:
            facts["main_id"] = self.db.scalar(
                select(Transcript.id).where(
                    Transcript.session_id == publication.session_id,
                    Transcript.agent_id.is_(None),
                )
            )

        held = self.db.scalar(
            update(Transcript)
            .where(
                Transcript.session_id == publication.session_id,
                Transcript.agent_id.is_not_distinct_from(publication.agent_id),
            )
            .values(facts | self._call_times(publication))
            .returning(Transcript.id)
            .execution_options(synchronize_session="fetch")
        )
        if held is not None:
            return held
        thread = Transcript(
            session_id=publication.session_id,
            agent_id=publication.agent_id,
            **facts,
            **self._call_times(publication),
        )
        self.db.add(thread)
        self.db.flush()
        if publication.agent_id is None:
            self.db.execute(
                update(Transcript)
                .where(
                    Transcript.session_id == publication.session_id,
                    Transcript.agent_id.is_not(None),
                    Transcript.main_id.is_(None),
                )
                .values(main_id=thread.id)
            )
        return thread.id

    def _call_times(self, publication: PublicationSchema) -> dict[str, Any]:
        """The Transcript's `first_call_at` and `last_call_at` once the call
        is written, where it moves them. The Calls before an appended call's
        boundary stand, so its first Call's time does: read from that Call
        where the row has none, a server from before these times having
        written it. Only a whole call writes a Transcript Pilot does not
        hold (`_continued`), whose times are the call's."""
        calls = publication.calls
        last = calls[-1].completed_at if calls else None
        appended = publication.appended
        if appended is None or appended.boundary.call == 1:
            return {
                "first_call_at": calls[0].completed_at if calls else None,
                "last_call_at": last,
            }
        if not calls:
            return {}
        first = (
            select(Call.completed_at)
            .where(Call.transcript_id == Transcript.id, Call.position == 1)
            .scalar_subquery()
        )
        return {
            "first_call_at": func.coalesce(Transcript.first_call_at, first),
            "last_call_at": last,
        }

    def _join(self, session_id: str) -> None:
        """Join each sub-agent's thread of the conversation to the Tool Call
        it names as its spawning call: the one of that `tool_use_id` in
        another thread of the conversation, and none where no thread or more
        than one holds it. A thread joined to that Tool Call already is not
        written."""
        holder = aliased(Transcript)
        spawning = (
            select(func.min(ToolCall.id))
            .join(holder, holder.id == ToolCall.transcript_id)
            .where(
                holder.session_id == Transcript.session_id,
                holder.id != Transcript.id,
                ToolCall.tool_use_id == Transcript.spawned_by_tool_use_id,
            )
            .having(func.count() == 1)
            .correlate(Transcript)
            .scalar_subquery()
        )
        self.db.execute(
            update(Transcript)
            .where(
                Transcript.session_id == session_id,
                Transcript.agent_id.is_not(None),
                Transcript.spawned_by_id.is_distinct_from(spawning),
            )
            .values(spawned_by_id=spawning)
        )
