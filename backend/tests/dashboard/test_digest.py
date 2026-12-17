"""The digest of a thing (F150.19): where it stands, held, waiting on a
person, running with its run's steps and the time it still takes, or ended,
when and how; and its figures, each against its project's peers and every
project's, by the peers' one rule.

The record is `tests.support.dashboard.record`'s with the kitchen's labels:
on the project Recipe box, a work item's Session whose four Calls, from
09:31 to 09:33 UTC on 2026-11-12, cost 1.85 and carried out the course
Soup, of the role cook, still running. Its peers are courses added here,
each with Calls of its own: two ended on Recipe box and one ended on
another project; one running and one of another role are none."""

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.digest import Digest, DigestService, capped
from app.dashboard.digest_figures import Against, FigureWords
from app.dashboard.digest_now import Asked, Eta, RunNow, Steps
from app.dashboard.digest_problems import Outlier, Split, Trouble
from app.dashboard.digest_timeline import Gap, Part
from app.dashboard.things import Baseline
from app.exceptions import StateRefusedException
from app.models import (
    Block,
    Call,
    CIWait,
    ComponentVersion,
    Document,
    Hold,
    Project,
    Test,
    TestFailure,
    TestRun,
    User,
)
from app.models.reference import HoldKind, ProgressState, ProjectState, SessionState
from app.services.container import ServiceContainer
from tests.support import transcripts
from tests.support.dashboard import Labelled, Record, labelled, record
from tests.support.estimates import listed, timed
from tests.support.labels import COURSE, ci_build, suite, work_unit
from tests.support.transcripts import STARTED

pytestmark = pytest.mark.usefixtures("store")

ZONE = ZoneInfo("Europe/Amsterdam")

QUESTION = "# Which stock?\n\n```question id=Q1\n```\n"


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def kitchen(session: DbSession, worked: Record) -> Labelled:
    return labelled(session, worked)


@pytest.fixture
def service(container: ServiceContainer) -> DigestService:
    return container.digest_service()


def _at(minutes: float) -> datetime:
    return STARTED + timedelta(minutes=minutes)


def _in_zone(minutes: float) -> datetime:
    return _at(minutes).astimezone(ZONE)


def _course(
    session: DbSession,
    worked: Record,
    kitchen: Labelled,
    title: str,
    costs: tuple[str, ...],
    minutes: tuple[float, ...],
    *,
    ran_in: models.Session | None = None,
    ended: bool = True,
    role: str = "cook",
) -> models.WorkUnit:
    """A course of the menu, of `role`, whose Calls cost `costs` at
    `minutes` past the start, in a thread of their own that `ran_in` ran,
    the record's work item's where none is given."""
    unit = work_unit(
        session,
        f"kitchen|Dinner|{title}",
        COURSE,
        part_of=kitchen.menu,
        role=role,
        ended_at=_at(max(minutes)) if ended else None,
    )
    version = session.get_one(ComponentVersion, worked.thread.read_under_id)
    thread = transcripts.transcript(
        session,
        version,
        session_id=str(uuid.uuid4()),
        first_call_at=_at(min(minutes)),
        last_call_at=_at(max(minutes)),
    )
    start = transcripts.launch(
        session,
        thread,
        session_id=(ran_in or worked.work).id,
        work_unit_id=unit.id,
    )
    for position, (cost, minute) in enumerate(zip(costs, minutes, strict=True), 1):
        transcripts.call(
            session,
            thread,
            position,
            launch_id=start.id,
            completed_at=_at(minute),
            cost=Decimal(cost),
            rewind=False,
            cache_miss=False,
            past_ttl=False,
        )
    return unit


def _elsewhere(
    session: DbSession, person: User, environment: models.Environment
) -> models.Session:
    """A work Session of another project, Bakery."""
    bakery = Project(created_by_user_id=person.id, name="Bakery")
    session.add(bakery)
    session.flush()
    run = models.Session(
        project_id=bakery.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Bakery",
        token_hash="3" * 64,
        state_code=SessionState.ENDED,
    )
    session.add(run)
    session.flush()
    return run


