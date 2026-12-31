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

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.digest import Digest, DigestService, capped
from app.dashboard.digest_figures import Against, FigureWords
from app.dashboard.digest_now import Asked, Eta, RunNow, Steps
from app.dashboard.things import Baseline
from app.exceptions import StateRefusedException
from app.models import Block, Document, Hold, Project, User
from app.models.reference import HoldKind, ProgressState, ProjectState, SessionState
from app.services.container import ServiceContainer
from tests.dashboard.digest.support import (
    QUESTION,
    ZONE,
    _at,
    _course,
    _elsewhere,
    _in_zone,
)
from tests.support.dashboard import Labelled, Record
from tests.support.estimates import listed, timed
from tests.support.labels import COURSE, work_unit

pytestmark = pytest.mark.usefixtures("store")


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

    def test_the_only_thing_of_its_kind_has_its_figures_and_no_peers(
        self, service: DigestService, session: DbSession, worked: Record
    ) -> None:
        # The loose thread's Call is on no project: the project's row is then
        # the view's only one.
        session.delete(worked.calls[4])
        session.flush()

        digest = service.read(f"project:{worked.project.id}")

        cost = _figure(digest, "cost.sum")
        assert (cost.value, cost.project, cost.every) == (2.6, None, None)
        assert digest.problems is not None
        misses = next(one for one in digest.problems.troubles if one.key == "misses")
        assert (misses.count, misses.median) == (1, None)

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


class TestAPilotSession:
    """The digest of a run of Pilot's own that has ended, against two others that
    have: Stew's on its project, and Bread's on another."""

    @pytest.fixture
    def digest(
        self,
        session: DbSession,
        person: User,
        environment: models.Environment,
        service: DigestService,
        worked: Record,
        kitchen: Labelled,
    ) -> Digest:
        again = models.Session(
            project_id=worked.project.id,
            environment_id=environment.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="5" * 64,
            state_code=SessionState.ENDED,
        )
        session.add(again)
        session.flush()
        baking = _elsewhere(session, person, environment)
        _course(
            session, worked, kitchen, "Stew", ("1.00", "2.00"), (60, 70), ran_in=again
        )
        _course(
            session, worked, kitchen, "Bread", ("2.50", "2.50"), (90, 91), ran_in=baking
        )
        worked.work.state_code = SessionState.ENDED
        worked.work.ended_at, again.ended_at, baking.ended_at = _at(9), _at(71), _at(92)
        session.flush()
        return service.read(f"psession:{worked.work.id}")

    def test_it_says_whose_it_is_when_it_ended_and_how(
        self, digest: Digest, worked: Record
    ) -> None:
        assert (digest.kind, digest.kind_name, digest.name) == (
            "psession",
            "Pilot session",
            "Work",
        )
        assert digest.project is not None
        assert digest.project.token == f"project:{worked.project.id}"
        now = digest.now
        assert now is not None
        assert (now.state, now.since, now.ended_at, now.outcome, now.last_call) == (
            "ended",
            _in_zone(9),
            _in_zone(9),
            "ended",
            _in_zone(3),
        )
        assert (now.held, now.asks, now.runs) == (None, (), ())

    def test_its_figures_are_a_whole_runs_and_count_by_its_turns(
        self, digest: Digest
    ) -> None:
        assert digest.figures is not None
        assert digest.figures.partial is False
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
            "calls.count.pturn",
            "cost.mean.pturn",
        ]
        assert _figure(digest, "cost.mean.pturn").value == 1.85
        cost = _figure(digest, "cost.sum")
        assert (cost.value, cost.project, cost.every) == (
            1.85,
            Against(
                Baseline(3, 3, 3, 1, "1 ended Pilot session"), times=0.62, rank=2, of=2
            ),
            Against(
                Baseline(4, 3.5, 4.5, 2, "2 ended Pilot sessions"),
                times=0.46,
                rank=3,
                of=3,
            ),
        )

    def test_its_timeline_is_its_turns_and_its_problems_are_against_other_runs(
        self, digest: Digest, worked: Record
    ) -> None:
        assert digest.timeline is not None
        [turn] = digest.timeline.parts
        assert (turn.token, turn.name, turn.start, turn.end, turn.cost) == (
            f"pturn:{worked.work_turn.id}",
            "Turn 1 · brief",
            _in_zone(1),
            _in_zone(3),
            1.85,
        )
        assert digest.problems is not None
        assert digest.problems.over == "2 ended Pilot sessions"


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
