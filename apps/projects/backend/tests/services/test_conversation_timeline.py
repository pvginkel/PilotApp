"""A project's conversations as its timeline draws them: each placed among
the items where it opened, never moving, titled from its caller's messages by
Claude Code's session-title rule as KubeCoder copies it, with whether Pilot
answers in it (F150.24; DB decision 87, assertion 641)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Environment, Item, Project, Turn, User
from app.models.reference import CloseCause, ProjectState, SessionState, TurnCause
from app.schemas.links import EnvironmentNameSchema
from app.schemas.timeline import TimelineConversationSchema
from app.services.conversation_timeline import TITLE_MAX, on_timeline, title
from tests.support.chats import close_conversation, open_chat, open_conversation
from tests.support.environments import add_environment

NINE = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)


def _at(minutes: int) -> datetime:
    return NINE + timedelta(minutes=minutes)


@pytest.fixture
def opened(session: DbSession, project: Project) -> Project:
    project.state_code = ProjectState.OPEN
    project.slug, project.name = "soup-club", "Soup club"
    session.flush()
    return project


@pytest.fixture
def recipebox(session: DbSession) -> Environment:
    """The environment the caller calls from."""
    caller = add_environment(session, "example-recipebox-1a2b3c", "RecipeBox-2")
    session.add(caller)
    session.flush()
    return caller


@pytest.fixture
def worker(session: DbSession, opened: Project) -> models.Session:
    """The session the project's items are born of."""
    run = models.Session(
        project_id=opened.id,
        kind_code="work",
        cwd="/work/SoupClub",
        token_hash=uuid.uuid4().hex * 2,
        state_code=SessionState.IDLE,
    )
    session.add(run)
    session.flush()
    return run


def _item(
    db: DbSession, project: Project, run: models.Session, seq: int, born: datetime
) -> Item:
    item = Item(
        project_id=project.id,
        seq=seq,
        kind_code="notice",
        title=f"Notice {seq}",
        created_by_session_id=run.id,
        created_at=born,
    )
    db.add(item)
    db.flush()
    return item


def _next_turn(db: DbSession, run: models.Session) -> int:
    return (
        db.scalar(select(func.max(Turn.seq)).where(Turn.session_id == run.id)) or 0
    ) + 1


def _message(
    db: DbSession,
    run: models.Session,
    author: User,
    words: str,
    *,
    brief: str | None = None,
    error: str | None = None,
) -> Turn:
    """The caller's message, a Turn of theirs ended, `brief` before its words
    where one is given; one whose send failed with `error`."""
    seq = _next_turn(db, run)
    turn = Turn(
        session_id=run.id,
        seq=seq,
        author_user_id=author.id,
        message=words if brief is None else f"{brief}\n\n{words}",
        words=words,
        cause_code=TurnCause.PERSON,
        started_at=datetime.now(UTC),
        ended_at=datetime.now(UTC),
        error=error,
    )
    db.add(turn)
    db.flush()
    return turn


def _server_turn(db: DbSession, run: models.Session, message: str) -> None:
    seq = _next_turn(db, run)
    db.add(
        Turn(
            session_id=run.id,
            seq=seq,
            message=message,
            cause_code=TurnCause.FOLLOW_UP,
            started_at=datetime.now(UTC),
        )
    )
    db.flush()


def _placed(db: DbSession, project: Project) -> list[TimelineConversationSchema]:
    items = db.scalars(
        select(Item).where(Item.project_id == project.id).order_by(Item.seq)
    ).all()
    return on_timeline(db, project.id, items)


def _befores(db: DbSession, project: Project) -> list[uuid.UUID | None]:
    return [each.before for each in _placed(db, project)]


