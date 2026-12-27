"""Revision 0068: a Plan Note's `note_number` (DB 614), over a record as
revision 0067 leaves it: the revision's downgrade builds 0067's schema in the
test's transaction, and its upgrade fills each row's number from its
`note_id`."""

from datetime import UTC, datetime

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import PlanNote, Project
from tests.support.revisions import run_revision

STRUCK = datetime(2026, 11, 12, 10, 42, tzinfo=UTC)


class TestRevision0065:
    def test_its_downgrade_takes_the_number_and_its_upgrade_adds_it(
        self, session: DbSession
    ) -> None:
        run_revision(session, "0068", "downgrade")

        assert "note_number" not in {
            column["name"]
            for column in inspect(session.connection()).get_columns("plan_notes")
        }

        run_revision(session, "0068", "upgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []

    def test_each_note_takes_its_n_k_ids_number_struck_ones_too(
        self, session: DbSession, project: Project
    ) -> None:
        ids = ["n12", "n07", "n0", "v3-key", "N4", "n", "n1a", "n١", "n3"]
        session.add_all(
            PlanNote(
                project_id=project.id,
                note_id=note_id,
                summary="Sweep",
                content="The fallback.",
                deleted_at=STRUCK if note_id == "n3" else None,
            )
            for note_id in ids
        )
        session.flush()

        run_revision(session, "0068", "downgrade")
        run_revision(session, "0068", "upgrade")

        assert dict(
            session.execute(
                select(PlanNote.note_id, PlanNote.note_number).where(
                    PlanNote.project_id == project.id
                )
            ).all()
        ) == {
            "n12": 12,
            "n07": 7,
            "n0": 0,
            "v3-key": None,
            "N4": None,
            "n": None,
            "n1a": None,
            "n١": None,
            "n3": 3,
        }
