"""Revision 0062's downgrade: Turn Cause without `create_refusal`, the check
comparing a Turn's cause to `person` standing on the rebuilt type. Its upgrade
adds the enum's value in a transaction of its own, which no test's
transaction holds."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app import models
from app.models import Turn
from app.models.reference import TurnCause
from tests.support.revisions import run_revision


def _downgrade(db: Session) -> None:
    run_revision(db, "0062", "downgrade")


def _labels(db: Session) -> list[str]:
    return list(
        db.scalars(
            text(
                "SELECT e.enumlabel FROM pg_type t JOIN pg_enum e"
                " ON e.enumtypid = t.oid WHERE t.typname = 'turn_cause'"
                " ORDER BY e.enumsortorder"
            )
        )
    )


def _turn(db: Session, run: models.Session, cause: TurnCause) -> None:
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            message="Cannot create Camp because the draft names no slug",
            started_at=datetime.now(UTC),
            cause_code=cause,
        )
    )
    db.flush()


class TestTheDowngrade:
    def test_the_causes_are_without_the_refusal(self, session: Session) -> None:
        _downgrade(session)

        assert _labels(session) == [
            "brief",
            "person",
            "continuation",
            "clarification",
            "resume",
            "nudge",
            "follow_up",
            "carry_on",
            "wait_run",
        ]

    def test_a_turns_other_cause_is_kept(
        self, session: Session, project_session: models.Session
    ) -> None:
        _turn(session, project_session, TurnCause.FOLLOW_UP)

        _downgrade(session)

        assert session.scalars(text("SELECT cause_code::text FROM turns")).all() == [
            "follow_up"
        ]

    def test_a_refusals_turn_fails_the_cast(
        self, session: Session, project_session: models.Session
    ) -> None:
        _turn(session, project_session, TurnCause.CREATE_REFUSAL)

        with pytest.raises(DBAPIError, match="invalid input value for enum"):
            _downgrade(session)

    def test_a_turn_with_no_author_is_still_refused_a_persons_cause(
        self, session: Session, project_session: models.Session
    ) -> None:
        _downgrade(session)

        with pytest.raises(IntegrityError, match="ck_turns_cause"):
            session.execute(
                text(
                    "INSERT INTO turns (session_id, seq, message, started_at,"
                    " cause_code) VALUES (:session, 1, 'Hi', now(), 'person')"
                ),
                {"session": project_session.id},
            )
