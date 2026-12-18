"""`pilot-store`'s `add_researches` (TD §4.5, F86): blocks named to a worker's run already going."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine import researches
from app.engine.bus import EngineEvent, ProjectChanged
from app.engine.paths import tree_path
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Block,
    Document,
    Environment,
    Item,
    Project,
    ResearchAssignment,
    User,
    Work,
)
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from app.services.working_on import holds
from app.services.working_on_reading import Reading
from tests.services.pilot_store.support import (
    CUT_OVER,
    _admitted,
    _block,
    _brain,
    _effects,
    _other_project,
    _pass,
    _registered,
    _researches,
    _service,
    _work,
)


def _going(
    db: DbSession, container: ServiceContainer, project: Project, standing: str
) -> models.Session:
    """A worker's run in `standing`: a Session state, `failed` with its nudge
    owed (`owed`), or `done`, done at its turn's end."""
    if standing == "owed":
        run = _work(db, container, project, SessionState.FAILED)
        run.nudge_owed_at = datetime.now(UTC)
        db.flush()
        return run
    if standing == "done":
        run = _work(db, container, project, SessionState.IDLE)
        container.record_service().work_done(run.id, datetime.now(UTC))
        return run
    return _work(db, container, project, SessionState(standing))


def _named(db: DbSession, item: Item) -> list[tuple[str, uuid.UUID]]:
    """The document's blocks with a standing research naming, each local id
    with the Work it names, in the document's order."""
    standing_research = researches.standing().subquery()
    return [
        (local_id, work_id)
        for local_id, work_id in db.execute(
            select(Block.local_id, standing_research.c.work_id)
            .join(standing_research, standing_research.c.block_id == Block.id)
            .where(Block.document_id == item.id)
            .order_by(Block.position)
        )
    ]


