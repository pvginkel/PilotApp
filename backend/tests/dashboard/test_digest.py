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
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.digest import (
    Against,
    Asked,
    Digest,
    DigestService,
    Eta,
    FigureWords,
    RunNow,
    Steps,
    capped,
)
from app.dashboard.things import Baseline
from app.exceptions import StateRefusedException
from app.models import Block, ComponentVersion, Document, Hold, Project, User
from app.models.reference import HoldKind, ProgressState, SessionState
from app.services.container import ServiceContainer
from tests.support import transcripts
from tests.support.dashboard import Labelled, Record, labelled, record
from tests.support.estimates import listed, timed
from tests.support.labels import COURSE, work_unit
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

    def test_a_projects_figures_have_no_projects_peers(
        self, service: DigestService, worked: Record
    ) -> None:
        digest = service.read(f"project:{worked.project.id}", sections=("figures",))

        assert digest.figures is not None
        keys = [one.key for one in digest.figures.figures]
        assert keys[-2:] == ["calls.count.psession", "cost.mean.psession"]
        assert all(one.project is None for one in digest.figures.figures)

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
        digest = service.read(f"course:{kitchen.course.id}")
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
