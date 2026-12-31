"""Every commit that changes what the leases are worked out from is noticed, and no
other."""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from flask import Flask
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.database import scoped_savepoint, scoped_session
from app.models import Item, Project, StandaloneChat, StoreUpdate, User
from app.models import Session as AgentSession
from app.models.reference import HoldKind, ProjectState, SessionState, StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.lease_changes import READ, notice_changes
from app.services.leases_ahead import take_off
from tests.support.environments import (
    environment_copy,
    held_for,
    invented_project,
    registered_document,
)
from tests.support.leases import KEPT_RUNNING, Record


def _run(db: Session) -> AgentSession:
    return db.query(AgentSession).filter_by(kind_code="work").one()


def _stop(db: Session) -> None:
    _run(db).state_code = SessionState.STOPPED


def _owe_a_nudge(db: Session) -> None:
    _run(db).nudge_owed_at = datetime.now(UTC)


def _leave(db: Session) -> None:
    _run(db).environment_id = None


def _rename(db: Session) -> None:
    db.get_one(Item, _run(db).id).title = "Renaming the badge"


def _name_the_project(db: Session) -> None:
    project = db.query(Project).one()
    project.slug, project.state_code = "garden", ProjectState.OPEN


def _title_the_chat(db: Session) -> None:
    db.query(StandaloneChat).one().title = "Why it is slow"


def _rebind_by_a_statement(db: Session) -> None:
    db.execute(update(StandaloneChat).values(environment_id="chat"))


def _lose_an_environment(db: Session) -> None:
    copy = environment_copy(db, "chat")
    assert copy is not None
    copy.last_state = "gone"


def _make_a_store(db: Session) -> None:
    db.add(
        StoreUpdate(
            act_code=StoreUpdateAct.CREATE,
            environment_id="badge",
            made_at=datetime.now(UTC),
        )
    )


def _write_a_line(db: Session) -> None:
    _run(db).current_line = {"text": "Reading"}


def _set_it_as_it_is(db: Session) -> None:
    run = _run(db)
    run.state_code = SessionState(run.state_code)


def _see_a_person(db: Session) -> None:
    db.query(User).filter_by(handle="ada").one().last_seen_at = datetime.now(UTC)


def _read(db: Session) -> None:
    db.query(Item).all()


class TestNoticeChanges:
    @pytest.fixture
    def container(self, committed_app: Flask) -> ServiceContainer:
        container: ServiceContainer = committed_app.container
        with scoped_session(container) as db:
            record = Record(db, container, invented_project(db))
            record.work("badge", SessionState.RUNNING, KEPT_RUNNING)
            record.chat("chat", SessionState.RUNNING, KEPT_RUNNING)
        return container

    @pytest.fixture
    def noticed(self, container: ServiceContainer) -> list[bool]:
        """Something for each commit that was noticed."""
        commits: list[bool] = []
        notice_changes(container.session_maker(), lambda: commits.append(True))
        return commits

    @pytest.mark.parametrize(
        "change",
        [
            _stop,
            _owe_a_nudge,
            _leave,
            _rename,
            _name_the_project,
            _title_the_chat,
            _rebind_by_a_statement,
            _lose_an_environment,
            _make_a_store,
        ],
    )
    def test_a_change_of_what_is_read(
        self,
        container: ServiceContainer,
        noticed: list[bool],
        change: Callable[[Session], None],
    ) -> None:
        with scoped_session(container) as db:
            change(db)
            db.flush()
            assert noticed == []

        assert noticed == [True]

    def test_a_hold_and_its_end_and_a_document_and_its_close(
        self, container: ServiceContainer, noticed: list[bool]
    ) -> None:
        with scoped_session(container) as db:
            held_for(db, _run(db), HoldKind.PAUSE)
        assert len(noticed) == 1
        with scoped_session(container) as db:
            held_for(db, _run(db), None)
        assert len(noticed) == 2
        with scoped_session(container) as db:
            project = db.query(Project).one()
            document = registered_document(
                db, container, project, _run(db), "awaiting"
            ).id
        assert len(noticed) == 3
        with scoped_session(container) as db:
            Record(db, container, project).close(db.get_one(Item, document))
        assert len(noticed) == 4

    @pytest.mark.parametrize(
        "change", [_write_a_line, _set_it_as_it_is, _see_a_person, _read]
    )
    def test_nothing_else(
        self,
        container: ServiceContainer,
        noticed: list[bool],
        change: Callable[[Session], None],
    ) -> None:
        with scoped_session(container) as db:
            change(db)

        assert noticed == []

    def test_no_step_and_no_mark(
        self, container: ServiceContainer, noticed: list[bool]
    ) -> None:
        """A step sends its own list, and a refused message's mark is taken off by one
        who asks."""
        lines = container.lease_registrations()
        assert len(lines.bring_in_line().leases) == 2
        with scoped_session(container) as db:
            chat_id = db.query(StandaloneChat).one().id
            lines.step(db, ahead_for=chat_id)
        with scoped_session(container) as db:
            assert take_off(db, chat_id)

        assert noticed == []

    def test_a_change_that_is_rolled_back_is_none(
        self, container: ServiceContainer, noticed: list[bool]
    ) -> None:
        with container.session_maker()() as db:
            _stop(db)
            db.flush()
            db.rollback()
            _write_a_line(db)
            db.commit()

        assert noticed == []

    def test_one_in_a_savepoint_is_noticed_behind_the_whole_transaction(
        self, container: ServiceContainer, noticed: list[bool]
    ) -> None:
        with scoped_session(container) as db:
            with scoped_savepoint(db):
                _stop(db)
            assert noticed == []

        assert noticed == [True]


def test_it_goes_by_the_columns_that_the_leases_are_worked_out_from() -> None:
    read = {table.name: columns for table, columns in READ.items()}

    assert read.keys() == {
        "documents",
        "environments",
        "holds",
        "items",
        "projects",
        "sessions",
        "standalone_chat_runs",
        "standalone_chats",
        "store_updates",
        "work",
    }
    assert read["environments"] == {"id", "last_state"}
    assert {"state_code", "nudge_owed_at", "environment_id"} <= read["sessions"]
    assert "current_line" not in read["sessions"]
