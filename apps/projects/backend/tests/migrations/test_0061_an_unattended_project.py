"""Revision 0061's downgrade: Transition Kind without `unattended_on` and
`unattended_off`, and no `projects.unattended`. Its upgrade adds the enum's
values in a transaction of its own, which no test's transaction holds."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import Project, ProjectTransition, User
from app.models.reference import TransitionKind
from tests.support.revisions import run_revision


def _downgrade(db: Session) -> None:
    run_revision(db, "0061", "downgrade")


def _labels(db: Session) -> list[str]:
    return list(
        db.scalars(
            text(
                "SELECT e.enumlabel FROM pg_type t JOIN pg_enum e"
                " ON e.enumtypid = t.oid WHERE t.typname = 'transition_kind'"
                " ORDER BY e.enumsortorder"
            )
        )
    )


class TestTheDowngrade:
    def test_the_kinds_are_without_the_unattended_two(self, session: Session) -> None:
        _downgrade(session)

        assert _labels(session) == [
            "opened",
            "finished",
            "reopened",
            "archived",
            "brought_back",
            "autopilot_on",
            "autopilot_off",
            "paused",
            "resumed",
            "adopted",
        ]

    def test_the_column_it_added_is_gone(self, session: Session) -> None:
        _downgrade(session)

        columns = session.scalars(
            text(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_name = 'projects' AND column_name = 'unattended'"
            )
        ).all()
        assert columns == []

    def test_a_projects_other_transitions_keep_their_kinds(
        self, session: Session, person: User, project: Project
    ) -> None:
        session.add(
            ProjectTransition(
                project_id=project.id,
                kind_code=TransitionKind.AUTOPILOT_ON,
                at=datetime.now(UTC),
                by_user_id=person.id,
            )
        )
        session.flush()

        _downgrade(session)

        assert session.scalars(
            text("SELECT kind_code::text FROM project_transitions")
        ).all() == ["autopilot_on"]

    def test_an_unattended_transitions_row_fails_the_cast(
        self, session: Session, person: User, project: Project
    ) -> None:
        session.add(
            ProjectTransition(
                project_id=project.id,
                kind_code=TransitionKind.UNATTENDED_ON,
                at=datetime.now(UTC),
                by_user_id=person.id,
            )
        )
        session.flush()

        with pytest.raises(DBAPIError, match="invalid input value for enum"):
            _downgrade(session)
