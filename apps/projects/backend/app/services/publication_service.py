"""A collector's publication of one transcript, written into the record (DB
decisions 79 and 81; F152.3, F152.4).

A whole publication leaves Pilot holding what the call says of the
Transcript, in the caller's transaction, and writes only the rows that
differ, compared with what Pilot holds in the statements that write them
(`bulk_write`): no row Pilot holds of the Transcript's facts is loaded. A
row keeps its identity, and whatever Pilot set on it, wherever the
call names the same fact again: a Call by its `message_id`, a Tool Call by
its `tool_use_id`, a Launch by its place among its Transcript's Launches, a
Prompt, a Hook Run, a Compaction, an Event and a Context Part by their place
under their parent. A row's place is its rank by `id` among its parent's
rows: a row is only ever added after the last and removed from the end.

What Pilot holds of the Transcript that the call no longer names goes, with
what hangs on it: Pilot follows the file (DB decision 81 point 4; F152.17).
The Transcript itself never goes (F119.2).

An appended publication, of a file that grew and nothing else, is the same
write from its boundary on (DB decision 81 point 1; F152.15): what Pilot
holds before the boundary's places is neither read as the call's nor
written. It is taken only where it continues what Pilot holds (`_continued`),
so it removes no Launch, Prompt, Compaction or Call; any other is refused,
for the collector to publish the transcript whole.

A whole publication of the file Pilot holds, read by the collector's version
Pilot holds it under, while part of it was taken appended, is the replay at
rest (DB decision 81 point 2; F152.16). It writes a row only where what the
appended calls left is not what the file read whole gives, and those rows
are logged with the Transcript.

Publications of one conversation, its main thread's and its sub-agents',
take turns, so that a sub-agent's thread finds its main thread and its
spawning Tool Call whichever comes first.

A main thread's Launches that a Turn of Pilot's started, or a driver under
a Session whose step names the thread, are placed under their Session and
Turn as the write ends (`launch_placement`; DB decision 79 point 7), and a
Launch the call names again keeps what it was placed under.

A Call is written with its cost, at the Prices in force (`price_service`; DB
548), and a Model the call is the first to name with the Model it is priced
as. A publication writes under the Prices' turn, so that a load of the price
file prices every Call written before it.

A Call is written with its other caches too, its wait, whether it is a
rewind, a cache miss or past the cache's lifetime, and the Launch it was made
in, and its Transcript with its first and its last Call's time (`call_caches`;
`design/database/physical-appendix.md`, Derived caches). A main thread's
publication leaves each Call of its sub-agents' threads in the Launch that
holds it.

A call's labelling replaces every label Pilot holds of the Transcript, in the
same transaction as its facts (`label_write`; DB decision 81, assertion 561),
under the labeller's version and stamp it names; an appended call's replaces
the labels from its boundary on, and is taken only where it continues the
labels Pilot holds, under their stamp and their version's major. The facts
are the Events and Context Parts the collector read and the labels those the
labeller gave, so that a publication's facts never remove or overwrite a
label, nor its labels a fact, but for the carve: a Call's labelled Context
Parts are carved out of its opening prompt's, stored as what the collector
counted less them. A call
with no labelling, made while no labeller answered for the Transcript, writes
its facts and leaves every label Pilot holds of it as it stands, its adoption
included, and its stamp none, so that the labeller's next answer differs from
it (F152.2, F152.6).

A Tool Call is written with the commits it made, each held at once with its
Repository, its subject and its hash as the call showed it and no lines, and
with its file edits (`commit_write`; DB Tests, builds and commits): facts of
the Tool Call, which go with it, but for what a read of its Repository gave a
Commit, which stays.

A main thread whose labelling names a group is adopted by the group's adopted
Project, which the call makes where Pilot has none (`adoption_service`;
F152.8), and by none where its labelling names none: the label is the
labeller's. A Transcript a Session of Pilot's ran is adopted by no Project (DB
539), so a group named for one is refused.

A publication of a Transcript's labels alone (`publish_labels`; F152.3), for a
file Pilot holds as the collector read it, writes its labelling as a whole
call's is written, its labels checked against the rows Pilot holds and its
carve applied to the opening prompts Pilot holds, and no fact. It is taken
only where Pilot holds the file the call builds on and the labels fit what
Pilot holds of it; any other is refused, for the collector to publish the
transcript whole.
"""

