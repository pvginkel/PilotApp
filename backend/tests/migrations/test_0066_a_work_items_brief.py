"""Revision 0066: a worker's run's `brief` (DB 652), over a record as revision
0062 leaves it: the revision's downgrade builds 0062's schema in the test's
transaction, and its upgrade fills each brief from its run's first Turn."""

import uuid
from datetime import UTC, datetime

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session as DbSession

from app import models
from app.extensions import db as app_db
from app.models import Environment, Project, Turn
from app.models.reference import SessionState, TurnCause, WorkTrigger
from app.services.brief_service import TRAILER_HEADING
from app.services.container import ServiceContainer
from tests.support.revisions import run_revision

TRAILER = (
    f"{TRAILER_HEADING}\n"
    "- Auto pilot is off, and these grants hold for this session:\n"
    "Push to pilot/camp/the-badge.\n"
    "- The project's handbook:\n"
    "Badges are round.\n"
)


def _run(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    message: str,
    *,
    cause: TurnCause = TurnCause.BRIEF,
    kind: str = "work",
) -> uuid.UUID:
    """A run of `kind` whose first Turn, sent for `cause`, is `message`."""
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code=kind,
        cwd="/work/Camp",
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.IDLE,
    )
    db.add(run)
    db.flush()
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message=message,
            started_at=datetime.now(UTC),
            cause_code=cause,
        )
    )
    container.record_service().place_work(
        project,
        run,
        "The badge",
        trigger=WorkTrigger.SETUP if kind == "job" else None,
    )
    return run.id


def _brief(db: DbSession, work_id: uuid.UUID) -> str | None:
    return db.scalars(
        text("SELECT brief FROM work WHERE id = :id"), {"id": work_id}
    ).one()


def _upgraded(db: DbSession) -> None:
    run_revision(db, "0066", "downgrade")
    run_revision(db, "0066", "upgrade")


class TestRevision0063:
    def test_its_downgrade_takes_the_brief_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0066", "downgrade")

        assert "brief" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns("work")
        }

        run_revision(session, "0066", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_a_work_items_brief_is_its_first_turn_before_the_trailer(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        brief = "Rename the badge.\n\nKeep its colour."
        run = _run(session, container, project, environment, f"{brief}\n\n{TRAILER}")

        _upgraded(session)

        assert _brief(session, run) == brief

    def test_a_brief_quoting_the_trailers_heading_is_cut_at_its_last(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        brief = f"Start anew from the earlier brief:\n\n{TRAILER}\nKeep its colour."
        run = _run(session, container, project, environment, f"{brief}\n\n{TRAILER}")

        _upgraded(session)

        assert _brief(session, run) == brief

    def test_a_first_turn_with_no_trailer_is_the_brief_whole(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _run(session, container, project, environment, "Rename the badge.\n")

        _upgraded(session)

        assert _brief(session, run) == "Rename the badge.\n"

    def test_a_later_run_and_a_job_keep_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        message = f"Go on.\n\n{TRAILER}"
        later = [
            _run(session, container, project, environment, message, cause=cause)
            for cause in (TurnCause.CONTINUATION, TurnCause.CLARIFICATION)
        ]
        job = _run(session, container, project, environment, message, kind="job")

        _upgraded(session)

        assert [_brief(session, run) for run in [*later, job]] == [None, None, None]
