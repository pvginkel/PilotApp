"""Revision 0069: a Research Assignment's `named_at` (DB 292), over a record as
revision 0068 leaves it: the revision's downgrade builds 0068's schema in the
test's transaction, and its upgrade fills each row's time from its Work's
Item's `created_at`."""

import uuid
from datetime import UTC, datetime

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.researches import standing
from app.extensions import db as app_db
from app.models import Block, Document, Item, Project, ResearchAssignment
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from tests.support.revisions import run_revision

ADDED = datetime(2026, 11, 2, 8, 15, tzinfo=UTC)
ADDED_AGAIN = datetime(2026, 11, 3, 14, 40, tzinfo=UTC)
NOT_THEN = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)

KEYS = """---
title: Plan review for 060
---

```decision id=D1
options:
  - Rotate now
  - Wait for the window
```

```question id=Q1
```
"""


def _work(
    session: DbSession,
    container: ServiceContainer,
    project: Project,
    title: str,
    created_at: datetime,
) -> models.Work:
    run = models.Session(
        project_id=project.id,
        kind_code="work",
        cwd="/work/Example",
        token_hash=f"hash-{uuid.uuid4()}",
        state_code=SessionState.RUNNING,
    )
    session.add(run)
    session.flush()
    work = container.record_service().place_work(project, run, title)
    session.get_one(Item, work.id).created_at = created_at
    session.flush()
    return work


class TestRevision0066:
    def test_its_downgrade_takes_the_time_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0069", "downgrade")

        assert "named_at" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns(
                "research_assignments"
            )
        }

        run_revision(session, "0069", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_each_naming_takes_its_work_items_created_at_and_still_stands(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        review = documents.register(
            project, project_session, "/work/Example/review.md"
        ).item
        documents.publish_read(
            session.get_one(Document, review.id), KEYS, project_session.id
        )
        d1, q1 = (
            session.scalars(
                select(Block).where(
                    Block.document_id == review.id, Block.local_id == local_id
                )
            ).one()
            for local_id in ("D1", "Q1")
        )
        first = _work(session, container, project, "Checking the hosts", ADDED)
        again = _work(session, container, project, "Trying one host", ADDED_AGAIN)
        session.add_all(
            [
                ResearchAssignment(work_id=first.id, block_id=d1.id, named_at=NOT_THEN),
                ResearchAssignment(work_id=first.id, block_id=q1.id, named_at=NOT_THEN),
                ResearchAssignment(work_id=again.id, block_id=d1.id, named_at=NOT_THEN),
            ]
        )
        session.flush()

        run_revision(session, "0069", "downgrade")
        run_revision(session, "0069", "upgrade")

        assert sorted(
            session.execute(
                select(
                    ResearchAssignment.work_id,
                    ResearchAssignment.block_id,
                    ResearchAssignment.named_at,
                )
            ).all()
        ) == sorted(
            [
                (first.id, d1.id, ADDED),
                (first.id, q1.id, ADDED),
                (again.id, d1.id, ADDED_AGAIN),
            ]
        )
        assert sorted(session.execute(standing()).all()) == sorted(
            [(d1.id, again.id), (q1.id, first.id)]
        )
