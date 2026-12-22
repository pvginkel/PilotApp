"""Archive on the archive question, a project's membership (F127), and two changes of one project's standing that never interleave."""

import uuid
from datetime import UTC, datetime

import pytest
from flask import Flask
from psycopg.errors import LockNotAvailable
from sqlalchemy import func, select
from sqlalchemy import text as sql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.extensions import db
from app.models import Block, Environment, Item, Project, ProjectMember, User
from app.models.reference import ProjectState, TransitionKind, UserKind
from app.services.container import ServiceContainer
from app.services.project_draft import ARCHIVED_REFUSAL
from app.services.timeline_status import Badge
from tests.services.project.support import (
    ADA,
    NEWCOMER,
    _adopted,
    _ben,
    _make,
    _memberships,
    _questions,
    _standing,
)

pytestmark = pytest.mark.usefixtures("store")


def _answer(session: DbSession, question: Item) -> Block:
    return session.scalars(select(Block).where(Block.document_id == question.id)).one()


@pytest.mark.usefixtures("person")
class TestArchiveQuestion:
    """After any finish, one question of the server's, "Archive the
    project?", the finished project's one open item: Archive archives the
    project, Keep keeps it finished; the menu's Archive and Reopen close it
    while it is open (F5.6; DB 263 to 265)."""

    def test_finish_puts_it_after_closing_the_open_items(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(
            container, name="Camp", open_items=2, environment_id=environment.id
        )
        service = container.project_service()
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()

        service.transition(ADA, made.id, TransitionKind.FINISHED)

        (question,) = _questions(session, made)
        last = session.scalars(
            select(func.max(Item.seq)).where(Item.project_id == made.id)
        ).one()
        assert (question.seq, question.title, question.done_at) == (
            last,
            "Archive the project?",
            None,
        )
        assert (question.created_by_user_id, question.created_by_session_id) == (
            pilot.id,
            None,
        )
        open_items = session.scalars(
            select(Item.id).where(
                Item.project_id == made.id,
                Item.done_at.is_(None),
                Item.kind_code != "opening",
            )
        ).all()
        assert open_items == [question.id]
        assert service.head(ADA, made.id).open_items == 1

    def test_pilots_finish_puts_it_too(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp")
        pilot = session.scalars(select(User).where(User.handle == "agent")).one()

        container.project_service().transition_as(
            pilot, made.id, TransitionKind.FINISHED
        )

        (question,) = _questions(session, made)
        assert (question.done_at, question.created_by_user_id) == (None, pilot.id)

    def test_the_badge_counts_it_for_the_members(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp")
        service = container.project_service()

        service.transition(ADA, made.id, TransitionKind.FINISHED)

        (tab,) = service.tabs(ADA, archived=False)
        assert tab.badge == Badge(1, False, 0)

    def test_reopen_closes_it_as_its_keep_by_the_caller_with_no_undo(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp")
        service = container.project_service()
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        (question,) = _questions(session, made)

        service.transition(ADA, made.id, TransitionKind.REOPENED)

        assert (question.done_cause_code, question.done_by_user_id) == (
            "answered",
            person.id,
        )
        assert _answer(session, question).answer == "Keep"
        assert _standing(made) == (ProjectState.OPEN, False, False)
        assert container.record_service().offers_undo(question) is False

    def test_the_menus_archive_closes_it_as_its_archive_by_the_caller(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp")
        service = container.project_service()
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        (question,) = _questions(session, made)

        service.transition(ADA, made.id, TransitionKind.ARCHIVED)

        assert (question.done_cause_code, question.done_by_user_id) == (
            "answered",
            person.id,
        )
        assert _answer(session, question).answer == "Archive"
        assert _standing(made) == (ProjectState.FINISHED, True, False)

    def test_bring_back_puts_none_and_a_second_finish_another(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp")
        service = container.project_service()
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        service.transition(ADA, made.id, TransitionKind.ARCHIVED)

        service.transition(ADA, made.id, TransitionKind.BROUGHT_BACK)

        (archived,) = _questions(session, made)
        assert archived.done_at is not None
        service.transition(ADA, made.id, TransitionKind.REOPENED)
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        first, second = _questions(session, made)
        assert (first.id, first.done_cause_code) == (archived.id, "answered")
        assert second.done_at is None

    @pytest.mark.parametrize("state", ["draft", "open", "finished"])
    def test_an_archive_without_a_finish_puts_none(
        self, container: ServiceContainer, session: DbSession, state: str
    ) -> None:
        made = _make(container, name="Camp", state=state)

        container.project_service().transition(ADA, made.id, TransitionKind.ARCHIVED)

        assert _questions(session, made) == []
        assert made.archived is True


@pytest.mark.usefixtures("person")
class TestJoin:
    @pytest.mark.parametrize("state", ["draft", "open", "finished"])
    def test_joining_opens_a_membership_now(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        state: str,
    ) -> None:
        _ben(container)
        made = _make(container, name="Camp", state=state, members=["ben"])
        started = datetime.now(UTC)

        container.project_service().join(ADA, made.id)

        (membership,) = _memberships(session, made, person)
        assert membership.left_at is None
        assert started <= membership.joined_at <= datetime.now(UTC)
        assert container.project_service().head(ADA, made.id).member is True

    def test_a_rejoin_is_a_new_row(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp")
        service = container.project_service()
        service.leave(ADA, made.id)

        service.join(ADA, made.id)

        first, again = _memberships(session, made, person)
        assert first.left_at is not None
        assert again.left_at is None
        assert again.joined_at >= first.left_at

    def test_a_member_cannot_join_again(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp")

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().join(ADA, made.id)

        assert refused.value.message == (
            "Cannot join Camp because you are a member already"
        )
        assert len(_memberships(session, made, person)) == 1

    def test_an_archived_project_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        _ben(container)
        made = _make(container, name="Camp", members=["ben"], archived=True)

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().join(ADA, made.id)

        assert refused.value.cause == ARCHIVED_REFUSAL
        assert _memberships(session, made, person) == []

    def test_an_adopted_project_takes_no_member(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        service_user: User,
    ) -> None:
        """DB 584."""
        adopted = _adopted(container)

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().join(ADA, adopted.id)

        assert refused.value.message == (
            "Cannot join The first menus because it is adopted, and an adopted"
            " project stays as it was born"
        )
        assert _memberships(session, adopted, person) == []

    def test_a_caller_without_a_handle_is_refused(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp")
        before = session.scalars(
            select(ProjectMember.id).where(ProjectMember.project_id == made.id)
        ).all()

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().join(NEWCOMER, made.id)

        assert refused.value.message == (
            "Cannot join Camp because you have not chosen your handle yet"
        )
        assert (
            session.scalars(
                select(ProjectMember.id).where(ProjectMember.project_id == made.id)
            ).all()
            == before
        )

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException):
            container.project_service().join(ADA, unknown)

    def test_membership_moves_the_projects_head_and_no_timeline(
        self, container: ServiceContainer, engine_events: list[EngineEvent]
    ) -> None:
        made = _make(container, name="Camp")
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().leave(ADA, made.id)
        with scoped_session(container):
            container.project_service().join(ADA, made.id)

        # Other browsers read the head's members again; the timeline's file
        # did not move.
        assert engine_events == [ProjectChanged(made.id)] * 2


@pytest.mark.usefixtures("person")
class TestLeave:
    @pytest.mark.parametrize("state", ["draft", "open", "finished"])
    def test_leaving_closes_the_membership_now(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        state: str,
    ) -> None:
        made = _make(container, name="Camp", state=state)
        started = datetime.now(UTC)

        container.project_service().leave(ADA, made.id)

        (membership,) = _memberships(session, made, person)
        assert membership.left_at is not None
        assert started <= membership.left_at <= datetime.now(UTC)
        head = container.project_service().head(ADA, made.id)
        assert (head.member, head.members) == (False, ())

    def test_a_person_who_is_no_member_cannot_leave(
        self, container: ServiceContainer
    ) -> None:
        _ben(container)
        made = _make(container, name="Camp", members=["ben"])

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().leave(ADA, made.id)

        assert refused.value.message == "Cannot leave Camp because you are no member"

    def test_an_archived_project_is_refused(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp", archived=True)

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().leave(ADA, made.id)

        assert refused.value.cause == ARCHIVED_REFUSAL
        (membership,) = _memberships(session, made, person)
        assert membership.left_at is None

    def test_a_caller_without_a_handle_is_refused(
        self, container: ServiceContainer
    ) -> None:
        made = _make(container, name="Camp")

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().leave(NEWCOMER, made.id)

        assert refused.value.message == (
            "Cannot leave Camp because you have not chosen your handle yet"
        )

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException):
            container.project_service().leave(ADA, unknown)


class TestStandingRowLock:
    """Two changes of one project's standing never interleave."""

    def test_a_change_waits_for_the_projects_row(self, committed_app: Flask) -> None:
        container = committed_app.container
        with scoped_session(container) as session:
            session.add(
                User(
                    kind_code=UserKind.PERSON,
                    subject=ADA.subject,
                    handle="ada",
                    name="Ada Example",
                    avatar_slot=1,
                )
            )
            session.flush()
            project_id = _make(container, name="Camp").id
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR NO KEY UPDATE"),
                {"id": project_id},
            )
            with (
                pytest.raises(OperationalError) as raised,
                scoped_session(container) as session,
            ):
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.project_service().transition(
                    ADA, project_id, TransitionKind.FINISHED
                )
            holder.rollback()

        assert isinstance(raised.value.orig, LockNotAvailable)
        with scoped_session(container) as session:
            assert session.get_one(Project, project_id).state_code is ProjectState.OPEN

    @pytest.mark.parametrize(
        ("before", "kind", "done_cause"),
        [
            ([], TransitionKind.FINISHED, None),
            ([TransitionKind.FINISHED], TransitionKind.ARCHIVED, "answered"),
            ([TransitionKind.FINISHED], TransitionKind.REOPENED, "answered"),
        ],
    )
    def test_the_archive_questions_birth_and_close_keep_the_row_shared(
        self,
        committed_app: Flask,
        before: list[TransitionKind],
        kind: TransitionKind,
        done_cause: str | None,
    ) -> None:
        """Finish bears the question and Archive and Reopen close it while
        they hold the project's sessions, so none upgrades its shared hold on
        the row: a key-share holder, as an insert naming the project is,
        keeps none waiting."""
        container = committed_app.container
        with scoped_session(container) as session:
            session.add(
                User(
                    kind_code=UserKind.PERSON,
                    subject=ADA.subject,
                    handle="ada",
                    name="Ada Example",
                    avatar_slot=1,
                )
            )
            session.flush()
            project_id = _make(container, name="Camp").id
        for earlier in before:
            with scoped_session(container):
                container.project_service().transition(ADA, project_id, earlier)
        with committed_app.app_context():
            engine = db.engine

        with engine.connect() as holder:
            holder.execute(
                sql("SELECT id FROM projects WHERE id = :id FOR KEY SHARE"),
                {"id": project_id},
            )
            with scoped_session(container) as session:
                session.execute(sql("SET LOCAL lock_timeout = '200ms'"))
                container.project_service().transition(ADA, project_id, kind)
            holder.rollback()

        with scoped_session(container) as session:
            (question,) = _questions(session, session.get_one(Project, project_id))
            assert question.done_cause_code == done_cause