class TestTitle:
    def test_it_is_the_newest_message_that_resolves(self) -> None:
        assert title(["Plan the menu", "Order the leeks"], "RecipeBox-2", None) == (
            "Order the leeks"
        )

    def test_line_breaks_go_to_spaces_and_it_is_trimmed(self) -> None:
        assert title(["  Order the\nleeks\n\n"], "RecipeBox-2", None) == (
            "Order the leeks"
        )

    def test_a_message_of_nothing_but_white_space_is_passed_over(self) -> None:
        assert title(["Order the leeks", " \n "], "RecipeBox-2", None) == (
            "Order the leeks"
        )

    @pytest.mark.parametrize(
        "passed",
        [
            "<command-name>/compact</command-name>",
            "Run <command-name>/compact</command-name> now",
            "<local-command-stdout>Compacted</local-command-stdout>",
            "  <task-notification>\nThe task ended</task-notification>",
            "<system-reminder>Be brief</system-reminder>",
            "[Request interrupted by user]",
            "[Request interrupted by user for tool use]",
        ],
    )
    def test_a_slash_command_a_tag_or_an_interrupt_marker_is_passed_over(
        self, passed: str
    ) -> None:
        assert title(["Order the leeks", passed], "RecipeBox-2", None) == (
            "Order the leeks"
        )

    @pytest.mark.parametrize(
        "resolves",
        [
            "/compact the notes",
            "<B>Order the leeks</B>",
            "a <b>bold</b> ask",
            "[Request interrupted] by the bell",
        ],
    )
    def test_a_message_that_only_looks_like_one_resolves(self, resolves: str) -> None:
        assert title(["Order the leeks", resolves], "RecipeBox-2", None) == resolves

    def test_one_of_two_hundred_code_units_is_whole(self) -> None:
        words = "a" * TITLE_MAX

        assert title([words], "RecipeBox-2", None) == words

    def test_a_longer_one_is_cut_at_two_hundred_and_ends_in_an_ellipsis(self) -> None:
        assert title(["a" * (TITLE_MAX + 1)], "RecipeBox-2", None) == (
            "a" * TITLE_MAX + "…"
        )

    def test_its_cut_is_trimmed_before_the_ellipsis(self) -> None:
        words = "a" * (TITLE_MAX - 1) + " " + "b" * 10

        assert title([words], "RecipeBox-2", None) == "a" * (TITLE_MAX - 1) + "…"

    def test_a_character_beyond_the_basic_plane_counts_two_units(self) -> None:
        words = "😀" * (TITLE_MAX // 2 + 1)

        assert title([words], "RecipeBox-2", None) == "😀" * (TITLE_MAX // 2) + "…"

    def test_one_that_would_straddle_the_cut_is_dropped_whole(self) -> None:
        words = "a" + "😀" * (TITLE_MAX // 2)

        assert title([words], "RecipeBox-2", None) == (
            "a" + "😀" * (TITLE_MAX // 2 - 1) + "…"
        )

    def test_where_none_resolves_it_is_the_first_slash_command(self) -> None:
        assert (
            title(
                [
                    "[Request interrupted by user]",
                    "<command-name></command-name>",
                    "<command-name>/plan</command-name>",
                    "<command-name>/compact</command-name>",
                ],
                "RecipeBox-2",
                "monday",
            )
            == "/plan"
        )

    def test_where_none_resolves_nor_names_a_command_it_is_the_callers(self) -> None:
        passed = ["[Request interrupted by user]", "<task-notification>x"]

        assert title(passed, "RecipeBox-2", "monday") == "RecipeBox-2 · monday"
        assert title(passed, "RecipeBox-2", None) == "RecipeBox-2"


class TestPlace:
    def test_it_stands_before_the_first_item_in_seq_order_born_after_it_opened(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        worker: models.Session,
    ) -> None:
        # The third item's transaction began before the second's and
        # committed after it: its `seq` is later, its birth earlier.
        _item(session, opened, worker, 1, _at(0))
        second = _item(session, opened, worker, 2, _at(20))
        _item(session, opened, worker, 3, _at(10))
        open_conversation(session, opened, recipebox, opened_at=_at(15))

        assert _befores(session, opened) == [second.id]

    def test_an_item_born_in_the_instant_it_opened_stands_above_it(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        worker: models.Session,
    ) -> None:
        _item(session, opened, worker, 1, _at(10))
        later = _item(session, opened, worker, 2, _at(11))
        open_conversation(session, opened, recipebox, opened_at=_at(10))

        assert _befores(session, opened) == [later.id]

    def test_two_before_the_same_item_stand_in_the_order_they_opened(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        worker: models.Session,
    ) -> None:
        _item(session, opened, worker, 1, _at(0))
        next_one = _item(session, opened, worker, 2, _at(30))
        second = open_conversation(session, opened, recipebox, opened_at=_at(20))
        first = open_conversation(session, opened, recipebox, opened_at=_at(10))

        placed = _placed(session, opened)

        assert [(each.id, each.before) for each in placed] == [
            (first.id, next_one.id),
            (second.id, next_one.id),
        ]

    def test_with_none_born_after_it_opened_it_stands_after_the_last(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        worker: models.Session,
    ) -> None:
        _item(session, opened, worker, 1, _at(0))
        _item(session, opened, worker, 2, _at(10))
        open_conversation(session, opened, recipebox, opened_at=_at(20))
        open_conversation(session, opened, recipebox, opened_at=_at(30))

        assert _befores(session, opened) == [None, None]

    def test_an_item_appended_later_never_moves_it(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        worker: models.Session,
    ) -> None:
        _item(session, opened, worker, 1, _at(0))
        next_one = _item(session, opened, worker, 2, _at(20))
        open_conversation(session, opened, recipebox, opened_at=_at(10))
        open_conversation(session, opened, recipebox, opened_at=_at(30))
        before = _befores(session, opened)

        appended = _item(session, opened, worker, 3, _at(40))

        assert before == [next_one.id, None]
        # The last stands where it stood, after the second item: the one
        # appended comes in under it.
        assert _befores(session, opened) == [next_one.id, appended.id]

    def test_a_project_with_no_item_has_it_after_the_last(
        self, session: DbSession, opened: Project, recipebox: Environment
    ) -> None:
        open_conversation(session, opened, recipebox, opened_at=_at(0))

        assert _befores(session, opened) == [None]


class TestOnTimeline:
    def test_it_reads_each_of_the_projects_open_and_closed_in_the_order_they_opened(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
    ) -> None:
        automation = add_environment(session, "example-automation-9f8e7d", "Automation")
        session.add(automation)
        session.flush()
        second = open_conversation(
            session, opened, automation, opened_at=_at(60), opener=service_user
        )
        first = open_conversation(
            session,
            opened,
            recipebox,
            caller_session="monday",
            opened_at=_at(0),
            opener=service_user,
        )
        close_conversation(session, first, _at(5), CloseCause.ENDED)

        assert _placed(session, opened) == [
            TimelineConversationSchema(
                id=first.id,
                before=None,
                opened_at=_at(0),
                title="Hello.",
                environment=EnvironmentNameSchema(id=recipebox.id, name="RecipeBox-2"),
                session="monday",
                answering=False,
                answering_since=None,
                closed_at=_at(5),
                close_cause=CloseCause.ENDED,
            ),
            TimelineConversationSchema(
                id=second.id,
                before=None,
                opened_at=_at(60),
                title="Hello.",
                environment=EnvironmentNameSchema(id=automation.id, name="Automation"),
                session=None,
                answering=False,
                answering_since=None,
                closed_at=None,
                close_cause=None,
            ),
        ]

    def test_another_projects_and_a_chat_are_none_of_them(
        self,
        session: DbSession,
        opened: Project,
        person: User,
        recipebox: Environment,
    ) -> None:
        other = Project(
            created_by_user_id=person.id,
            state_code=ProjectState.OPEN,
            slug="bike-log",
            name="Bike log",
        )
        session.add(other)
        session.flush()
        open_conversation(session, other, recipebox)
        open_chat(session, opened)

        assert _placed(session, opened) == []

    @pytest.mark.parametrize(
        ("state", "answering"),
        [
            (SessionState.HELD, True),
            (SessionState.STARTING, True),
            (SessionState.RUNNING, True),
            (SessionState.IDLE, False),
            (SessionState.STOPPED, False),
            (SessionState.FAILED, False),
            (SessionState.ENDED, False),
        ],
    )
    def test_pilot_answers_in_it_since_its_turn_began_while_a_stop_would_end_it(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        state: SessionState,
        answering: bool,
    ) -> None:
        run = open_conversation(session, opened, recipebox, state=state)
        run.turn_started_at = _at(42)
        session.flush()

        (placed,) = _placed(session, opened)

        assert (placed.answering, placed.answering_since) == (
            (True, _at(42)) if answering else (False, None)
        )

    def test_its_title_reads_the_callers_words_never_pilots_brief_or_turns(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
    ) -> None:
        run = open_conversation(session, opened, recipebox, caller_session="monday")
        _message(
            session,
            run,
            service_user,
            "<command-name>/plan</command-name>",
            brief="You are Pilot, answering a session in RecipeBox-2.",
        )
        _server_turn(session, run, "Carry on where you left off.")

        (placed,) = _placed(session, opened)

        assert placed.title == "/plan"

    def test_its_title_moves_with_each_message_a_failed_sends_included(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
    ) -> None:
        run = open_conversation(session, opened, recipebox)
        _message(session, run, service_user, "Plan the menu", brief="The brief.")
        (first,) = _placed(session, opened)
        _message(session, run, service_user, "Order the leeks")
        (second,) = _placed(session, opened)
        _message(session, run, service_user, "Book the hall", error="Cannot send")
        (third,) = _placed(session, opened)

        assert [first.title, second.title, third.title] == [
            "Plan the menu",
            "Order the leeks",
            "Book the hall",
        ]

    def test_with_no_message_yet_resolving_it_is_titled_by_its_caller(
        self,
        session: DbSession,
        opened: Project,
        recipebox: Environment,
        service_user: User,
    ) -> None:
        run = open_conversation(session, opened, recipebox, caller_session="monday")
        _message(session, run, service_user, "[Request interrupted by user]")

        (placed,) = _placed(session, opened)

        assert placed.title == "RecipeBox-2 · monday"
