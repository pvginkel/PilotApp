"""A publication's labelling: the labeller's labels of one Transcript, written
in its publication's transaction (F152.3, F152.6, F152.7; DB decisions 79.23
and 81, assertion 561).

A labelling replaces every label Pilot holds of the Transcript together, and
writes only the rows that differ, compared with what Pilot holds in the
statements that write them (`bulk_write`): no label row Pilot holds is
loaded. Its rows are the label columns of the Transcript's Launches, Calls
and Tool Calls, its Segments, Rule Breaches, labelled Events and Context
Parts, Test Runs with their Test Failures and CI Waits, and of a main thread
its Documents' Ask Category. A labelled Event or Context Part keeps its
identity by its place among its Call's labelled ones, a Test Run by its place
among its Transcript's. Work Units, Test Suites, Tests and CI Builds are
written by their keys and never removed: no one Transcript's labels own them.

A new Call is written with its labels (`call_labels`), so that its row is
written once: its Segments are written before it (`LabelWrite.segments`).

An appended call's labelling is the labeller's answer from the call's boundary
on, and replaces the labels from there on alone (F152.15; DB decision 81): the
Launches' from the boundary's Launch, the Segments' from the one its first Call
falls in, the Calls', their Tool Calls', Events', Context Parts', Test Runs'
and CI Waits' from its Call, and always the Test Runs of Work Units, which the
labeller gives on every answer for the Transcript that carries them, and the
Documents'. It is no relabel: it continues labels held under its stamp and its
version's major (`LabelWrite.gaps`), and the Transcript is labelled under its
version, so that all its labels are under one stamp and one major.

A labelled Context Part is a part of its Call's opening prompt, which the
collector counts whole: the publication stores that prompt's part as what the
collector counted less the Call's labelled parts (`carve`).

A labelling's faults are its own (`own_faults`), whatever rows it labels, or
of its fit with the rows it labels (`fit_faults`): a publication's facts, or,
for a Transcript's labels alone, the rows Pilot holds of it (`LabelWrite.held`),
whose opening prompts it carves again (`LabelWrite.recarve`).
"""

import uuid
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Self, cast