import hmac
import re
from datetime import UTC, datetime

from pilot_collection.inventory import HeldTranscriptSchema, InventorySchema
from pilot_collection.publication import (
    LabelsPublicationSchema,
    PublicationSchema,
    PublishedBoundarySchema,
    PublishedCallSchema,
)
from sqlalchemy import select, update
from sqlalchemy.orm import aliased

from app.exceptions import (
    AuthenticationException,
    CollectorProtocolUnsupportedException,
    LabelsNotAloneException,
    PublicationInvalidException,
)
from app.models import Component, ComponentVersion, Transcript
from app.models.call import RECORDED_ELSEWHERE
from app.services import labeller_context
from app.services.adoption_service import group_faults
from app.services.call_caches import hold_sub_agents_calls
from app.services.commit_write import commits_turn, made_faults
from app.services.label_write import (
    LABELLER,
    carve,
    carve_faults,
    fit_faults,
    labelling_faults,
    openings,
    own_faults,
)
from app.services.launch_placement import conversation_turn, place_launches
from app.services.price_service import prices_turn
from app.services.publication_clock import PublicationClock
from app.services.publication_facts import _name, _Publication, _Version
from app.services.publication_transcript import TranscriptLayer

COLLECTOR_PROTOCOL_MIN = 1
"""The oldest protocol version the server takes of a collector."""

COLLECTOR_PROTOCOL_MAX = 3
"""The newest protocol version the server takes of a collector. A change to a
request or response shape of the collector's routes bumps it, and
`COLLECTOR_PROTOCOL_MIN` with it when the server cannot serve the old
collector."""

_VERSION = re.compile(r"[0-9]+")

HOOK = "hook"
"""The Denial Kind of a Tool Call a hook blocked."""

_WHOLE = PublishedBoundarySchema(call=1, launch=1, prompt=1, compaction=1)
"""Where a whole call starts: at the file's first of each."""


def _form(publication: _Publication) -> str:
    """The call's form as its line names it (`PublicationClock`)."""
    if isinstance(publication, LabelsPublicationSchema):
        return "labels alone"
    form = "whole" if publication.appended is None else "appended"
    labels = "without" if publication.labelling is None else "with"
    return f"{form} {labels} labels"


def _faults(publication: PublicationSchema) -> list[str]:
    """What in the call contradicts the call itself or the record's rules for
    a Transcript (DB 534, 536, 541, 542, 545, 560, 587), each in a line. A
    predecessor an appended call does not carry is left to `_continued`."""
    found: list[str] = []
    appended = publication.appended
    if appended is not None and publication.file_size <= appended.builds_on.file_size:
        found.append("an appended call's file is no larger than the one it builds on")
    found.extend(_thread_faults(publication))
    if publication.group is not None:
        found.extend(group_faults(publication.group.name, publication.group.summary))
    found.extend(labelling_faults(publication))
    found.extend(made_faults(publication))
    found.extend(_component_faults(publication))
    found.extend(_call_faults(publication))
    return found


def _thread_faults(publication: PublicationSchema) -> list[str]:
    """What the call names that its thread, a main thread or a sub-agent's,
    does not have, each in a line."""
    if publication.agent_id is None:
        return [
            f"a main thread has no `{fact}`"
            for fact in ("agent_type", "description", "spawned_by")
            if getattr(publication, fact) is not None
        ]
    found: list[str] = []
    if publication.environment is not None:
        found.append("a sub-agent's thread is hosted by no environment")
    if publication.launches:
        found.append("a sub-agent's thread has no launches")
    if publication.group is not None:
        found.append("a sub-agent's thread names no `group`")
    return found