class TestPilotStoreServiceAddResearches:
    """`add_researches` (F65.5; DB 292, 293): blocks named to a worker's run
    already going, held through it as a researched block is, the latest
    naming standing; no Effect."""

    @pytest.mark.parametrize(
        "standing", ["running", "starting", "held", "idle", "owed"]
    )
    def test_a_run_in_flight_is_named_for_the_blocks_and_holds_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        standing: str,
    ) -> None:
        """DB 294: a run the server goes on with by itself, `failed` at the
        quota wall with its nudge owed among them."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, standing)
        before = datetime.now(UTC)

        named = _service(container).add_researches(
            _admitted(job), run.id, [f"{document.id}/D1", f"{document.id}/Q1"]
        )

        assert named == [f"{document.id}/Q1", f"{document.id}/D1"]
        assert _named(session, document) == [("Q1", run.id), ("D1", run.id)]
        stamps = session.scalars(
            select(ResearchAssignment.named_at).where(
                ResearchAssignment.work_id == run.id
            )
        ).all()
        assert len(stamps) == 2
        assert all(before <= stamp <= datetime.now(UTC) for stamp in stamps)
        held = holds(Reading(session), [document.id]).held
        assert {
            _block(session, document, local_id).id: (hold.work_id, hold.research)
            for local_id in ("Q1", "D1")
            for hold in [held[_block(session, document, local_id).id]]
        } == {
            _block(session, document, "Q1").id: (run.id, True),
            _block(session, document, "D1").id: (run.id, True),
        }
        assert _effects(session) == []
        assert read_records(session, job.id, limit=10) == []

    def test_the_projects_screens_move_once_the_naming_commits(
        self,
        session: DbSession,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
        environment: Environment,
    ) -> None:
        """The block's line on an open timeline names the run from the
        commit, not from whatever moves the project next."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        brain, run_id, blocks = _admitted(job), run.id, [f"{document.id}/D1"]
        project_id = project.id
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            _service(container).add_researches(brain, run_id, blocks)

        assert ProjectChanged(project_id) in engine_events

    def test_a_chat_names_them_too_and_the_answer_lists_every_block_named(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        chat = _brain(session, project, environment)
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        container.record_service().research(
            project,
            session.get_one(Work, run.id),
            [_block(session, document, "Q2")],
        )

        named = _service(container).add_researches(
            _admitted(chat), run.id, [f"{document.id}/D1"]
        )

        assert named == [f"{document.id}/Q2", f"{document.id}/D1"]

    def test_the_latest_naming_stands_over_a_later_work_items_earlier_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 292: the latest `named_at` stands, whatever its Work's `seq`;
        the earlier naming is kept, and its run's line names the block no
        more."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        going = _going(session, container, project, "running")
        later = _going(session, container, project, "running")
        d1 = _block(session, document, "D1")
        container.record_service().research(
            project, session.get_one(Work, later.id), [d1]
        )
        assert _named(session, document) == [("D1", later.id)]

        _service(container).add_researches(
            _admitted(job), going.id, [f"{document.id}/D1"]
        )

        assert _named(session, document) == [("D1", going.id)]
        assert _researches(session) == sorted([(going.id, d1.id), (later.id, d1.id)])
        assert holds(Reading(session), [document.id]).held[d1.id].work_id == going.id

    def test_a_block_the_person_had_is_pilots_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """A naming moves the block back to Pilot (`handing`)."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        d1 = _block(session, document, "D1")
        d1.handed_at = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)
        session.flush()

        _service(container).add_researches(
            _admitted(job), run.id, [f"{document.id}/D1"]
        )

        assert d1.handed_at is None

    @pytest.mark.parametrize(
        ("standing", "reason"),
        [
            ("stopped", "it is not going on: its session is stopped"),
            ("failed", "it is not going on: its session is failed"),
            ("done", "it is done"),
        ],
    )
    def test_a_run_not_in_flight_is_refused_and_nothing_named(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        standing: str,
        reason: str,
    ) -> None:
        """DB 293, 294: a person's Stop, a failure, a turn's end."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, standing)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_researches(
                _admitted(job), run.id, [f"{document.id}/D1"]
            )

        assert refused.value.message == (
            f"Cannot name blocks to Pitching the tent because {reason}"
        )
        assert _researches(session) == []

    def test_a_job_and_an_item_that_is_no_work_item_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        brain = _brain(session, project, environment)
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        job = _pass(session, container, project, environment, run, token="job-token")
        blocks = [f"{document.id}/D1"]

        with pytest.raises(InvalidOperationException) as own:
            _service(container).add_researches(_admitted(brain), job.id, blocks)
        with pytest.raises(InvalidOperationException) as prose:
            _service(container).add_researches(_admitted(brain), document.id, blocks)

        assert own.value.message == (
            "Cannot name blocks to Pre-ruling camp/2 because it is Pilot's own work"
        )
        assert prose.value.message == (
            "Cannot name blocks to survey.md because it is no work item"
        )
        assert _researches(session) == []

    def test_an_item_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        elsewhere = _going(
            session, container, _other_project(session, person), "running"
        )

        with pytest.raises(RecordNotFoundException):
            _service(container).add_researches(
                _admitted(job), elsewhere.id, [f"{document.id}/D1"]
            )

        assert _researches(session) == []

    @pytest.mark.parametrize(
        ("block", "refusal", "message"),
        [
            pytest.param(
                "A1",
                InvalidOperationException,
                "Cannot name blocks to Pitching the tent because block A1 of"
                " {path} is answered",
                id="claimed",
            ),
            pytest.param("D9", RecordNotFoundException, None, id="no-block"),
        ],
    )
    def test_a_block_the_record_refuses_names_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        block: str,
        refusal: type[Exception],
        message: str | None,
    ) -> None:
        """The same blocks `add_item`'s `researches` takes, with the same
        refusals (`RecordService.researchable`)."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        run = _going(session, container, project, "running")

        with pytest.raises(refusal) as refused:
            _service(container).add_researches(
                _admitted(job), run.id, [f"{document.id}/D1", f"{document.id}/{block}"]
            )

        if message is not None:
            assert isinstance(refused.value, InvalidOperationException)
            path = tree_path(project, session.get_one(Document, document.id).path)
            assert refused.value.message == message.format(path=path)
        assert _researches(session) == []

    def test_a_block_the_run_names_already_is_refused_and_nothing_named(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 292: a Work names a Block once."""
        job = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _going(session, container, project, "running")
        d1 = _block(session, document, "D1")
        container.record_service().research(
            project, session.get_one(Work, run.id), [d1]
        )

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_researches(
                _admitted(job), run.id, [f"{document.id}/Q1", f"{document.id}/D1"]
            )

        path = tree_path(project, session.get_one(Document, document.id).path)
        assert refused.value.message == (
            f"Cannot name blocks to Pitching the tent because it names block D1 of"
            f" {path} already"
        )
        assert _researches(session) == [(run.id, d1.id)]
