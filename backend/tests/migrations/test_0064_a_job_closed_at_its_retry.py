"""Revision 0064: each retried job whose Item is open closed at its retry
(DB 278), over a record as revision 0063 leaves it, a retried job open."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Item, Project, User, Work
from app.models.reference import SessionState, WorkTrigger
from app.services.container import ServiceContainer
from tests.support.revisions import run_revision

PLACED = datetime(2026, 11, 20, 14, 2, tzinfo=UTC)


def _job(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    state: SessionState,
) -> Item:
    """A setup's job in `state`, its Item open."""
    job = models.Session(
        project_id=project.id,
        kind_code="job",
        cwd="/work/PilotProjects",
        token_hash=uuid.uuid4().hex * 2,
        state_code=state,
    )
    db.add(job)
    db.flush()
    container.record_service().place_work(
        project, job, "Setting up the project", trigger=WorkTrigger.SETUP
    )
    return db.get_one(Item, job.id)


def _retried(db: DbSession, job: Item, retry: Item, at: datetime) -> None:
    """`job` marked retried by `retry`, placed at `at`, as a Retry left it
    before this revision."""
    retry.created_at = at
    db.get_one(Work, job.id).retried_by_id = retry.id
    db.flush()


def _done(item: Item) -> tuple[datetime | None, str | None, object, bool]:
    return (item.done_at, item.done_cause_code, item.done_by_user_id, item.folded)


class TestRevision0064:
    def test_an_open_retried_job_is_closed_at_its_retrys_placing_by_no_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        failed = _job(session, container, project, SessionState.FAILED)
        stopped = _job(session, container, project, SessionState.STOPPED)
        retry = _job(session, container, project, SessionState.STOPPED)
        last = _job(session, container, project, SessionState.HELD)
        _retried(session, failed, stopped, PLACED)
        _retried(session, stopped, retry, PLACED + timedelta(minutes=1))
        _retried(session, retry, last, PLACED + timedelta(minutes=2))
        failed.folded = True
        session.flush()

        run_revision(session, "0064", "upgrade")

        assert [
            _done(session.get_one(Item, item.id))
            for item in (failed, stopped, retry, last)
        ] == [
            (PLACED, "cancelled", None, False),
            (PLACED + timedelta(minutes=1), "cancelled", None, False),
            (PLACED + timedelta(minutes=2), "cancelled", None, False),
            (None, None, None, False),
        ]
        assert session.get_one(models.Session, failed.id).state_code is (
            SessionState.FAILED
        )

    def test_a_retried_job_done_already_keeps_its_close(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
    ) -> None:
        """A Finish closed every open Item, a retried job's among them."""
        finished_at = PLACED + timedelta(hours=1)
        job = _job(session, container, project, SessionState.FAILED)
        retry = _job(session, container, project, SessionState.FAILED)
        _retried(session, job, retry, PLACED)
        for item in (job, retry):
            item.done_at = finished_at
            item.done_cause_code = "finished"
            item.done_by_user_id = person.id
        session.flush()

        run_revision(session, "0064", "upgrade")

        assert [_done(session.get_one(Item, item.id)) for item in (job, retry)] == [
            (finished_at, "finished", person.id, False)
        ] * 2

    def test_a_job_no_retry_replaced_stays_open(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        failed = _job(session, container, project, SessionState.FAILED)

        run_revision(session, "0064", "upgrade")

        assert _done(session.get_one(Item, failed.id)) == (None, None, None, False)

    def test_its_downgrade_leaves_the_closes(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        job = _job(session, container, project, SessionState.FAILED)
        retry = _job(session, container, project, SessionState.HELD)
        _retried(session, job, retry, PLACED)
        run_revision(session, "0064", "upgrade")

        run_revision(session, "0064", "downgrade")

        session.expire_all()
        assert _done(session.get_one(Item, job.id)) == (
            PLACED,
            "cancelled",
            None,
            False,
        )
