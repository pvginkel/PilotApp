"""Revision 0075: a Plan Task's `task_number` (DB 692), over a record as
revision 0074 leaves it: the revision's downgrade builds 0074's schema in the
test's transaction, and its upgrade fills each row's number from its
`task_id`."""

from datetime import UTC, datetime

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import PlanTask, Project
from app.models.reference import TaskStatus
from tests.support.revisions import run_revision

REMOVED = datetime(2026, 11, 12, 10, 42, tzinfo=UTC)


class TestRevision0075:
    def test_its_downgrade_takes_the_number_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0075", "downgrade")

        assert "task_number" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns("plan_tasks")
        }

        run_revision(session, "0075", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_each_task_takes_its_t_k_ids_number_removed_ones_too(
        self, session: DbSession, project: Project
    ) -> None:
        ids = [
            "t12",
            "t07",
            "t0",
            "fix",
            "T4",
            "t",
            "t1a",
            "t١",
            "t3",
            "t9223372036854775807",
            # Over a `bigint`, which a save before the revision could write.
            "t9223372036854775808",
        ]
        session.add_all(
            PlanTask(
                project_id=project.id,
                task_id=task_id,
                position=None if task_id == "t3" else position,
                title="Verify in the app",
                status_code=TaskStatus.PENDING,
                removed_at=REMOVED if task_id == "t3" else None,
            )
            for position, task_id in enumerate(ids, start=1)
        )
        session.flush()

        run_revision(session, "0075", "downgrade")
        run_revision(session, "0075", "upgrade")

        assert dict(
            session.execute(
                select(PlanTask.task_id, PlanTask.task_number).where(
                    PlanTask.project_id == project.id
                )
            ).all()
        ) == {
            "t12": 12,
            "t07": 7,
            "t0": 0,
            "fix": None,
            "T4": None,
            "t": None,
            "t1a": None,
            "t١": None,
            "t3": 3,
            "t9223372036854775807": 9223372036854775807,
            "t9223372036854775808": None,
        }