def _component_faults(publication: PublicationSchema) -> list[str]:
    """A component a launch names in two versions, and a version of a
    component the call gives two release times, each in a line."""
    found: list[str] = []
    released: dict[_Version, datetime] = {}
    for place, launch in enumerate(publication.launches, start=1):
        components: set[str] = set()
        for used in launch.components:
            if used.component in components:
                found.append(
                    f"launch {place}: two versions of the component `{used.component}`"
                )
            components.add(used.component)
            if used.released_at is None:
                continue
            version = (used.component, used.version)
            if released.setdefault(version, used.released_at) != used.released_at:
                found.append(
                    f"version `{used.version}` of the component"
                    f" `{used.component}` is given two release times"
                )
    return found


def _call_faults(publication: PublicationSchema) -> list[str]:
    """What the call's Calls contradict, each Call's own faults, its Tool
    Calls' and its Events', in the Calls' order, each in a line."""
    found: list[str] = []
    appended = publication.appended
    boundary = _WHOLE if appended is None else appended.boundary
    prompts = boundary.prompt - 1
    prompts += sum(len(launch.prompts) for launch in publication.launches)
    compactions = boundary.compaction - 1 + len(publication.compactions)
    carried = {call.message_id for call in publication.calls}
    earlier: set[str] = set()
    requested: set[str] = set()
    servers: dict[str, str | None] = {}
    errors: dict[str, bool] = {}
    for call in publication.calls:
        named = f"call `{call.message_id}`"
        if call.message_id in earlier:
            found.append(f"{named}: named twice")
        if call.prompt is not None and call.prompt > prompts:
            found.append(
                f"{named}: `prompt` {call.prompt} is past the transcript's"
                f" {prompts} prompts"
            )
        if call.compaction is not None and call.compaction > compactions:
            found.append(
                f"{named}: `compaction` {call.compaction} is past the transcript's"
                f" {compactions} compactions"
            )
        if (
            call.predecessor is not None
            and call.predecessor not in earlier
            and (appended is None or call.predecessor in carried)
        ):
            found.append(
                f"{named}: `predecessor` `{call.predecessor}` is no earlier call"
            )
        if call.requested_model == call.model:
            found.append(f"{named}: `requested_model` is its `model`")
        earlier.add(call.message_id)
        found.extend(_tool_call_faults(call, named, requested, servers))
        found.extend(_event_faults(call, named, errors))
    return found


def _tool_call_faults(
    call: PublishedCallSchema,
    named: str,
    requested: set[str],
    servers: dict[str, str | None],
) -> list[str]:
    """What a Call's Tool Calls contradict, each in a line, `named` the
    Call: `requested` takes each Tool Call's id and `servers` each tool's
    MCP server, across the call's Calls."""
    found: list[str] = []
    for tool_call in call.tool_calls:
        asked = f"{named}: tool call `{tool_call.tool_use_id}`"
        if tool_call.tool_use_id in requested:
            found.append(f"{asked}: named twice")
        requested.add(tool_call.tool_use_id)
        if tool_call.exit_code == 0:
            found.append(f"{asked}: `exit_code` is 0")
        if tool_call.denial_kind == HOOK and not tool_call.failed:
            found.append(f"{asked}: denied by a hook and not `failed`")
        server = servers.setdefault(tool_call.tool, tool_call.mcp_server)
        if server != tool_call.mcp_server:
            found.append(
                f"{asked}: the tool `{tool_call.tool}` is given two `mcp_server`s"
            )
    return found


