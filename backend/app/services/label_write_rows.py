"""A labelling's first layer: its rows under the Transcript, each entity's by
statements of its own: the Work Units, Test Suites, CI Builds and Tests by
their keys; the label columns of the Launches, Calls and Tool Calls, with a
Tool Call's Rule Breaches; the labelled Events and Context Parts and the Test
Runs by their place, with their Test Failures; and the Documents' Ask
Category (`LabelWrite`)."""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, cast

from pilot_collection.publication import (
    PublishedBoundarySchema,
    PublishedLabellingSchema,
    PublishedLabelsSchema,
    PublishedWorkUnitSchema,
)
from sqlalchemy import (
    BigInteger,
    Select,
    any_,
    delete,
    literal,
    select,
    text,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from app.models import (
    Call,
    CIBuild,
    Document,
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

UNLABELLED: dict[str, None] = dict.fromkeys(
    ("wait_cause_code", "segment_position", "call_class_code", "avoidable_kind_code")
)
"""A Call's label columns, as a Call the labelling names none of holds
them."""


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


class LabelRowsLayer:
    """Writes the labelling's rows of each entity."""

    def __init__(self, db: Session) -> None:
        self.db = db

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