@pytest.fixture
def peers(
    session: DbSession,
    person: User,
    environment: models.Environment,
    worked: Record,
    kitchen: Labelled,
) -> None:
    """The Soup's peers: Stew and Salad on Recipe box, Bread on Bakery; and
    Tart, still running, and Pie, a waiter's, which are none."""
    _course(session, worked, kitchen, "Stew", ("1.00", "2.00"), (60, 70))
    _course(session, worked, kitchen, "Salad", ("0.50", "0.50"), (80, 85))
    _course(
        session,
        worked,
        kitchen,
        "Bread",
        ("2.50", "2.50"),
        (90, 91),
        ran_in=_elsewhere(session, person, environment),
    )
    _course(session, worked, kitchen, "Tart", ("4.50", "4.50"), (100, 200), ended=False)
    _course(
        session, worked, kitchen, "Pie", ("0.05", "0.05"), (110, 111), role="waiter"
    )


def _figure(digest: Digest, key: str) -> FigureWords:
    assert digest.figures is not None
    return next(one for one in digest.figures.figures if one.key == key)


class TestRead:
    def test_it_names_the_thing_its_kind_and_its_project(
        self, service: DigestService, worked: Record, kitchen: Labelled
    ) -> None:
        digest = service.read(f"course:{kitchen.course.id}")

        assert (digest.thing, digest.kind, digest.kind_name, digest.name) == (
            f"course:{kitchen.course.id}",
            COURSE,
            "Course",
            "Soup",
        )
        assert digest.project is not None
        assert (digest.project.token, digest.project.label) == (
            f"project:{worked.project.id}",
            "Recipe box",
        )
        assert digest.as_of is None
        assert digest.cut == ()

    def test_the_sections_asked_for_alone(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        now = service.read(f"course:{kitchen.course.id}", sections=("now",))
        figures = service.read(f"course:{kitchen.course.id}", sections=("figures",))

        assert now.now is not None and now.figures is None
        assert figures.now is None and figures.figures is not None

    def test_a_key_no_thing_has_is_refused_with_the_nearest(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        with pytest.raises(StateRefusedException) as refused:
            service.read("course:99999")

        assert str(refused.value) == (
            "Cannot read the work because its thing has 1 fault.\n"
            '- thing=course:99999: no Course has the key "99999".\n'
            "A thing reads <dimension>:<key>, its part one a view opens on, as "
            "find_work hands it back, as in psession:<id>."
        )

    def test_a_kind_no_view_opens_on_is_refused_with_the_nearest(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        with pytest.raises(StateRefusedException) as refused:
            service.read("cours:1")

        assert str(refused.value) == (
            "Cannot read the work because its thing has 1 fault.\n"
            '- thing=cours:1: "cours" is no focus. Did you mean "course"? A focus '
            "is project, psession, menu, course or dish.\n"
            "A thing reads <dimension>:<key>, its part one a view opens on, as "
            "find_work hands it back, as in psession:<id>."
        )

    def test_a_thing_with_more_of_a_state_is_refused(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        with pytest.raises(StateRefusedException) as refused:
            service.read(f"course:{kitchen.course.id}&by=dish")

        assert str(refused.value).splitlines()[1] == (
            f"- thing=course:{kitchen.course.id}&by=dish: a thing is one token and "
            "no other part of a view's state."
        )


class TestNow:
    def test_a_running_thing_has_its_run_its_steps_and_the_time_it_still_takes(
        self,
        container: ServiceContainer,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        container.record_service().place_work(
            worked.project, worked.work, "Scale the recipes"
        )
        timed(session, worked.work.id, "code-writer", 20)
        listed(session, worked.work.id, "code-writer", running=5, pending=1)
        session.add(
            models.ProgressStep(
                work_id=worked.work.id,
                code="first",
                label="Read the recipes",
                position=3,
                state_code=ProgressState.DONE,
                started_at=_at(0),
                ended_at=_at(1),
            )
        )
        session.flush()

        now = service.read(f"course:{kitchen.course.id}").now

        assert now is not None
        assert (now.state, now.held, now.asks, now.last_call) == (
            "running",
            None,
            (),
            _in_zone(3),
        )
        assert len(now.runs) == 1
        run = now.runs[0]
        assert run.steps is not None
        assert run.steps.since == now.since
        started = session.scalar(
            select(models.ProgressStep.started_at).where(
                models.ProgressStep.work_id == worked.work.id,
                models.ProgressStep.code == "running",
            )
        )
        assert started is not None
        assert now.since == started.astimezone(ZONE)
        assert run == RunNow(
            token=f"psession:{worked.work.id}",
            name="#1 Scale the recipes",
            steps=Steps(
                done=1, of=3, in_progress=("The step that runs",), since=now.since
            ),
            eta=Eta("35 min left", "code-writer"),
            open=f"/projects/draft-{worked.project.number}/sessions/{worked.work.id}",
        )
        assert (now.ended_at, now.outcome) == (None, None)
        assert now.address.startswith("#dash/t=wk,")
        assert now.address.endswith(f"&f=course:{kitchen.course.id}")

    def test_a_held_thing_says_the_kind_of_its_hold_and_since_when(
        self,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        session.add(
            Hold(
                session_id=worked.work.id,
                kind_code=HoldKind.WEEK_HALT,
                started_at=_at(4),
            )
        )
        session.flush()

        now = service.read(f"psession:{worked.work.id}").now

        assert now is not None
        assert (now.state, now.held, now.since) == ("held", "week_halt", _in_zone(4))

    def test_a_thing_waiting_on_a_person_names_the_asks_handed_to_them(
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
        block.handed_at = _at(2)
        worked.work.state_code = SessionState.IDLE
        session.flush()

        now = service.read(f"course:{kitchen.course.id}").now

        assert now is not None
        assert (now.state, now.since, now.asks) == (
            "waiting",
            _in_zone(2),
            (Asked("Which stock?", 1, _in_zone(2)),),
        )

    def test_a_turn_that_goes_on_is_running_whatever_it_asked(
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
        session.query(Block).filter(Block.document_id == item.id).one().handed_at = _at(
            2
        )
        session.flush()

        now = service.read(f"course:{kitchen.course.id}").now

        assert now is not None
        assert now.state == "running"
        assert len(now.asks) == 1

    def test_a_thing_that_ended_says_when_and_how(
        self, session: DbSession, service: DigestService, kitchen: Labelled
    ) -> None:
        kitchen.course.ended_at = _at(8)
        session.flush()

        now = service.read(f"course:{kitchen.course.id}").now

        assert now is not None
        assert (now.state, now.since, now.ended_at, now.outcome, now.runs) == (
            "ended",
            _in_zone(8),
            _in_zone(8),
            "Served",
            (),
        )


class TestFigures:
    @pytest.mark.usefixtures("peers")
    def test_each_figure_against_its_projects_peers_and_every_projects(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        digest = service.read(f"course:{kitchen.course.id}", sections=("figures",))

        assert digest.figures is not None
        assert digest.figures.partial is True
        assert [one.key for one in digest.figures.figures] == [
            "cost.sum",
            "calls.count",
            "elapsed",
            "held",
            "waited_on_person",
            "active",
            "miss_cost.sum",
            "r:rework_share",
            "ctx.max",
            "units.count.dish",
            "cost.mean.dish",
        ]
        assert _figure(digest, "cost.sum") == FigureWords(
            key="cost.sum",
            name="Cost (sum)",
            unit="US dollars",
            definition=(
                "A Call's tokens of each kind at the Price in force when it ran, "
                "in US dollars; an estimate's is its Turn's own reported cost. "
                "Sum over the calls: the items' figures added up."
            ),
            value=1.85,
            project=Against(
                Baseline(2, 1.5, 2.5, 2, "2 ended Course of the role cook"),
                times=0.93,
                rank=2,
                of=3,
            ),
            every=Against(
                Baseline(3, 2, 4, 3, "3 ended Course of the role cook"),
                times=0.62,
                rank=3,
                of=4,
            ),
        )
        assert digest.figures.address == (
            "#dash/t=all&by=course&m=cost.sum&m=calls.count&m=miss_cost.sum"
            "&m=r:rework_share&m=ctx.max&m=units.count.dish&m=cost.mean.dish"
            f"&m=planned_dishes.sum&col=none&f=course:{kitchen.course.id}"
        )

    @pytest.mark.usefixtures("peers")
    def test_the_time_to_its_last_call_against_its_peers(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        digest = service.read(f"course:{kitchen.course.id}", sections=("figures",))

        elapsed = _figure(digest, "elapsed")
        assert (elapsed.value, elapsed.unit) == (120, "seconds")
        assert elapsed.project == Against(
            Baseline(450, 375, 525, 2, "2 ended Course of the role cook"),
            times=0.27,
            rank=3,
            of=3,
        )
        assert elapsed.every == Against(
            Baseline(300, 180, 450, 3, "3 ended Course of the role cook"),
            times=0.4,
            rank=3,
            of=4,
        )

    def test_the_time_held_and_waited_on_a_person_and_the_active_time_left(
        self,
        container: ServiceContainer,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        session.add(
            Hold(
                session_id=worked.work.id,
                kind_code=HoldKind.SLOT,
                started_at=_at(0),
                ended_at=_at(1.5),
            )
        )
        documents = container.document_service()
        item = documents.register(
            worked.project, worked.work, "/work/docs/stock.md"
        ).item
        documents.publish_read(
            session.get_one(Document, item.id), QUESTION, worked.work.id
        )
        block = session.query(Block).filter(Block.document_id == item.id).one()
        block.handed_at = _at(1.25)
        block.done_at = _at(2.5)
        session.flush()

        digest = service.read(f"course:{kitchen.course.id}", sections=("figures",))

        assert [
            (one.key, one.value)
            for one in digest.figures.figures[2:6]  # type: ignore[union-attr]
        ] == [("elapsed", 120), ("held", 30), ("waited_on_person", 75), ("active", 30)]

    @pytest.mark.usefixtures("peers")
    def test_the_times_held_waited_and_active_against_the_peers_own(
        self,
        session: DbSession,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        session.add(
            Hold(
                session_id=worked.work.id,
                kind_code=HoldKind.SLOT,
                started_at=_at(62),
                ended_at=_at(66),
            )
        )
        session.flush()

        digest = service.read(f"course:{kitchen.course.id}", sections=("figures",))

        held = _figure(digest, "held")
        assert (held.value, held.project, held.every) == (
            0,
            Against(
                Baseline(120, 60, 180, 2, "2 ended Course of the role cook"),
                times=0,
                rank=2,
                of=3,
            ),
            Against(
                Baseline(0, 0, 120, 3, "3 ended Course of the role cook"),
                times=None,
                rank=2,
                of=4,
            ),
        )
        active = _figure(digest, "active")
        assert (active.value, active.project, active.every) == (
            120,
            Against(
                Baseline(330, 315, 345, 2, "2 ended Course of the role cook"),
                times=0.36,
                rank=3,
                of=3,
            ),
            Against(
                Baseline(300, 180, 330, 3, "3 ended Course of the role cook"),
                times=0.4,
                rank=3,
                of=4,
            ),
        )
        waited = _figure(digest, "waited_on_person")
        assert waited.every is not None and waited.every.baseline.median == 0

    @pytest.mark.usefixtures("peers")
    def test_a_project_is_held_where_its_sessions_are(
        self, session: DbSession, service: DigestService, worked: Record
    ) -> None:
        bakery = session.scalars(select(Project).where(Project.name == "Bakery")).one()
        bakery.state_code, bakery.slug = ProjectState.FINISHED, "bakery"
        baking = session.scalars(
            select(models.Session).where(models.Session.project_id == bakery.id)
        ).one()
        session.add_all(
            [
                Hold(
                    session_id=worked.work.id,
                    kind_code=HoldKind.WEEK_HALT,
                    started_at=_at(10),
                    ended_at=_at(50),
                ),
                Hold(
                    session_id=baking.id,
                    kind_code=HoldKind.SLOT,
                    started_at=_at(90.25),
                    ended_at=_at(90.75),
                ),
            ]
        )
        session.flush()

        digest = service.read(
            f"project:{worked.project.id}", sections=("figures", "timeline")
        )

        held = _figure(digest, "held")
        assert held.value == 2400
        assert held.every is not None and held.every.baseline.median == 30
        assert _figure(digest, "active").value == 11940 - 2400
        assert digest.timeline is not None
        gap = digest.timeline.gaps[0]
        assert (gap.start, gap.end, gap.cause, gap.detail) == (
            _in_zone(3),
            _in_zone(60),
            "hold",
            "week_halt",
        )

    @pytest.mark.usefixtures("peers")
    def test_a_figure_it_has_none_of_has_no_rank_among_its_peers(
        self, session: DbSession, service: DigestService, kitchen: Labelled
    ) -> None:
        souffle = work_unit(
            session, "kitchen|Dinner|Souffle", COURSE, part_of=kitchen.menu, role="cook"
        )

        digest = service.read(f"course:{souffle.id}", sections=("figures",))

        cost = _figure(digest, "cost.sum")
        assert cost.value is None
        assert cost.every == Against(
            Baseline(3, 2, 4, 3, "3 ended Course of the role cook"),
            times=None,
            rank=None,
            of=4,
        )

    def test_a_projects_figures_have_no_projects_peers(
        self, service: DigestService, worked: Record
    ) -> None:
        digest = service.read(f"project:{worked.project.id}", sections=("figures",))

        assert digest.figures is not None
        keys = [one.key for one in digest.figures.figures]
        assert keys[-2:] == ["calls.count.psession", "cost.mean.psession"]
        assert all(one.project is None for one in digest.figures.figures)

    @pytest.mark.usefixtures("peers")
    def test_an_ended_thing_is_never_among_its_own_peers(
        self, session: DbSession, service: DigestService, kitchen: Labelled
    ) -> None:
        kitchen.course.ended_at = _at(8)
        session.flush()

        digest = service.read(
            f"course:{kitchen.course.id}", sections=("figures", "problems")
        )

        cost = _figure(digest, "cost.sum")
        assert cost.project is not None and cost.every is not None
        assert (cost.project.baseline.count, cost.every.baseline.count) == (2, 3)
        assert digest.problems is not None
        assert digest.problems.over == "3 ended Course of the role cook"

    def test_the_labellers_own_measures_where_the_thing_has_them(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        menu = service.read(f"menu:{kitchen.menu.id}", sections=("figures",))
        course = service.read(f"course:{kitchen.course.id}", sections=("figures",))

        assert _figure(menu, "planned_dishes.sum").value == 3
        assert "planned_dishes.sum" not in [
            one.key
            for one in course.figures.figures  # type: ignore[union-attr]
        ]


class TestCapped:
    def test_past_its_budget_it_cuts_the_figures_from_the_last(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        digest = service.read(f"course:{kitchen.course.id}", sections=("figures",))
        assert digest.figures is not None

        cut = capped(
            digest,
            100,
            lambda one: 0 if one.figures is None else 50 * len(one.figures.figures),
        )

        assert cut.figures is not None
        assert [one.key for one in cut.figures.figures] == ["cost.sum", "calls.count"]
        assert cut.cut == (
            f"figures: the last {len(digest.figures.figures) - 2} of "
            f"{len(digest.figures.figures)}, past the answer's 100 bytes",
        )

    @pytest.mark.usefixtures("peers")
    def test_the_timelines_parts_are_cut_first(
        self, service: DigestService, kitchen: Labelled
    ) -> None:
        digest = service.read(f"menu:{kitchen.menu.id}")
        assert digest.timeline is not None

        cut = capped(
            digest,
            100,
            lambda one: 0 if one.timeline is None else 50 * len(one.timeline.parts),
        )

        assert cut.timeline is not None
        assert [one.name for one in cut.timeline.parts] == ["Soup", "Stew"]
        assert cut.cut == (
            "timeline.parts: the last 4 of 6, past the answer's 100 bytes",
        )
        assert cut.figures == digest.figures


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


class TestProblems:
    @pytest.mark.usefixtures("peers")
    def test_each_trouble_against_its_peers_median(
        self, service: DigestService, kitchen: Labelled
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
            f"&m=error_events.sum&dr=menu:{kitchen.menu.id}@menu"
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