from pilot_collection.publication import (
    LabelledTestRunSchema,
    PublicationSchema,
    PublishedBoundarySchema,
    PublishedCallSchema,
    PublishedLabellingSchema,
    PublishedLabelsSchema,
    PublishedWorkUnitSchema,
)
from sqlalchemy import (
    BigInteger,
    Select,
    any_,
    delete,
    func,
    literal,
    select,
    text,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, distinct_on
from sqlalchemy.orm import Session

from app.models import (
    Call,
    CIBuild,
    CIWait,
    ContextPart,
    Document,
    Event,
    Launch,
    RuleBreach,
    Segment,
    Test,
    TestFailure,
    TestRun,
    TestSuite,
    ToolCall,
    WorkUnit,
    WorkUnitKindNesting,
    WorkUnitMeasure,
)
from app.models.label import PLACING
from app.services import bulk_write
from app.services.bulk_write import Wrote
from app.services.vocabulary_service import LISTS

LABELLER = "labeller"
"""The Component whose version a Transcript is labelled under."""

PROMPT = "prompt"
"""The collector's Context Part Kind of a Prompt a Call carries, out of which
the Call's labelled parts are carved."""

UNLABELLED: dict[str, None] = dict.fromkeys(
    ("wait_cause_code", "segment_position", "call_class_code", "avoidable_kind_code")
)
"""A Call's label columns, as a Call the labelling names none of holds
them."""


def major(version: str) -> str:
    """The major of the labeller's version, which alone relabels a
    Transcript whole where it differs (`labeller.md`, "Pilot relabels a
    conversation whole when the major differs")."""
    return version.split(".", 1)[0]


def call_labels(labelling: PublishedLabellingSchema) -> dict[str, dict[str, Any]]:
    """The label columns of each Call the labelling names, by its
    `message_id`; one it does not name holds `UNLABELLED`."""
    return {
        call.id: {
            "wait_cause_code": call.wait_cause,
            "segment_position": call.segment,
            "call_class_code": call.call_class,
            "avoidable_kind_code": call.avoidable_kind,
        }
        for call in labelling.labels.calls
    }


def carve(labelling: PublishedLabellingSchema) -> dict[str, int]:
    """The characters the labelling's Context Parts carve out of each Call's
    opening prompt, by its `message_id`."""
    carved: Counter[str] = Counter()
    for part in labelling.labels.context_parts:
        carved[part.call] += part.characters
    return dict(carved)


def openings(calls: Iterable[PublishedCallSchema]) -> dict[str, int | None]:
    """The characters of each Call's opening prompt, its first Context Part
    of the kind `PROMPT`, by its `message_id`; none where it carries none."""
    return {
        call.message_id: next(
            (part.characters for part in call.context_parts if part.kind == PROMPT),
            None,
        )
        for call in calls
    }


def carve_faults(
    opening: Mapping[str, int | None], carved: Mapping[str, int], whose: str
) -> list[str]:
    """Each Call whose opening prompt, `opening` its characters by the Call's
    `message_id` (`openings`), cannot hold the characters `carved` takes out
    of it; `whose` names the labelled parts."""
    found: list[str] = []
    for message_id, characters in opening.items():
        taken = carved.get(message_id, 0)
        if not taken:
            continue
        named = f"call `{message_id}`: {whose} carry {taken} characters"
        if characters is None:
            found.append(f"{named}, and it carries no `{PROMPT}` to carve them from")
        elif taken > characters:
            found.append(f"{named}, more than its opening `{PROMPT}`'s {characters}")
    return found


@dataclass(frozen=True)
class Labelled:
    """The rows a labelling labels, which its labels must fit: the places of
    the Launches, the Calls by `message_id` in their order with their opening
    prompts' characters (`openings`), the Tool Calls by `tool_use_id`, and
    whether they are an appended call's, from its boundary on. `has` and
    `whose` name what holds them in a fault: "the call has" and "of the
    call's" for a publication's facts, "Pilot holds" for those Pilot holds."""

    launches: range
    opening: dict[str, int | None]
    tool_calls: set[str]
    appended: bool
    has: str = "the call has"
    whose: str = "of the call's"

    @classmethod
    def of(cls, publication: PublicationSchema) -> Self:
        """The rows the publication carries."""
        appended = publication.appended
        first = 1 if appended is None else appended.boundary.launch
        return cls(
            launches=range(first, first + len(publication.launches)),
            opening=openings(publication.calls),
            tool_calls={
                tool_call.tool_use_id
                for call in publication.calls
                for tool_call in call.tool_calls
            },
            appended=appended is not None,
        )


def _twice(what: str, keys: Iterable[Any]) -> list[str]:
    return [
        f"{what} `{key}` is labelled {count} times"
        for key, count in Counter(keys).items()
        if count > 1
    ]


def labelling_faults(publication: PublicationSchema) -> list[str]:
    """What in the call's labelling contradicts the call itself or the
    record's rules for labels (DB 533, 552, 554), each in a line: its own
    faults and those of its fit with the call's rows. An appended call's
    labelling labels its rows from its boundary on."""
    labelling = publication.labelling
    if labelling is None:
        if publication.group is not None:
            return ["a call with no labelling names no `group`"]
        return []
    labelled = Labelled.of(publication)
    found = own_faults(labelling, publication.agent_id, labelled.appended)
    return found + fit_faults(labelling, labelled)


def own_faults(
    labelling: PublishedLabellingSchema, agent_id: str | None, appended: bool
) -> list[str]:
    """What in the labelling contradicts itself or the record's rules for
    labels, whatever rows it labels, each in a line: of a sub-agent's thread
    where `agent_id` is one, an appended call's where `appended`."""
    labels = labelling.labels
    found: list[str] = []
    if agent_id is not None and labels.documents:
        found.append("a sub-agent's thread labels no document")

    units = _unit_faults(labelling.units, found)
    found += _twice("launch", (launch.n for launch in labels.launches))
    found += [
        f"launch {launch.n}: the unit `{launch.work_unit}` is none of the"
        " call's `units`"
        for launch in labels.launches
        if launch.work_unit is not None and launch.work_unit not in units
    ]
    found += _twice("call", (call.id for call in labels.calls))
    if _positions(labels, appended) is None:
        found.append(
            "the segments' positions do not follow one another, in order"
            if appended
            else "the segments' positions are not 1 to their number, in order"
        )
    found += _twice(
        "tool call", (tool_call.tool_use_id for tool_call in labels.tool_calls)
    )
    for tool_call in labels.tool_calls:
        named = f"tool call `{tool_call.tool_use_id}`"
        if tool_call.effect_subject is not None and tool_call.effect_kind is None:
            found.append(f"{named}: an `effect_subject` with no `effect_kind`")
        found += _twice(f"{named}: the rule", tool_call.rules)

    suites = {suite.code for suite in labelling.test_suites}
    found += _twice("test suite", (suite.code for suite in labelling.test_suites))
    for place, run in enumerate(labels.test_runs, start=1):
        found += _run_faults(f"test run {place}", run, units, suites)

    builds = {(build.job, build.number) for build in labelling.ci_builds}
    found += _twice(
        "ci build", (f"{build.job} #{build.number}" for build in labelling.ci_builds)
    )
    found += _twice(
        "ci wait",
        (
            f"{wait.tool_use_id} on {wait.job} #{wait.number}"
            for wait in labels.ci_waits
        ),
    )
    found += [
        f"ci wait of `{wait.tool_use_id}`: {wait.job} #{wait.number} is none of"
        " the call's `ci_builds`"
        for wait in labels.ci_waits
        if (wait.job, wait.number) not in builds
    ]
    found += _twice("document", (document.id for document in labels.documents))
    return found


def fit_faults(labelling: PublishedLabellingSchema, labelled: Labelled) -> list[str]:
    """Where the labelling's labels do not fit the rows they label,
    `labelled`, each in a line: a label of a row it does not hold, before
    an appended call's boundary among them, Segments that do not run over
    its Calls in their order, and labelled Context Parts its Calls' opening
    prompts cannot hold."""
    labels = labelling.labels
    found: list[str] = []
    first, last = labelled.launches.start, labelled.launches.stop - 1
    for launch in labels.launches:
        if launch.n < first:
            found.append(
                f"launch {launch.n}: before the call's boundary, at launch {first}"
            )
        if launch.n > last:
            found.append(f"launch {launch.n}: {labelled.has} {last} launches")

    known = labelled.opening.keys()
    hung = [call.id for call in labels.calls]
    hung += [event.call for event in labels.events]
    hung += [part.call for part in labels.context_parts]
    found += [
        f"call `{call}`: no call {labelled.whose}" for call in hung if call not in known
    ]
    positions = _positions(labels, labelled.appended)
    if positions is not None:
        found += _cover_faults(labels, list(known), positions)
    requested = labelled.tool_calls
    found += [
        f"tool call `{tool_call.tool_use_id}`: no tool call {labelled.whose}"
        for tool_call in labels.tool_calls
        if tool_call.tool_use_id not in requested
    ]
    found += [
        f"test run {place}: `{run.tool_use_id}` is no tool call {labelled.whose}"
        for place, run in enumerate(labels.test_runs, start=1)
        if run.tool_use_id is not None and run.tool_use_id not in requested
    ]
    found += [
        f"ci wait of `{wait.tool_use_id}`: no tool call {labelled.whose}"
        for wait in labels.ci_waits
        if wait.tool_use_id not in requested
    ]
    found += carve_faults(
        labelled.opening, carve(labelling), "its labelled context parts"
    )
    return found


def _unit_faults(units: list[PublishedWorkUnitSchema], found: list[str]) -> set[str]:
    """Add to `found` what in the units contradicts their order or the
    record's rules; returned are their keys."""
    keys: set[str] = set()
    found += _twice("unit", (unit.key for unit in units))
    for unit in units:
        named = f"unit `{unit.key}`"
        for name in ("part_of", "occasioned_by"):
            above = getattr(unit, name)
            if above is not None and above not in keys:
                found.append(f"{named}: its `{name}` `{above}` is no unit before it")
        found += _twice(f"{named}: the measure", (m.measure for m in unit.measures))
        keys.add(unit.key)
    return keys


def _positions(labels: PublishedLabelsSchema, appended: bool) -> range | None:
    """The positions the Segments hold, one after another, from 1 on a
    whole call and from their first's on an appended one (DB 554); none
    where they do not."""
    positions = [segment.position for segment in labels.segments]
    start = positions[0] if appended and positions else 1
    held = range(start, start + len(positions))
    return held if positions == list(held) else None


def _cover_faults(
    labels: PublishedLabelsSchema, calls: list[str], positions: range
) -> list[str]:
    """Where the Segments, at `positions`, are not each a run of the Calls
    in their order that covers them, the first Call in the first (DB 554)."""
    falls = {call.id: call.segment for call in labels.calls}
    if not positions and not any(falls.values()):
        return []
    found: list[str] = []
    start, end = positions.start, positions.stop - 1
    last = start - 1
    for message_id in calls:
        place = falls.get(message_id)
        if place is None:
            found.append(f"call `{message_id}`: names no segment")
        elif not start <= place <= end:
            found.append(f"call `{message_id}`: names segment {place}, of none")
        elif place not in (last, last + 1):
            found.append(f"call `{message_id}`: segment {place} follows segment {last}")
        else:
            last = place
            continue
        return found
    if last < end:
        found.append(f"segment {last + 1} holds no call")
    return found


def _run_faults(
    named: str, run: LabelledTestRunSchema, units: set[str], suites: set[str]
) -> list[str]:
    found: list[str] = []
    if (run.tool_use_id is None) == (run.work_unit is None):
        found.append(f"{named}: run by exactly one of a tool call and a unit")
    if run.work_unit is not None and run.work_unit not in units:
        found.append(
            f"{named}: the unit `{run.work_unit}` is none of the call's `units`"
        )
    if run.suite not in suites:
        found.append(
            f"{named}: the suite `{run.suite}` is none of the call's `test_suites`"
        )
    found += _twice(f"{named}: the test", (failure.test for failure in run.failures))
    return found


def _named_codes(labelling: PublishedLabellingSchema) -> dict[str, set[str]]:
    """The codes the labelling names, by the declared list each is of."""
    labels = labelling.labels
    named: dict[str, list[str | None]] = {name: [] for name in LISTS}
    for unit in labelling.units:
        named["work_unit_kind"].append(unit.kind)
        named["rework_kind"].append(unit.rework_kind)
        named["unit_outcome"].append(unit.outcome)
        named["unit_measure"] += [measure.measure for measure in unit.measures]
    named["segment_kind"] += [segment.kind for segment in labels.segments]
    for call in labels.calls:
        named["wait_cause"].append(call.wait_cause)
        named["call_class"].append(call.call_class)
        named["avoidable_kind"].append(call.avoidable_kind)
    for tool_call in labels.tool_calls:
        named["command_class"].append(tool_call.command_class)
        named["tool_effect_kind"].append(tool_call.effect_kind)
        named["rule"] += tool_call.rules
    named["event_kind"] += [event.kind for event in labels.events]
    named["context_part_kind"] += [part.kind for part in labels.context_parts]
    named["build_result"] += [build.result for build in labelling.ci_builds]
    named["ask_category"] += [document.ask_category for document in labels.documents]
    return {
        name: {code for code in codes if code is not None}
        for name, codes in named.items()
        if any(code is not None for code in codes)
    }


class LabelWrite:
    """Writes a publication's labelling on the caller's transaction."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def faults(self, labelling: PublishedLabellingSchema) -> list[str]:
        """What the labelling names that Pilot does not hold, each in a line:
        a value no declared list holds now, the values a labeller declares
        before it publishes a label of them (F152.6); a unit placed in
        another where no nesting pairs their kinds (DB 551); a Document."""
        found: list[str] = []
        for name, codes in _named_codes(labelling).items():
            entity = LISTS[name]
            declared: set[str] = set(
                self.db.scalars(
                    select(entity.code).where(
                        entity.code.in_(sorted(codes)), entity.position.is_not(None)
                    )
                )
            )
            found += [
                f"`{name}` `{code}`: no value the labeller declares"
                for code in sorted(codes - declared)
            ]
        kinds = {unit.key: unit.kind for unit in labelling.units}
        placed = {
            unit.key: (unit.kind, kinds[unit.part_of])
            for unit in labelling.units
            if unit.part_of in kinds
        }
        if placed:
            nested = set(
                self.db.execute(
                    select(
                        WorkUnitKindNesting.inner_code, WorkUnitKindNesting.outer_code
                    ).where(
                        tuple_(
                            WorkUnitKindNesting.inner_code,
                            WorkUnitKindNesting.outer_code,
                        ).in_(sorted(set(placed.values())))
                    )
                )
            )
            found += [
                f"unit `{key}`: no nesting pairs a `{inner}` in a `{outer}`"
                for key, (inner, outer) in placed.items()
                if (inner, outer) not in nested
            ]
        documents = {document.id for document in labelling.labels.documents}
        if documents:
            held = set(
                self.db.scalars(select(Document.id).where(Document.id.in_(documents)))
            )
            found += [
                f"document `{document}`: no document Pilot holds"
                for document in sorted(documents - held, key=str)
            ]
        return found

    def carved(self, thread_id: uuid.UUID) -> dict[str, int]:
        """The characters the labelled Context Parts Pilot holds of the
        Transcript carve out of each Call's opening prompt, by the Call's
        `message_id`."""
        return {
            message_id: int(characters)
            for message_id, characters in self.db.execute(
                select(Call.message_id, func.sum(ContextPart.characters))
                .join(Call, Call.id == ContextPart.call_id)
                .where(Call.transcript_id == thread_id, ContextPart.labelled.is_(True))
                .group_by(Call.message_id)
            )
        }

    def held(self, thread_id: uuid.UUID) -> tuple[Labelled, dict[str, int]]:
        """The rows of the Transcript as Pilot holds them, which a labelling
        of its labels alone labels, each Call's opening prompt's characters
        as the collector counted them, the labelled parts Pilot holds added
        back (`carve`); and the id of each opening prompt's Context Part, by
        its Call's `message_id`."""
        launches = self.db.scalar(
            select(func.count())
            .select_from(Launch)
            .where(Launch.transcript_id == thread_id)
        )
        opening: dict[str, int | None] = dict.fromkeys(
            self.db.scalars(
                select(Call.message_id)
                .where(Call.transcript_id == thread_id)
                .order_by(Call.position)
            )
        )
        carved = self.carved(thread_id)
        parts: dict[str, int] = {}
        for message_id, part_id, characters in self.db.execute(
            select(Call.message_id, ContextPart.id, ContextPart.characters)
            .join(Call, Call.id == ContextPart.call_id)
            .where(
                Call.transcript_id == thread_id,
                ContextPart.labelled.is_(False),
                ContextPart.kind_code == PROMPT,
            )
            .ext(distinct_on(ContextPart.call_id))
            .order_by(ContextPart.call_id, ContextPart.id)
        ):
            parts[message_id] = part_id
            opening[message_id] = characters + carved.get(message_id, 0)
        tool_calls = set(
            self.db.scalars(
                select(ToolCall.tool_use_id).where(ToolCall.transcript_id == thread_id)
            )
        )
        labelled = Labelled(
            launches=range(1, (launches or 0) + 1),
            opening=opening,
            tool_calls=tool_calls,
            appended=False,
            has="Pilot holds",
            whose="Pilot holds",
        )
        return labelled, parts

    def recarve(
        self,
        parts: Mapping[str, int],
        opening: Mapping[str, int | None],
        carved: Mapping[str, int],
    ) -> None:
        """Hold each opening prompt's Context Part, `parts` its id by its
        Call's `message_id`, as the characters the collector counted,
        `opening`, less those the labelling's Context Parts carve out of it,
        `carved`: written where it differs."""
        bulk_write.write_differing(
            self.db,
            ContextPart,
            [
                {
                    "id": part_id,
                    "characters": cast(int, opening[message_id])
                    - carved.get(message_id, 0),
                }
                for message_id, part_id in parts.items()
            ],
        )

    def gaps(
        self,
        thread_id: uuid.UUID,
        held: tuple[str | None, str | None],
        labelling: PublishedLabellingSchema,
        boundary: PublishedBoundarySchema,
    ) -> list[str]:
        """Why an appended call's labelling does not continue the labels
        Pilot holds of the Transcript, `held` the labeller's version they are
        under and their stamp, each in a line: they are under another stamp
        or another major of the labeller's, or the labelling's first Segment
        is neither the one the Call before the boundary falls in nor the
        next, the first where the boundary's Call is the first, and none
        where the Call before falls in none."""
        labelled_under, stamp = held
        found: list[str] = []
        if stamp != labelling.stamp:
            found.append(
                "Pilot holds its labels under no stamp"
                if stamp is None
                else "Pilot holds its labels under another stamp than the labelling's"
            )
        if labelled_under is not None and major(labelled_under) != major(
            labelling.version
        ):
            found.append(
                f"Pilot holds its labels under the labeller's {labelled_under}, of"
                f" another major than the labelling's {labelling.version}"
            )
        before = (
            None
            if boundary.call == 1
            else self.db.scalar(
                select(Call.segment_position).where(
                    Call.transcript_id == thread_id,
                    Call.position == boundary.call - 1,
                )
            )
        )
        segments = labelling.labels.segments
        if before is not None:
            follows: tuple[int, ...] = (before, before + 1)
        else:
            follows = (1,) if boundary.call == 1 else ()
        held_in = "in none" if before is None else f"in segment {before}"
        if not segments and before is not None:
            found.append(
                "the labelling names no segment, and Pilot holds the call before"
                f" its boundary {held_in}"
            )
        if segments and segments[0].position not in follows:
            found.append(
                f"the labelling's segments start at {segments[0].position}, and"
                f" Pilot holds the call before its boundary {held_in}"
            )
        return found

    def segments(
        self, thread_id: uuid.UUID, labelling: PublishedLabellingSchema, wrote: Wrote
    ) -> None:
        """The Transcript's Segments from the labelling's first on as it
        gives them, written before the Calls are: the key on a Call's
        `segment_position` is checked at each statement, so a new Call
        written with its labels finds its Segment. One past the labelling's
        last stands until `write` has moved every Call off it."""
        segments = labelling.labels.segments
        if not segments:
            return
        held: dict[int, int] = dict(
            self.db.execute(
                select(Segment.position, Segment.id).where(
                    Segment.transcript_id == thread_id,
                    Segment.position >= segments[0].position,
                )
            ).all()
        )
        wrote(
            Segment,
            bulk_write.write_differing(
                self.db,
                Segment,
                [
                    {"id": held[segment.position], "kind_code": segment.kind}
                    for segment in segments
                    if segment.position in held
                ],
            ),
        )
        wrote(
            Segment,
            self._new(
                Segment,
                [
                    {
                        "transcript_id": thread_id,
                        "position": segment.position,
                        "kind_code": segment.kind,
                    }
                    for segment in segments
                    if segment.position not in held
                ],
            ),
        )

    def write(
        self,
        thread_id: uuid.UUID,
        labelling: PublishedLabellingSchema,
        boundary: PublishedBoundarySchema,
        wrote: Wrote,
    ) -> None:
        """Hold the labelling as the Transcript's labels from the call's
        `boundary` on, every label it held there before replaced, and those
        before the boundary as they were, once `segments` and the
        Transcript's facts from the boundary on are written. `wrote` is told
        the keys of the label rows under the Transcript each statement
        wrote."""
        labels = labelling.labels
        units = self._units(labelling.units)
        suites = self._suites(labelling)
        builds = self._builds(labelling)
        self._launches(thread_id, labels, units, boundary, wrote)
        ids = self._calls(thread_id, labelling, boundary, wrote)
        tool_calls = self._tool_calls(thread_id, labels, boundary, wrote)
        self._hung(
            Event,
            thread_id,
            ids,
            boundary,
            [
                (
                    event.call,
                    {"kind_code": event.kind, "at": event.at, "detail": event.detail},
                )
                for event in labels.events
            ],
            wrote,
        )
        self._hung(
            ContextPart,
            thread_id,
            ids,
            boundary,
            [
                (
                    part.call,
                    {
                        "kind_code": part.kind,
                        "name": part.name,
                        "characters": part.characters,
                    },
                )
                for part in labels.context_parts
            ],
            wrote,
        )
        self._test_runs(thread_id, labels, (tool_calls, units, suites), boundary, wrote)
        wrote(
            CIWait,
            self._keyed(
                CIWait,
                ("tool_call_id", "ci_build_id"),
                select(CIWait.tool_call_id, CIWait.ci_build_id).where(
                    CIWait.tool_call_id == any_(_array(tool_calls.values()))
                ),
                [
                    {
                        "tool_call_id": tool_calls[wait.tool_use_id],
                        "ci_build_id": builds[wait.job, wait.number],
                    }
                    for wait in labels.ci_waits
                ],
            ),
        )
        self._documents(labels)

    def _units(self, units: list[PublishedWorkUnitSchema]) -> dict[str, int]:
        """The Work Units as the labelling gives them, by their keys, each
        with its measures; the id of each by its key. A unit Pilot has not
        met takes an id before it is written, so that one written beside it
        sits in it."""
        if not units:
            return {}
        kinds = {unit.key: unit.kind for unit in units}
        held = {
            key: (unit_id, kind)
            for key, unit_id, kind in self.db.execute(
                select(WorkUnit.key, WorkUnit.id, WorkUnit.kind_code).where(
                    WorkUnit.key.in_(list(kinds))
                )
            )
        }
        ids = {key: unit_id for key, (unit_id, _) in held.items()}
        unmet = [unit.key for unit in units if unit.key not in held]
        ids.update(
            zip(unmet, bulk_write.next_ids(self.db, WorkUnit, len(unmet)), strict=True)
        )
        rekinded = {
            unit_id: kinds[key]
            for key, (unit_id, kind) in held.items()
            if kind != kinds[key]
        }
        if rekinded:
            self._rekind(rekinded, set(kinds))
        rows = {
            unit.key: {
                "id": ids[unit.key],
                "kind_code": unit.kind,
                "part_of_id": ids[unit.part_of] if unit.part_of else None,
                "part_of_kind_code": kinds[unit.part_of] if unit.part_of else None,
                "occasioned_by_id": (
                    ids[unit.occasioned_by] if unit.occasioned_by else None
                ),
                "rework_kind_code": unit.rework_kind,
                "title": unit.title,
                "variant": unit.variant,
                "role": unit.role,
                "round": unit.round,
                "outcome_code": unit.outcome,
                "started_at": unit.started_at,
                "ended_at": unit.ended_at,
                "card": unit.card,
            }
            for unit in units
        }
        # A held unit may sit in one written here: the new rows stand before
        # a held one names them.
        bulk_write.write_new(
            self.db,
            WorkUnit,
            [{"key": key, **rows[key]} for key in unmet],
        )
        if rekinded:
            # The new kinds first: the database moves the kind of each unit
            # placed in one to it, and each held unit is then compared with
            # what the database holds of it.
            bulk_write.write_differing(
                self.db,
                WorkUnit,
                [
                    {"id": unit_id, "kind_code": kind}
                    for unit_id, kind in rekinded.items()
                ],
            )
        bulk_write.write_differing(
            self.db, WorkUnit, [rows[key] for key in kinds if key in held]
        )
        if rekinded:
            self.db.execute(text(f"SET CONSTRAINTS {', '.join(PLACING)} IMMEDIATE"))
        self._keyed(
            WorkUnitMeasure,
            ("work_unit_id", "measure_code"),
            select(WorkUnitMeasure.work_unit_id, WorkUnitMeasure.measure_code).where(
                WorkUnitMeasure.work_unit_id == any_(_array(ids.values()))
            ),
            [
                {
                    "work_unit_id": ids[unit.key],
                    "measure_code": measure.measure,
                    "amount": measure.amount,
                }
                for unit in units
                for measure in unit.measures
            ],
        )
        return ids

    def _rekind(self, rekinded: dict[int, str], keys: set[str]) -> None:
        """Ready the write of held units that take another kind, `rekinded`
        the new kind by each one's id, `keys` the labelling's units: the
        keys that place a unit are checked once every unit stands. A unit
        another labelling placed in one of them follows it to its new kind,
        and sits in none where no nesting pairs its own kind with that one
        (DB 551), until its own labelling places it again."""
        self.db.execute(text(f"SET CONSTRAINTS {', '.join(PLACING)} DEFERRED"))
        inside = {
            unit: (kind, rekinded[cast(int, outer)])
            for unit, kind, outer in self.db.execute(
                select(WorkUnit.id, WorkUnit.kind_code, WorkUnit.part_of_id).where(
                    WorkUnit.part_of_id.in_(list(rekinded)),
                    WorkUnit.key.not_in(sorted(keys)),
                )
            )
        }
        if not inside:
            return
        nested: set[tuple[str, str]] = {
            (inner, outer)
            for inner, outer in self.db.execute(
                select(
                    WorkUnitKindNesting.inner_code, WorkUnitKindNesting.outer_code
                ).where(
                    tuple_(
                        WorkUnitKindNesting.inner_code, WorkUnitKindNesting.outer_code
                    ).in_(sorted(set(inside.values())))
                )
            )
        }
        stranded = [unit for unit, pair in inside.items() if pair not in nested]
        if stranded:
            self.db.execute(
                update(WorkUnit)
                .where(WorkUnit.id.in_(stranded))
                .values(part_of_id=None, part_of_kind_code=None)
            )

    def _suites(self, labelling: PublishedLabellingSchema) -> dict[str, int]:
        """The Test Suites as the labelling names them; the id of each by its
        code."""
        given = {suite.code: suite.name for suite in labelling.test_suites}
        if not given:
            return {}
        held: dict[str, int] = dict(
            self.db.execute(
                select(TestSuite.code, TestSuite.id).where(
                    TestSuite.code.in_(sorted(given))
                )
            ).all()
        )
        bulk_write.write_differing(
            self.db,
            TestSuite,
            [
                {"id": held[code], "name": name}
                for code, name in given.items()
                if code in held
            ],
        )
        unmet = [code for code in given if code not in held]
        held.update(
            zip(
                unmet,
                self._new(
                    TestSuite, [{"code": code, "name": given[code]} for code in unmet]
                ),
                strict=True,
            )
        )
        return held

    def _builds(
        self, labelling: PublishedLabellingSchema
    ) -> dict[tuple[str, int], int]:
        """The CI Builds as the labelling gives them; the id of each by its
        job and number."""
        given = {
            (build.job, build.number): {
                "commit_sha": build.commit,
                "queued_at": build.queued_at,
                "started_at": build.started_at,
                "ended_at": build.ended_at,
                "result_code": build.result,
                "deployed_at": build.deployed_at,
            }
            for build in labelling.ci_builds
        }
        if not given:
            return {}
        held = {
            (job, number): build_id
            for build_id, job, number in self.db.execute(
                select(CIBuild.id, CIBuild.job, CIBuild.number).where(
                    tuple_(CIBuild.job, CIBuild.number).in_(sorted(given))
                )
            )
        }
        bulk_write.write_differing(
            self.db,
            CIBuild,
            [{"id": held[key], **facts} for key, facts in given.items() if key in held],
        )
        unmet = [key for key in given if key not in held]
        held.update(
            zip(
                unmet,
                self._new(
                    CIBuild,
                    [
                        {"job": job, "number": number, **given[job, number]}
                        for job, number in unmet
                    ],
                ),
                strict=True,
            )
        )
        return held

    def _launches(
        self,
        thread_id: uuid.UUID,
        labels: PublishedLabelsSchema,
        units: dict[str, int],
        boundary: PublishedBoundarySchema,
        wrote: Wrote,
    ) -> None:
        """Each of the Transcript's Launches from the boundary's on with the
        Work Unit it carried out, none where the labels name none."""
        carried = {launch.n: launch.work_unit for launch in labels.launches}
        rows: list[dict[str, Any]] = []
        for place, launch_id in enumerate(
            self.db.scalars(
                select(Launch.id)
                .where(Launch.transcript_id == thread_id)
                .order_by(Launch.id)
                .offset(boundary.launch - 1)
            ),
            start=boundary.launch,
        ):
            key = carried.get(place)
            rows.append(
                {"id": launch_id, "work_unit_id": None if key is None else units[key]}
            )
        wrote(Launch, bulk_write.write_differing(self.db, Launch, rows))

    def _calls(
        self,
        thread_id: uuid.UUID,
        labelling: PublishedLabellingSchema,
        boundary: PublishedBoundarySchema,
        wrote: Wrote,
    ) -> dict[str, int]:
        """Each of the Transcript's Calls from the boundary on with its
        labels, and its Segments past the labelling's last removed, once no
        Call names one; the id of each of those Calls by its
        `message_id`."""
        ids: dict[str, int] = dict(
            self.db.execute(
                select(Call.message_id, Call.id).where(
                    Call.transcript_id == thread_id, Call.position >= boundary.call
                )
            ).all()
        )
        labelled = call_labels(labelling)
        wrote(
            Call,
            bulk_write.write_differing(
                self.db,
                Call,
                [
                    {"id": call_id, **labelled.get(message_id, UNLABELLED)}
                    for message_id, call_id in ids.items()
                ],
            ),
        )
        segments = labelling.labels.segments
        start = segments[0].position if segments else 1
        wrote(
            Segment,
            self.db.scalars(
                delete(Segment)
                .where(
                    Segment.transcript_id == thread_id,
                    Segment.position >= start + len(segments),
                )
                .returning(Segment.id)
                .execution_options(synchronize_session="fetch")
            ).all(),
        )
        return ids

    def _tool_calls(
        self,
        thread_id: uuid.UUID,
        labels: PublishedLabelsSchema,
        boundary: PublishedBoundarySchema,
        wrote: Wrote,
    ) -> dict[str, int]:
        """Each of the Transcript's Tool Calls under its Calls from the
        boundary on with its labels and the Rules it breached; the id of
        each by its `tool_use_id`."""
        given = {tool_call.tool_use_id: tool_call for tool_call in labels.tool_calls}
        ids: dict[str, int] = dict(
            self.db.execute(
                select(ToolCall.tool_use_id, ToolCall.id)
                .join(Call, Call.id == ToolCall.call_id)
                .where(
                    ToolCall.transcript_id == thread_id,
                    Call.position >= boundary.call,
                )
            ).all()
        )
        rows: list[dict[str, Any]] = []
        for tool_use_id, tool_call_id in ids.items():
            tool_call = given.get(tool_use_id)
            rows.append(
                {
                    "id": tool_call_id,
                    "command_class_code": None
                    if tool_call is None
                    else tool_call.command_class,
                    "effect_kind_code": None
                    if tool_call is None
                    else tool_call.effect_kind,
                    "effect_subject": None
                    if tool_call is None
                    else tool_call.effect_subject,
                }
            )
        wrote(ToolCall, bulk_write.write_differing(self.db, ToolCall, rows))
        wrote(
            RuleBreach,
            self._keyed(
                RuleBreach,
                ("tool_call_id", "rule_code"),
                select(RuleBreach.tool_call_id, RuleBreach.rule_code).where(
                    RuleBreach.tool_call_id == any_(_array(ids.values()))
                ),
                [
                    {"tool_call_id": ids[tool_use_id], "rule_code": rule}
                    for tool_use_id, tool_call in given.items()
                    for rule in tool_call.rules
                ],
            ),
        )
        return ids

    def _hung(
        self,
        entity: type[Any],
        thread_id: uuid.UUID,
        ids: dict[str, int],
        boundary: PublishedBoundarySchema,
        given: list[tuple[str, dict[str, Any]]],
        wrote: Wrote,
    ) -> None:
        """The labelled rows of `entity` under each of the Transcript's
        Calls from the boundary on, as `given` has them by their Call's
        `message_id`, in its order, `ids` the id of each of those Calls by
        its `message_id`; a held one past the last its Call has is
        removed."""
        rows: Select[int, int] = (
            select(entity.id, entity.call_id)
            .join(Call, Call.id == entity.call_id)
            .where(
                Call.transcript_id == thread_id,
                Call.position >= boundary.call,
                entity.labelled.is_(True),
            )
            .order_by(entity.id)
        )
        held: dict[int, list[int]] = {}
        for row_id, call_id in self.db.execute(rows):
            held.setdefault(call_id, []).append(row_id)
        under: dict[Any, list[dict[str, Any]]] = {call_id: [] for call_id in held}
        for message_id, values in given:
            under.setdefault(ids[message_id], []).append(values)
        self._placed(entity, held, under, "call_id", wrote, labelled=True)

    def _test_runs(
        self,
        thread_id: uuid.UUID,
        labels: PublishedLabelsSchema,
        named: tuple[dict[str, int], dict[str, int], dict[str, int]],
        boundary: PublishedBoundarySchema,
        wrote: Wrote,
    ) -> None:
        """The Transcript's Test Runs as the labels give them, each with its
        Test Failures, a Test its suite has not named written: those of its
        Tool Calls under its Calls from the boundary on, and those of Work
        Units. `named` is the id of each Tool Call, Work Unit and Test Suite
        the labels name, by its `tool_use_id`, key and code."""
        tool_calls, units, suites = named
        held = self.db.execute(
            select(TestRun.id, TestRun.suite_id)
            .outerjoin(ToolCall, ToolCall.id == TestRun.tool_call_id)
            .outerjoin(Call, Call.id == ToolCall.call_id)
            .where(
                TestRun.transcript_id == thread_id,
                TestRun.work_unit_id.is_not(None) | (Call.position >= boundary.call),
            )
            .order_by(TestRun.id)
        ).all()
        # A Test Failure carries its run's suite, so a run that takes another
        # suite loses its failures first.
        moved = [
            run_id
            for (run_id, suite_id), run in zip(held, labels.test_runs, strict=False)
            if suite_id != suites[run.suite]
        ]
        if moved:
            wrote(
                TestFailure,
                self.db.execute(
                    delete(TestFailure)
                    .where(TestFailure.test_run_id == any_(_array(moved)))
                    .returning(TestFailure.test_run_id, TestFailure.test_id)
                    .execution_options(synchronize_session="fetch")
                ).all(),
            )
        runs = self._placed(
            TestRun,
            {thread_id: [run_id for run_id, _ in held]},
            {
                thread_id: [
                    {
                        "tool_call_id": (
                            None
                            if run.tool_use_id is None
                            else tool_calls[run.tool_use_id]
                        ),
                        "work_unit_id": None
                        if run.work_unit is None
                        else units[run.work_unit],
                        "ci_build_id": None,
                        "suite_id": suites[run.suite],
                        "started_at": run.started_at,
                        "ended_at": run.ended_at,
                        "passed": run.passed,
                        "tests": run.tests,
                        "retries_allowed": run.retries_allowed,
                    }
                    for run in labels.test_runs
                ]
            },
            "transcript_id",
            wrote,
        )[thread_id]
        tests = self._tests(
            {
                (suites[run.suite], failure.test)
                for run in labels.test_runs
                for failure in run.failures
            }
        )
        wrote(
            TestFailure,
            self._keyed(
                TestFailure,
                ("test_run_id", "test_id"),
                select(TestFailure.test_run_id, TestFailure.test_id).where(
                    TestFailure.test_run_id == any_(_array(runs))
                ),
                [
                    {
                        "test_run_id": run_id,
                        "test_id": tests[suites[run.suite], failure.test],
                        "suite_id": suites[run.suite],
                        "attempts": failure.attempts,
                        "flaky": failure.flaky,
                    }
                    for run_id, run in zip(runs, labels.test_runs, strict=True)
                    for failure in run.failures
                ],
            ),
        )

    def _tests(self, named: set[tuple[int, str]]) -> dict[tuple[int, str], int]:
        """The id of each Test, by its suite's id and its name, written where
        Pilot holds none."""
        if not named:
            return {}
        held = {
            (suite_id, name): test_id
            for test_id, suite_id, name in self.db.execute(
                select(Test.id, Test.suite_id, Test.name).where(
                    tuple_(Test.suite_id, Test.name).in_(sorted(named))
                )
            )
        }
        unmet = sorted(named - held.keys())
        held.update(
            zip(
                unmet,
                self._new(
                    Test,
                    [{"suite_id": suite_id, "name": name} for suite_id, name in unmet],
                ),
                strict=True,
            )
        )
        return held

    def _documents(self, labels: PublishedLabelsSchema) -> None:
        """Each Document the labels name with its Ask Category, written where
        it holds another."""
        by_category: dict[str | None, list[uuid.UUID]] = {}
        for document in labels.documents:
            by_category.setdefault(document.ask_category, []).append(document.id)
        for category, documents in by_category.items():
            self.db.execute(
                update(Document)
                .where(
                    Document.id.in_(documents),
                    Document.ask_category_code.is_distinct_from(category),
                )
                .values(ask_category_code=category)
            )

    def _placed(
        self,
        entity: type[Any],
        held: Mapping[Any, Sequence[int]],
        given: Mapping[Any, Sequence[dict[str, Any]]],
        parent: str,
        wrote: Wrote,
        **fixed: Any,
    ) -> dict[Any, list[int]]:
        """The rows of `given`, under each parent of the entity's `parent`
        column: each the held row at its place under the parent, of `held`'s
        ids, with those values, written where one differs, else a new row
        with those and `fixed`; the held rows past the last of `given` are
        removed. The id of each, by its parent, in its order."""
        placed: dict[Any, list[int]] = {}
        met: list[dict[str, Any]] = []
        new: list[dict[str, Any]] = []
        gone: list[int] = []
        for parent_id, rows in given.items():
            under = held.get(parent_id, ())
            placed[parent_id] = list(under[: len(rows)])
            met += [
                {"id": row_id, **values}
                for row_id, values in zip(under, rows, strict=False)
            ]
            new += [
                {parent: parent_id, **fixed, **values} for values in rows[len(under) :]
            ]
            gone += under[len(rows) :]
        wrote(entity, bulk_write.write_differing(self.db, entity, met))
        added = self._new(entity, new)
        for row, row_id in zip(new, added, strict=True):
            placed[row[parent]].append(row_id)
        bulk_write.remove(self.db, entity, gone)
        wrote(entity, [*added, *gone])
        return placed

    def _keyed(
        self,
        entity: type[Any],
        key: tuple[str, ...],
        held: Select[*tuple[Any, ...]],
        given: list[dict[str, Any]],
    ) -> list[Any]:
        """The entity's rows that `held` reads the `key` columns of replaced
        by `given`: each held one given again written where its other values
        differ, each other given one written new, each held one not given
        removed; the key of each row written (`bulk_write.key_of`)."""
        keys = {bulk_write.key_of(row._mapping, key) for row in self.db.execute(held)}
        met = [row for row in given if bulk_write.key_of(row, key) in keys]
        new = [row for row in given if bulk_write.key_of(row, key) not in keys]
        gone = keys - {bulk_write.key_of(row, key) for row in given}
        written = []
        if given and len(given[0]) > len(key):
            written = bulk_write.write_differing(self.db, entity, met, key)
        bulk_write.write_new(self.db, entity, new)
        bulk_write.remove(self.db, entity, gone, key)
        return [*written, *(bulk_write.key_of(row, key) for row in new), *gone]

    def _new(self, entity: type[Any], rows: list[dict[str, Any]]) -> list[int]:
        """Write `rows` as the entity's new rows, each with an id drawn for
        it; their ids, in their order."""
        ids = bulk_write.next_ids(self.db, entity, len(rows))
        bulk_write.write_new(
            self.db,
            entity,
            [row | {"id": row_id} for row, row_id in zip(rows, ids, strict=True)],
        )
        return ids


def _array(ids: Iterable[int]) -> Any:
    """The ids as one parameter, an array, however many they are."""
    return literal(list(ids), ARRAY(BigInteger))