def _event_faults(
    call: PublishedCallSchema, named: str, errors: dict[str, bool]
) -> list[str]:
    """What a Call's Events contradict, each in a line, `named` the Call:
    `errors` takes whether each Event Kind is an error, across the call's
    Calls."""
    found: list[str] = []
    for place, event in enumerate(call.events, start=1):
        marked = f"{named}: event {place}"
        if event.kind in RECORDED_ELSEWHERE:
            found.append(
                f"{marked}: an occurrence of the kind `{event.kind}` is no event"
            )
        if errors.setdefault(event.kind, event.is_error) != event.is_error:
            found.append(
                f"{marked}: the kind `{event.kind}` is given as an error and as none"
            )
    return found


def _alone_faults(publication: LabelsPublicationSchema) -> list[str]:
    """What in a call of a Transcript's labels alone contradicts the call
    itself or the record's rules for labels, whatever rows they label, each
    in a line."""
    found: list[str] = []
    group = publication.group
    if group is not None:
        if publication.agent_id is not None:
            found.append("a sub-agent's thread names no `group`")
        found.extend(group_faults(group.name, group.summary))
    return found + own_faults(
        publication.labelling, publication.agent_id, appended=False
    )


class PublicationService(TranscriptLayer):
    """Admits a collector's call, hands a walk Pilot's inventory, and writes
    a publication into the record on the caller's transaction."""

    def admit(self, authorization: str | None, protocol: str | None) -> None:
        """Let a collector's call through, its two headers' values given.

        Refused, in this order: without the collector's bearer, and always
        while `COLLECTOR_TOKEN` is empty; in a protocol version outside the
        accepted range. A refused call touches nothing.

        Raises:
            AuthenticationException: the call does not carry the bearer.
            CollectorProtocolUnsupportedException: the version is outside
                the range, or the call names none.
        """
        token = self.app_settings.collector_token
        if not token or not hmac.compare_digest(
            (authorization or "").encode(), f"Bearer {token}".encode()
        ):
            raise AuthenticationException(
                "Cannot take the collector's call because the request does not"
                " carry the collector's bearer"
            )
        if (
            protocol is None
            or not _VERSION.fullmatch(protocol)
            or not COLLECTOR_PROTOCOL_MIN <= int(protocol) <= COLLECTOR_PROTOCOL_MAX
        ):
            raise CollectorProtocolUnsupportedException(
                protocol, COLLECTOR_PROTOCOL_MIN, COLLECTOR_PROTOCOL_MAX
            )

    def inventory(self) -> InventorySchema:
        """What Pilot holds, for a walk to compare the home against and to
        hand the labeller (F152.2): every Transcript with its collection
        record and the labeller's version and stamp its labels were written
        under, in one read, by `session_id`, a main thread before its
        sub-agents'; every conversation a Session of Pilot's ran, with what
        the labeller is handed with it (`labeller_context`); and the walk's
        two settings."""
        labeller = aliased(ComponentVersion)
        held = self.db.execute(
            select(
                Transcript.session_id,
                Transcript.agent_id,
                Transcript.file_size,
                Transcript.file_modified_at,
                Transcript.replayed_size,
                ComponentVersion.version.label("collector"),
                labeller.version.label("labeller"),
                Transcript.records_stamp.label("stamp"),
            )
            .join(ComponentVersion, ComponentVersion.id == Transcript.read_under_id)
            .outerjoin(labeller, labeller.id == Transcript.labelled_under_id)
            .order_by(Transcript.session_id, Transcript.agent_id.nulls_first())
        )
        return InventorySchema(
            walk_interval_seconds=self.app_settings.collector_walk_interval_seconds,
            settling_seconds=self.app_settings.collector_settling_seconds,
            transcripts=[
                HeldTranscriptSchema.model_validate(row, from_attributes=True)
                for row in held
            ],
            conversations=labeller_context.conversations(self.db),
        )

    def publish(
        self, publication: PublicationSchema, clock: PublicationClock | None = None
    ) -> Transcript:
        """Take a publication of one Transcript, whole or appended, and
        return its row. `clock` is the call's, which names the Transcript
        and starts each phase of the write as it goes through it: its
        checks, its turns, its facts, its labels and the placing that
        follows; none, for a publication no call made.

        After a whole one its `replayed_size` is its `file_size` (DB 605). A
        Call Pilot held of it that the call no longer names is removed with
        what hangs on it, and their number logged. The rows its replay at
        rest writes are logged with it (`_replayed`). After an appended one
        Pilot holds what the call carries from its boundary on, its labels
        among it, what lies before it as it was, and `replayed_size` as it
        stood. After either,
        each Launch of a main thread that a Turn of Pilot's started, or a
        driver under a Session whose step names the thread, stands under
        its Session and Turn (DB 538). After one with a labelling the
        Transcript holds its labels and no other, under the labeller's
        version and stamp it names, and a main thread is adopted by the
        adopted Project of the `group` the call names, made where no Project
        holds the group and renamed where the group was, and by none where
        the call names none; after one with none it holds the labels it held
        and no stamp. After either, each Call's opening prompt's Context
        Part is what the collector counted less the Call's labelled Context
        Parts. After either, each Tool Call it carries holds the commits it
        made and its file edits as the call names them, a Commit read from
        its Repository keeping what the read gave it, and a commit whose hash
        Pilot holds as another's not held again. After either, each Call
        it carries holds its cost at the Prices in force, none where a kind
        it counts tokens of has no Price, and its other caches
        (`call_caches`); the Transcript holds its first and its last Call's
        time; and each Call of a main thread's sub-agents' threads is in
        the Launch that holds it (DB 543).

        An Environment, a Repository, a Component Version and a reference
        code the call names that Pilot has no row for are written, the
        Environment by its id, and as Agents has it once the call has
        committed (`mention_environment`), the code as its own name and with
        what the call says of its category, a Model with the Model it is
        priced as; one Pilot has met stands as it is.

        Raises:
            PublicationInvalidException: the call has faults, its labelling
                names a value no list of the labeller's declares or a row
                Pilot does not hold, or the labelled Context Parts it keeps
                do not fit in their Call's opening prompt; nothing is
                written.
            PublicationNotAppendableException: an appended call does not
                continue what Pilot holds of the Transcript, its facts or its
                labels; nothing is written.
            TranscriptNotAdoptableException: the call names a group for a
                Transcript a Session of Pilot's ran; nothing is written.
            NoServiceUserException: the call names a group no Project
                holds, and the stage has no service user to make its
                Project; nothing is written.
        """
        if clock is None:
            clock = PublicationClock()
        clock.names(_name(publication), _form(publication), len(publication.calls))
        clock.start("checks")
        found = _faults(publication)
        if found:
            raise PublicationInvalidException(_name(publication), found)
        clock.start("turns")
        conversation_turn(self.db, publication.session_id)
        prices_turn(self.db)
        commits_turn(self.db)
        clock.start("checks")
        boundary = _WHOLE
        ids: dict[str, int] = {}
        held = self._held(publication)
        labelling = publication.labelling
        kept = {} if held is None else self._labels.carved(held.id)
        if labelling is None:
            carved = kept
            found = carve_faults(
                openings(publication.calls),
                kept,
                "the labelled context parts Pilot holds",
            )
        else:
            carved = carve(labelling)
            found = self._labels.faults(labelling)
        if found:
            raise PublicationInvalidException(_name(publication), found)
        if publication.appended is not None:
            boundary = publication.appended.boundary
            ids = self._continued(publication, publication.appended, held)
        adopted_by = self._adopted_by(publication)
        clock.start("facts")
        self._meet_references(publication)
        versions = self._versions(publication)
        repositories = self._commits.repositories(publication)
        thread_id = self._thread(publication, versions, repositories, adopted_by)
        with self._replayed(publication, held):
            if labelling is not None:
                clock.start("labels")
                self._labels.segments(thread_id, labelling, self._labelled)
                clock.start("facts")
            self._facts(
                thread_id,
                publication,
                (versions, repositories),
                boundary,
                ids,
                (kept, carved),
            )
            if labelling is not None:
                clock.start("labels")
                self._labels.write(thread_id, labelling, boundary, self._labelled)
        clock.start("placing")
        self._join(publication.session_id)
        if publication.agent_id is None:
            hold_sub_agents_calls(self.db, publication.session_id)
            place_launches(self.db, publication.session_id)
        return self.db.get_one(Transcript, thread_id)

    def publish_labels(
        self,
        publication: LabelsPublicationSchema,
        clock: PublicationClock | None = None,
    ) -> Transcript:
        """Take a publication of one Transcript's labels alone, and return
        its row. `clock` is the call's, as `publish` has it: its checks, its
        turn, its labels and the placing that follows.

        After it the Transcript holds the labelling's labels and no other,
        under the labeller's version and stamp it names, as after a whole
        publication with that labelling, and its `collected_at` is now; its
        facts stand, but for the carve: each Call's opening prompt's Context Part
        is what the collector counted less the Call's labelled Context
        Parts. A main thread is adopted by the adopted Project of the
        `group` the call names, made where no Project holds the group, and
        by none where it names none, and each of its Launches that a Turn
        of Pilot's started, or a driver under a Session whose step names the
        thread, stands under its Session and Turn (DB 538).

        Raises:
            PublicationInvalidException: the call has faults of its own, or
                its labelling names a value no list of the labeller's
                declares or a Document Pilot does not hold; nothing is
                written.
            LabelsNotAloneException: Pilot does not hold the Transcript at
                the size and time and under the collector's version the call
                builds on, or the labels do not fit the rows Pilot holds of
                it; nothing is written.
            TranscriptNotAdoptableException: the call names a group for a
                Transcript a Session of Pilot's ran; nothing is written.
            NoServiceUserException: the call names a group no Project
                holds, and the stage has no service user to make its
                Project; nothing is written.
        """
        if clock is None:
            clock = PublicationClock()
        name = _name(publication)
        labelling = publication.labelling
        clock.names(name, _form(publication), len(labelling.labels.calls))
        clock.start("checks")
        found = _alone_faults(publication)
        if found:
            raise PublicationInvalidException(name, found)
        clock.start("turns")
        conversation_turn(self.db, publication.session_id)
        clock.start("checks")
        held = self._held(publication)
        found = self._labels.faults(labelling)
        if found:
            raise PublicationInvalidException(name, found)
        base = publication.builds_on
        if held is None:
            raise LabelsNotAloneException(name, ["Pilot does not hold it"])
        if (held.file_size, held.file_modified_at, held.version) != (
            base.file_size,
            base.file_modified_at,
            base.collector,
        ):
            raise LabelsNotAloneException(
                name,
                [
                    "Pilot holds it at another size, time or collector's version"
                    " than the call builds on"
                ],
            )
        labelled, parts = self._labels.held(held.id)
        found = fit_faults(labelling, labelled)
        if found:
            raise LabelsNotAloneException(name, found)
        adopted_by = self._adopted_by(publication)
        clock.start("labels")
        self._meet(Component, [LABELLER])
        version = (LABELLER, labelling.version)
        labelled_under = self._version_ids({version: None})[version]
        self._labels.segments(held.id, labelling, self._labelled)
        self._labels.write(held.id, labelling, _WHOLE, self._labelled)
        self._labels.recarve(parts, labelled.opening, carve(labelling))
        self.db.execute(
            update(Transcript)
            .where(Transcript.id == held.id)
            .values(
                collected_at=datetime.now(UTC),
                adopted_project_id=adopted_by,
                labelled_under_id=labelled_under,
                records_stamp=labelling.stamp,
            )
            .execution_options(synchronize_session="fetch")
        )
        clock.start("placing")
        if publication.agent_id is None:
            place_launches(self.db, publication.session_id)
        return self.db.get_one(Transcript, held.id)
