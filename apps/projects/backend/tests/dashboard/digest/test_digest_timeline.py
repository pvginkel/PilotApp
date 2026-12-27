"""The digest of a thing (F150.19): its timeline, the thing's parts one level
down and its gaps with their causes, and its problems, its troubles against
its peers, its flaky test runs and its parts far above their role's usual
cost."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.dashboard.digest import DigestService
from app.dashboard.digest_figures import Against
from app.dashboard.digest_problems import Outlier, Split, Trouble
from app.dashboard.digest_timeline import Gap, Part
from app.dashboard.things import Baseline
from app.models import (
    Block,
    Call,
    CIWait,
    Document,
    Hold,
    Launch,
    Test,
    TestFailure,
    TestRun,
)
from app.models.reference import HoldKind
from app.services.container import ServiceContainer
from tests.dashboard.digest.support import QUESTION, ZONE, _at, _course, _in_zone
from tests.support import transcripts
from tests.support.dashboard import Labelled, Record
from tests.support.labels import DISH, ci_build, suite, work_unit

pytestmark = pytest.mark.usefixtures("store")


def _call_at(session: DbSession, minutes: float) -> Call:
    return session.scalars(select(Call).where(Call.completed_at == _at(minutes))).one()


class TestTimeline:
    @pytest.mark.usefixtures("peers")
    def test_its_parts_in_the_order_they_began(
        self, session: DbSession, service: DigestService, kitchen: Labelled
    ) -> None:
        kitchen.course.ended_at = _at(8)
        session.flush()

        timeline = service.read(f"menu:{kitchen.menu.id}").timeline

        assert timeline is not None
        assert [
            (one.name, one.start, one.end, one.active, one.cost, one.round, one.outcome)
            for one in timeline.parts
        ] == [
            ("Soup", _in_zone(1), _in_zone(3), 120, 1.85, 2, "Served"),
            ("Stew", _in_zone(60), _in_zone(70), 600, 3, None, None),
            ("Salad", _in_zone(80), _in_zone(85), 300, 1, None, None),
            ("Bread", _in_zone(90), _in_zone(91), 60, 5, None, None),
            ("Tart", _in_zone(100), _in_zone(200), 6000, 9, None, None),
            ("Pie", _in_zone(110), _in_zone(111), 60, 0.1, None, None),
        ]
        assert timeline.parts[0].token == f"course:{kitchen.course.id}"
        assert timeline.gap_min == 30
        assert timeline.address == (
            "#dash/t=wk,2026-11-05T10%3A00%3A00Z,2026-11-12T10%3A00%3A00Z&by=course"
            f"&p=lanes&m=cost.sum&m=misses.sum&dr=menu:{kitchen.menu.id}@menu"
            f"&col=none&f=menu:{kitchen.menu.id}"
        )

    def test_a_part_with_none_of_its_calls_in_a_part_below_is_named_so(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        timeline = service.read(f"course:{kitchen.course.id}").timeline

        assert timeline is not None
        assert timeline.parts == (
            Part(
                token=None,
                name="(No Dish)",
                start=_in_zone(1),
                end=_in_zone(3),
                active=120,
                cost=1.85,
            ),
        )

    def test_a_part_that_is_a_conversation_is_named_by_its_work(
        self, session: DbSession, service: DigestService, kitchen: Labelled
    ) -> None:
        broth = work_unit(
            session, "kitchen|Dinner|Soup|Broth", DISH, part_of=kitchen.course
        )
        for launch in session.scalars(
            select(Launch).where(Launch.work_unit_id == kitchen.course.id)
        ):
            launch.work_unit_id = broth.id
        session.flush()

        timeline = service.read(f"dish:{broth.id}").timeline

        assert timeline is not None
        assert [part.name for part in timeline.parts] == [
            "Broth · Soup · Dinner",
            "Explore",
        ]

    @pytest.mark.usefixtures("peers")
    def test_each_gap_with_the_cause_that_covers_the_most_of_it(
        self,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        session.add_all(
            [
                Hold(
                    session_id=worked.work.id,
                    kind_code=HoldKind.WEEK_HALT,
                    started_at=_at(10),
                    ended_at=_at(50),
                ),
                Hold(
                    session_id=worked.work.id,
                    kind_code=HoldKind.SLOT,
                    started_at=_at(112),
                    ended_at=_at(120),
                ),
            ]
        )
        waited = transcripts.tool_call(
            session, _call_at(session, 100), requested_at=_at(115), returned_at=_at(195)
        )
        session.add(CIWait(tool_call_id=waited.id, ci_build_id=ci_build(session).id))
        session.flush()

        timeline = service.read(f"menu:{kitchen.menu.id}").timeline

        assert timeline is not None
        assert timeline.gaps == (
            Gap(_in_zone(3), _in_zone(60), 3420, "hold", "week_halt", "Stew"),
            Gap(
                _in_zone(111),
                _in_zone(200),
                5340,
                "ci_build",
                "RecipeBox/Build-Main #812",
                "Tart",
            ),
        )

    @pytest.mark.usefixtures("peers")
    def test_a_causes_spells_add_up_within_a_gap_an_overlap_once(
        self,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        waited = transcripts.tool_call(
            session,
            _call_at(session, 3),
            tool_use_id="toolu_gap",
            requested_at=_at(10),
            returned_at=_at(40),
        )
        session.add(CIWait(tool_call_id=waited.id, ci_build_id=ci_build(session).id))
        halted = Hold(
            session_id=worked.work.id,
            kind_code=HoldKind.WEEK_HALT,
            started_at=_at(5),
            ended_at=_at(25),
        )
        slotted = Hold(
            session_id=worked.work.id,
            kind_code=HoldKind.SLOT,
            started_at=_at(5),
            ended_at=_at(21),
        )
        session.add_all([halted, slotted])
        session.flush()
        thing = f"menu:{kitchen.menu.id}"

        overlapping = service.read(thing, sections=("timeline",)).timeline
        slotted.started_at, slotted.ended_at = _at(40), _at(56)
        session.flush()
        apart = service.read(thing, sections=("timeline",)).timeline

        assert overlapping is not None and apart is not None
        assert (overlapping.gaps[0].start, overlapping.gaps[0].end) == (
            _in_zone(3),
            _in_zone(60),
        )
        assert (overlapping.gaps[0].cause, overlapping.gaps[0].detail) == (
            "ci_build",
            "RecipeBox/Build-Main #812",
        )
        assert (apart.gaps[0].cause, apart.gaps[0].detail) == ("hold", "week_halt")

    def test_a_gap_nothing_covers_is_unknown_and_gap_min_chooses(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        none_long = service.read(f"course:{kitchen.course.id}").timeline
        short = service.read(f"course:{kitchen.course.id}", gap_min=1).timeline

        assert none_long is not None and none_long.gaps == ()
        assert short is not None
        assert short.gaps == (
            Gap(_in_zone(1), _in_zone(2), 60, "unknown", None, "(No Dish)"),
        )

    def test_an_ask_and_a_wait_of_pilots_are_causes(
        self,
        container: ServiceContainer,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        documents = container.document_service()
        item = documents.register(
            worked.project, worked.work, "/work/docs/stock.md"
        ).item
        documents.publish_read(
            session.get_one(Document, item.id), QUESTION, worked.work.id
        )
        block = session.query(Block).filter(Block.document_id == item.id).one()
        block.handed_at = _at(1)
        block.answered_at = _at(1.9)
        waiting = container.wait_service().add_timed_wait(
            worked.project,
            worked.work,
            "The oven",
            datetime.now(ZONE) + timedelta(days=1),
            None,
        )
        waiting.created_at = _at(1.5)
        session.flush()
        thing = f"psession:{worked.work.id}"

        asked = service.read(thing, sections=("timeline",), gap_min=1).timeline
        block.answered_at = _at(1.2)
        session.flush()
        waited = service.read(thing, sections=("timeline",), gap_min=1).timeline

        assert asked is not None and waited is not None
        assert [(one.cause, one.detail) for one in asked.gaps] == [
            ("ask", "Which stock?")
        ]
        assert [(one.cause, one.detail) for one in waited.gaps] == [
            ("wait", "The oven")
        ]

    def test_a_projects_parts_are_its_pilot_sessions_whatever_its_row_opens(
        self, service: DigestService, worked: Record, kitchen: Labelled
    ) -> None:
        digest = service.read(f"project:{worked.project.id}")

        assert digest.timeline is not None and digest.now is not None
        assert [part.token for part in digest.timeline.parts] == [
            f"psession:{worked.work.id}",
            f"psession:{worked.chat.id}",
        ]
        for address in (digest.now.address, digest.timeline.address):
            assert "&by=psession&" in address


class TestProblems:
    @pytest.mark.usefixtures("peers")
    def test_each_trouble_against_its_peers_median(
        self, service: DigestService, worked: Record, kitchen: Labelled
    ) -> None:
        problems = service.read(f"course:{kitchen.course.id}").problems

        assert problems is not None
        assert problems.none is False
        assert problems.over == "3 ended Course of the role cook"
        assert [one.key for one in problems.troubles] == [
            "error_events",
            "misses",
            "past_ttl",
            "compactions",
            "rewinds",
            "rework",
            "flaky_test_runs",
        ]
        errors, misses = problems.troubles[:2]
        assert (errors.count, errors.median) == (4, 0)
        assert sorted(errors.by, key=lambda one: one.label)[0] == Split("Hook error", 1)
        assert misses == Trouble(
            key="misses",
            name="Cache misses",
            definition="The Calls that wrote again what their predecessor left cached.",
            count=1,
            median=0,
            amount=1,
            amount_median=0,
            by=(Split("compaction", 1, 1),),
        )
        rework = problems.troubles[5]
        assert (rework.count, rework.amount, rework.amount_median) == (0, 1.85, 0)
        assert problems.address == (
            "#dash/t=wk,2026-11-05T10%3A00%3A00Z&by=event_kind&m=events.count"
            f"&m=error_events.sum&dr=project:{worked.project.id}@project"
            f"&dr=menu:{kitchen.menu.id}@menu"
            f"&dr=course:{kitchen.course.id}@course&col=none"
            f"&f=course:{kitchen.course.id}"
        )

    def test_a_project_has_its_failed_turns_and_no_parts_done_again(
        self, service: DigestService, worked: Record
    ) -> None:
        problems = service.read(f"project:{worked.project.id}").problems

        assert problems is not None
        assert problems.over is None
        keys = [one.key for one in problems.troubles]
        assert "failed_turns" in keys and "rework" not in keys
        failed = problems.troubles[keys.index("failed_turns")]
        assert (failed.count, failed.median) == (1, None)

    def test_none_where_nothing_is_out_of_the_ordinary(
        self,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        stew = _course(session, worked, kitchen, "Stew", ("1.00", "2.00"), (60, 70))

        problems = service.read(f"course:{stew.id}").problems

        assert problems is not None
        assert problems.none is True
        assert all(one.count == 0 for one in problems.troubles)

    def test_a_flaky_test_run_of_its_calls(
        self,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        tests = suite(session)
        test = Test(suite_id=tests.id, name="test_scale")
        ran = transcripts.tool_call(session, worked.calls[0], tool_use_id="toolu_test")
        session.add(test)
        session.flush()
        run = TestRun(
            transcript_id=ran.transcript_id,
            tool_call_id=ran.id,
            suite_id=tests.id,
            passed=True,
            tests=12,
            retries_allowed=2,
        )
        session.add(run)
        session.flush()
        session.add(
            TestFailure(
                test_run_id=run.id,
                test_id=test.id,
                suite_id=tests.id,
                attempts=2,
                flaky=True,
            )
        )
        session.flush()

        problems = service.read(f"course:{kitchen.course.id}").problems

        assert problems is not None
        assert problems.troubles[-1].key == "flaky_test_runs"
        assert problems.troubles[-1].count == 1

    def test_a_part_far_above_its_roles_usual_cost(
        self,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        for at, title in enumerate(("Broth", "Rice", "Beans", "Greens", "Bread")):
            _course(
                session, worked, kitchen, title, ("0.50", "0.50"), (60 + at, 61 + at)
            )
        roast = _course(session, worked, kitchen, "Roast", ("10.00", "10.00"), (70, 75))

        problems = service.read(f"menu:{kitchen.menu.id}").problems

        assert problems is not None
        assert problems.none is False
        assert problems.outliers == (
            Outlier(
                token=f"course:{roast.id}",
                name="Roast",
                role="cook",
                cost=20,
                against=Against(
                    Baseline(1, 1, 1, 5, "5 ended Course of the role cook"),
                    times=20,
                    rank=1,
                    of=6,
                ),
            ),
        )
        assert problems.more == 0
