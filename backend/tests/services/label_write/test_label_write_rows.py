"""A publication's labelling, written with its facts in one transaction:
every label of the Transcript replaced together, the Work Units, Test Suites
and CI Builds written by their keys and kept (F152.3, F152.6, F152.7; DB
decision 81, assertion 561)."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

from pilot_collection.publication import PublicationSchema
from sqlalchemy import select
from sqlalchemy.event import listen, remove
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import aliased

from app.models import (
    Call,
    CIBuild,
    CIWait,
    ComponentVersion,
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
    WorkUnitMeasure,
)
from app.services.container import ServiceContainer
from app.services.publication_service import PublicationService
from tests.services.label_write.support import (
    _HELD,
    AGAIN,
    BREAD,
    DEPLOY,
    JOB,
    MENU,
    SECTIONS,
    SOUP,
    STARTERS,
    SUITE,
    _calls,
    _changed,
    _count,
    _ids,
    _labelled,
    _labelling,
    _labels,
    _published,
    _units,
)
from tests.support.database import Written, writes
from tests.support.publications import STAMP, call, labelling, sub_agent
from tests.support.transcripts import STARTED
from tests.support.vocabularies import (
    NESTING,
    VERSION,
    listed,
    lists,
    nesting,
    vocabularies,
)


def _rekinded(*, starters: str, dish: str = "dish") -> list[dict[str, Any]]:
    """`_units` with the starters of the kind `starters` and the soups of
    the kind `dish`."""
    units = _units()
    units[1]["kind"] = starters
    for unit in units[2:]:
        unit["kind"] = dish
    return units


def _bread(*, kind: str = "dish", starters: str = "course") -> PublicationSchema:
    """A sub-agent's thread whose labelling places the bread, a unit of the
    kind `kind`, among the starters, of the kind `starters`."""
    units = _rekinded(starters=starters)[:2] + [
        {"key": BREAD, "kind": kind, "part_of": STARTERS, "title": "Bread"}
    ]
    return sub_agent(calls=[call(1)], labelling=labelling(units=units))


def _declare_sides(container: ServiceContainer, *pairs: tuple[str, str]) -> None:
    """The invented declaration with the kinds `side` and `garnish`, a side
    in a menu, and `pairs`."""
    container.vocabulary_service().declare(
        vocabularies(
            lists=lists(
                work_unit_kind=listed("menu", "course", "dish", "side", "garnish")
            ),
            nesting=nesting(*NESTING, ("side", "menu"), *pairs),
        )
    )


def _placed(db: DbSession) -> dict[str, tuple[str, str | None, str | None]]:
    """Each Work Unit's kind, the key of the unit it sits in and that unit's
    kind as the unit holds it, by its key."""
    outer = aliased(WorkUnit)
    return {
        key: (kind, part_of, part_of_kind)
        for key, kind, part_of, part_of_kind in db.execute(
            select(
                WorkUnit.key, WorkUnit.kind_code, outer.key, WorkUnit.part_of_kind_code
            ).outerjoin(outer, outer.id == WorkUnit.part_of_id)
        )
    }


class TestLabelled:
    """A whole publication's labelling, held as the Transcript's labels."""

    def test_the_transcript_is_labelled_under_the_labellers_version_with_its_stamp(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_published(labelling=_labelling()))

        version = session.get_one(ComponentVersion, thread.labelled_under_id)
        assert (version.component_code, version.version) == ("labeller", VERSION)
        assert thread.records_stamp == STAMP

    def test_each_row_of_the_transcript_holds_its_labels(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_published(labelling=_labelling()))

        units = dict(session.execute(select(WorkUnit.id, WorkUnit.key)).all())
        assert [
            units[row]
            for row in session.scalars(
                select(Launch.work_unit_id)
                .where(Launch.transcript_id == thread.id)
                .order_by(Launch.id)
            )
        ] == [SOUP, AGAIN]
        assert _calls(session) == [
            ("msg_0001", 1, "chop", None, "delivery"),
            ("msg_0002", 2, "stir", None, None),
            ("msg_0003", 2, "other", "spilt", "oven"),
        ]
        assert session.execute(
            select(Segment.position, Segment.kind_code).order_by(Segment.position)
        ).all() == [(1, "prep"), (2, "cook")]
        assert session.execute(
            select(
                ToolCall.tool_use_id,
                ToolCall.command_class_code,
                ToolCall.effect_kind_code,
                ToolCall.effect_subject,
            ).order_by(ToolCall.tool_use_id)
        ).all() == [
            ("toolu_0001", None, None, None),
            ("toolu_0002", "timer", None, None),
            ("toolu_0003", None, "order_placed", "ORDER-12"),
            ("toolu_0004", "timer", None, None),
            ("toolu_0005", None, None, None),
        ]
        assert session.execute(
            select(ToolCall.tool_use_id, RuleBreach.rule_code).join(
                ToolCall, ToolCall.id == RuleBreach.tool_call_id
            )
        ).all() == [("toolu_0002", "no_tasting_from_the_pot")]
        assert _labelled(session, Event) == [
            ("msg_0003", "burnt", STARTED + timedelta(minutes=3.6), "the sauce")
        ]
        assert _labelled(session, ContextPart) == [
            ("msg_0001", "recipe_card", "The menu", SECTIONS[0]["characters"]),
            ("msg_0001", "recipe_card", "The pantry", SECTIONS[1]["characters"]),
        ]

    def test_its_test_runs_ci_waits_and_what_they_name_are_held(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_published(labelling=_labelling()))

        suite = session.scalars(select(TestSuite)).one()
        assert (suite.code, suite.name) == (SUITE, "RecipeBox backend test")
        runs = session.execute(
            select(
                ToolCall.tool_use_id,
                WorkUnit.key,
                TestRun.suite_id,
                TestRun.passed,
                TestRun.tests,
                TestRun.retries_allowed,
                TestRun.transcript_id,
            )
            .outerjoin(ToolCall, ToolCall.id == TestRun.tool_call_id)
            .outerjoin(WorkUnit, WorkUnit.id == TestRun.work_unit_id)
            .order_by(TestRun.id)
        ).all()
        assert runs == [
            ("toolu_0004", None, suite.id, False, 12, 1, thread.id),
            (None, STARTERS, suite.id, True, 12, None, thread.id),
        ]
        assert session.execute(
            select(Test.name, TestFailure.attempts, TestFailure.flaky)
            .join(Test, Test.id == TestFailure.test_id)
            .order_by(Test.name)
        ).all() == [
            ("tests/test_scale.py::test_doubles", 2, False),
            ("tests/test_scale.py::test_halves", 2, True),
        ]
        built = session.scalars(select(CIBuild).order_by(CIBuild.number.desc())).first()
        assert built is not None
        assert (built.job, built.number, built.result_code, built.commit_sha) == (
            JOB,
            812,
            "DONE",
            "4f1c2a9",
        )
        assert built.deployed_at == STARTED + timedelta(minutes=11)
        assert sorted(
            session.execute(
                select(ToolCall.tool_use_id, CIBuild.job)
                .select_from(CIWait)
                .join(ToolCall, ToolCall.id == CIWait.tool_call_id)
                .join(CIBuild, CIBuild.id == CIWait.ci_build_id)
            ).all()
        ) == [("toolu_0005", JOB), ("toolu_0005", DEPLOY)]

    def test_its_work_units_sit_where_the_labelling_places_them(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        units = {row.key: row for row in session.scalars(select(WorkUnit))}
        again = units[AGAIN]
        assert (again.part_of_id, again.part_of_kind_code) == (
            units[STARTERS].id,
            "course",
        )
        assert (again.occasioned_by_id, again.rework_kind_code) == (
            units[SOUP].id,
            "recooked",
        )
        assert (again.title, again.variant, again.role, again.round) == (
            "Soup again",
            "thicker",
            "cook",
            2,
        )
        assert (again.outcome_code, again.card) == ("served", "KITCHEN-12")
        assert units[MENU].part_of_id is None
        assert sorted(
            session.execute(
                select(
                    WorkUnit.key, WorkUnitMeasure.measure_code, WorkUnitMeasure.amount
                ).join(WorkUnit, WorkUnit.id == WorkUnitMeasure.work_unit_id)
            ).all()
        ) == [(MENU, "planned_dishes", Decimal(4)), (AGAIN, "tastings", Decimal(3))]

    def test_a_documents_ask_category_is_its_labelling_s(
        self,
        session: DbSession,
        publications: PublicationService,
        draft_document: Document,
    ) -> None:
        named = [{"id": str(draft_document.id), "ask_category": "menu_question"}]
        publications.publish(
            _published(labelling=_labelling(labels=_labels(documents=named)))
        )
        session.refresh(draft_document)
        assert draft_document.ask_category_code == "menu_question"

        publications.publish(
            _published(
                labelling=_labelling(
                    labels=_labels(documents=[{"id": str(draft_document.id)}])
                )
            )
        )
        session.refresh(draft_document)
        assert draft_document.ask_category_code is None

    def test_a_sub_agents_thread_is_labelled_as_a_main_thread_is(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(
            sub_agent(
                calls=[call(1)],
                labelling=labelling(
                    labels={
                        "calls": [
                            {"id": "msg_0001", "segment": 1, "call_class": "chop"}
                        ],
                        "segments": [{"position": 1, "kind": "prep"}],
                    }
                ),
            )
        )

        assert thread.records_stamp == STAMP
        assert session.execute(
            select(Call.segment_position, Call.call_class_code).where(
                Call.transcript_id == thread.id
            )
        ).one() == (1, "chop")

    def test_the_same_labelling_again_writes_no_label(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        with writes(session) as wrote:
            publications.publish(_published(labelling=_labelling()))

        assert wrote == {"transcripts": Written(updated=1)}

    def test_a_new_call_is_written_once_with_its_labels(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """Its Segments are written before it, so that its row is written
        with its labels and never updated in the same transaction."""
        with writes(session) as wrote:
            publications.publish(_published(labelling=_labelling()))

        assert (wrote["calls"], wrote["segments"]) == (
            Written(inserted=3),
            Written(inserted=2),
        )
        assert _calls(session) == [
            ("msg_0001", 1, "chop", None, "delivery"),
            ("msg_0002", 2, "stir", None, None),
            ("msg_0003", 2, "other", "spilt", "oven"),
        ]

    def test_no_row_it_holds_is_loaded_to_be_compared(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """What Pilot holds of the transcript's labels, and of the units,
        suites, tests and builds they name, is compared with the labelling
        in the statements that write them."""
        publications.publish(_published(labelling=_labelling()))
        loaded: list[str] = []

        def load(_session: DbSession, row: Any) -> None:
            if isinstance(row, _HELD):
                loaded.append(type(row).__tablename__)

        listen(session, "loaded_as_persistent", load)
        try:
            publications.publish(_published(labelling=_labelling(labels=_changed())))
        finally:
            remove(session, "loaded_as_persistent", load)

        assert loaded == []


class TestRelabelled:
    """A labelling replaces every label of the Transcript together, and
    nothing older is kept (assertion 561); the Work Units, Test Suites and CI
    Builds stand (`labeller.md`, "It never deletes one at a relabel")."""

    def test_a_relabel_naming_less_leaves_no_label_it_does_not_name(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        thread = publications.publish(_published(labelling=_labelling()))

        publications.publish(
            _published(
                labelling=labelling(
                    labels={
                        "calls": [
                            {"id": "msg_0001", "segment": 1},
                            {"id": "msg_0002", "segment": 1},
                            {"id": "msg_0003", "segment": 1, "call_class": "stir"},
                        ],
                        "segments": [{"position": 1, "kind": "cook"}],
                    }
                )
            )
        )

        assert session.scalars(
            select(Launch.work_unit_id).where(Launch.transcript_id == thread.id)
        ).all() == [None, None]
        assert _calls(session) == [
            ("msg_0001", 1, None, None, None),
            ("msg_0002", 1, None, None, None),
            ("msg_0003", 1, "stir", None, None),
        ]
        assert session.execute(select(Segment.position, Segment.kind_code)).all() == [
            (1, "cook")
        ]
        assert session.execute(
            select(ToolCall.command_class_code, ToolCall.effect_kind_code).distinct()
        ).all() == [(None, None)]
        for entity in (RuleBreach, TestRun, TestFailure, CIWait):
            assert _count(session, entity) == 0, entity
        assert _labelled(session, Event) == _labelled(session, ContextPart) == []
        assert (
            _count(session, WorkUnit),
            _count(session, WorkUnitMeasure),
            _count(session, TestSuite),
            _count(session, Test),
            _count(session, CIBuild),
        ) == (4, 2, 1, 2, 2)

    def test_a_label_given_again_otherwise_keeps_its_row(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        held = {entity: _ids(session, entity) for entity in (Segment, TestRun, Event)}

        with writes(session) as wrote:
            publications.publish(_published(labelling=_labelling(labels=_changed())))

        assert {entity: _ids(session, entity) for entity in held} == held
        assert wrote == {
            "transcripts": Written(updated=1),
            "segments": Written(updated=1),
            "test_runs": Written(updated=1),
            "test_failures": Written(deleted=2),
            "events": Written(updated=1),
        }

    def test_a_unit_named_again_takes_its_new_row_and_its_measures(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))
        units = _units()
        units[0] |= {"title": "The summer menu", "measures": []}
        units[3] |= {
            "outcome": "sent_back",
            "measures": [
                {"measure": "tastings", "amount": 5},
                {"measure": "planned_dishes", "amount": 1},
            ],
        }

        publications.publish(_published(labelling=_labelling(units=units)))

        menu = session.scalars(select(WorkUnit).where(WorkUnit.key == MENU)).one()
        assert menu.title == "The summer menu"
        assert sorted(
            session.execute(
                select(
                    WorkUnit.key, WorkUnitMeasure.measure_code, WorkUnitMeasure.amount
                ).join(WorkUnit, WorkUnit.id == WorkUnitMeasure.work_unit_id)
            ).all()
        ) == [(AGAIN, "planned_dishes", Decimal(1)), (AGAIN, "tastings", Decimal(5))]
        assert (
            session.scalars(
                select(WorkUnit.outcome_code).where(WorkUnit.key == AGAIN)
            ).one()
            == "sent_back"
        )

    def test_a_unit_given_another_kind_takes_the_units_in_it_along(
        self,
        session: DbSession,
        container: ServiceContainer,
        publications: PublicationService,
    ) -> None:
        """A unit sits in another as the kind that one has now (DB 551),
        whichever transcript's labelling placed it."""
        _declare_sides(container, ("dish", "side"))
        publications.publish(_published(labelling=_labelling()))
        publications.publish(_bread())

        publications.publish(
            _published(labelling=_labelling(units=_rekinded(starters="side")))
        )

        assert _placed(session) == {
            MENU: ("menu", None, None),
            STARTERS: ("side", MENU, "menu"),
            SOUP: ("dish", STARTERS, "side"),
            AGAIN: ("dish", STARTERS, "side"),
            BREAD: ("dish", STARTERS, "side"),
        }

    def test_units_given_other_kinds_together_stand_as_the_labelling_places_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        publications: PublicationService,
    ) -> None:
        """No nesting pairs a `dish` in a `side`: the starters and the
        dishes in them change their kinds in one write."""
        _declare_sides(container, ("garnish", "side"))
        publications.publish(_published(labelling=_labelling()))

        publications.publish(
            _published(
                labelling=_labelling(units=_rekinded(starters="side", dish="garnish"))
            )
        )

        assert _placed(session) == {
            MENU: ("menu", None, None),
            STARTERS: ("side", MENU, "menu"),
            SOUP: ("garnish", STARTERS, "side"),
            AGAIN: ("garnish", STARTERS, "side"),
        }

    def test_a_unit_no_nesting_lets_follow_sits_nowhere_until_its_labelling_places_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        publications: PublicationService,
    ) -> None:
        """Another transcript's `dish` cannot sit in a `side` (DB 551): it
        sits in no unit until that transcript's labelling places it again."""
        _declare_sides(container, ("garnish", "side"))
        publications.publish(_published(labelling=_labelling()))
        publications.publish(_bread())

        publications.publish(
            _published(
                labelling=_labelling(units=_rekinded(starters="side", dish="garnish"))
            )
        )
        stranded = _placed(session)[BREAD]
        publications.publish(_bread(kind="garnish", starters="side"))

        assert stranded == ("dish", None, None)
        assert _placed(session)[BREAD] == ("garnish", STARTERS, "side")

    def test_a_unit_moved_out_of_one_given_another_kind_takes_its_new_place(
        self,
        session: DbSession,
        container: ServiceContainer,
        publications: PublicationService,
    ) -> None:
        """The starters become a side and their soups move to the mains: the
        side's new kind follows into the soups' rows as the database holds
        them, and their write places them in the mains all the same."""
        _declare_sides(container)
        publications.publish(_published(labelling=_labelling()))
        mains = "spring|mains"
        units = _rekinded(starters="side")
        units.insert(
            2, {"key": mains, "kind": "course", "part_of": MENU, "title": "Mains"}
        )
        for unit in units[3:]:
            unit["part_of"] = mains

        publications.publish(_published(labelling=_labelling(units=units)))

        placed = _placed(session)
        assert placed[STARTERS] == ("side", MENU, "menu")
        assert placed[SOUP] == ("dish", mains, "course")
        assert placed[AGAIN] == ("dish", mains, "course")

    def test_a_test_run_of_another_suite_takes_its_failures_anew(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        """A Test Failure carries its run's suite (DB 556)."""
        publications.publish(_published(labelling=_labelling()))
        other = "RecipeBox/frontend/test"
        changed = _labels()
        changed["test_runs"][0]["suite"] = other

        publications.publish(
            _published(
                labelling=_labelling(
                    labels=changed,
                    test_suites=[
                        {"code": SUITE, "name": "RecipeBox backend test"},
                        {"code": other, "name": "RecipeBox frontend test"},
                    ],
                )
            )
        )

        assert sorted(
            session.execute(
                select(TestSuite.code, Test.name)
                .join(TestFailure, TestFailure.test_id == Test.id)
                .join(TestSuite, TestSuite.id == TestFailure.suite_id)
            ).all()
        ) == [
            (other, "tests/test_scale.py::test_doubles"),
            (other, "tests/test_scale.py::test_halves"),
        ]

    def test_a_unit_another_transcript_named_stands_where_this_one_names_it_no_more(
        self, session: DbSession, publications: PublicationService
    ) -> None:
        publications.publish(_published(labelling=_labelling()))

        publications.publish(_published(labelling=labelling()))

        assert sorted(session.scalars(select(WorkUnit.key))) == sorted(
            [MENU, STARTERS, SOUP, AGAIN]
        )
