"""Revision 0070: one notification per item (decision 88, point 7, of
`design/database.md` at `2684507a`), over a record as revision 0069 leaves it:
every Item Sighting deleted and every `alarm_seen_at` set to none, no column
added or dropped."""

from datetime import UTC, datetime

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.extensions import db as app_db
from app.models import Item, ItemSighting, Project, ProjectMember, User
from app.models.reference import UserKind
from tests.support.revisions import run_revision

SEEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)


def _member(session: DbSession, project: Project, person: User) -> ProjectMember:
    member = ProjectMember(
        project_id=project.id, user_id=person.id, joined_at=datetime.now(UTC)
    )
    session.add(member)
    session.flush()
    return member


class TestRevision0070:
    def test_every_sighting_and_every_alarm_seen_at_is_cleared(
        self, session: DbSession, project: Project, person: User, item: Item
    ) -> None:
        bea = User(
            kind_code=UserKind.PERSON,
            subject="subject-bea",
            handle="bea",
            name="Bea Example",
            avatar_slot=2,
        )
        session.add(bea)
        session.flush()
        person.alarm_seen_at = SEEN
        bea.alarm_seen_at = SEEN
        session.add_all(
            ItemSighting(member_id=_member(session, project, who).id, item_id=item.id)
            for who in (person, bea)
        )
        session.flush()

        run_revision(session, "0070", "upgrade")

        assert session.scalars(select(ItemSighting)).all() == []
        assert set(session.scalars(select(User.alarm_seen_at))) == {None}

    def test_it_changes_no_schema_and_its_downgrade_restores_nothing(
        self, session: DbSession, project: Project, person: User, item: Item
    ) -> None:
        person.alarm_seen_at = SEEN
        session.add(
            ItemSighting(
                member_id=_member(session, project, person).id, item_id=item.id
            )
        )
        session.flush()
        run_revision(session, "0070", "upgrade")

        run_revision(session, "0070", "downgrade")

        context = MigrationContext.configure(session.connection())
        assert compare_metadata(context, app_db.metadata) == []
        assert session.scalars(select(ItemSighting)).all() == []
        assert session.get_one(User, person.id).alarm_seen_at is None
