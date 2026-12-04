"""Revision 0063: Session Kind `conversation` on the timeline (DB decision
87), and off it again on its downgrade."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.reference import SessionKind
from tests.support.revisions import run_revision


def _on_timeline(db: Session) -> bool | None:
    return db.scalar(
        select(SessionKind.on_timeline).where(SessionKind.code == "conversation")
    )


class TestTheRevision:
    def test_its_downgrade_takes_the_conversation_off_the_timeline(
        self, session: Session
    ) -> None:
        run_revision(session, "0063", "downgrade")

        assert _on_timeline(session) is False

    def test_its_upgrade_puts_it_back_on(self, session: Session) -> None:
        run_revision(session, "0063", "downgrade")

        run_revision(session, "0063", "upgrade")

        assert _on_timeline(session) is True
