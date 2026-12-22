"""The handbook's notice a turn opens with, and the line naming a later message's author, as the brief names the first (design 3 §5.3; DB decision 61, assertion 251)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.paths import tree_path
from app.models import Environment, Item, Project, Turn, User
from app.models.reference import RecordKind, SessionState, TurnCause, VersionCause
from app.services.chat_service import (
    HANDBOOK_CHANGED_TOTAL,
    STORE_NOTIFICATION,
    ChatService,
)
from app.services.container import ServiceContainer
from app.services.relay_service import STOPPED_UNSENT, RelayService
from app.services.session_record_service import SessionRecordService
from app.services.session_start_service import SessionStartService
from app.services.supervisor import LoopHandle
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.chat_service.support import (
    _badge,
    _before_the_chat,
    _idle_chat,
    _send,
    _sends,
    _Sent,
)
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.supervisor import metric_value

pytestmark = pytest.mark.usefixtures("store")


class TestHandbookNotice:
    def test_a_turn_after_the_handbook_changed_opens_with_the_notice(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        counted = metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id))

        turn = _send(chats, opened, person, "Two")

        assert (turn.session_id, turn.message, turn.words) == (
            run.id,
            f"{STORE_NOTIFICATION}\n\nTwo",
            "Two",
        )
        assert STORE_NOTIFICATION == (
            "<store_notification>\n"
            "The handbook (handbook.md) changed since your last turn.\n"
            "</store_notification>"
        )
        assert fake.sent == [turn.message]
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]
        assert metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id)) == (
            counted + 1
        )

    def test_a_handbook_unchanged_since_the_chats_last_turn_brings_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        container.document_service().bear_handbook(opened, "# Handbook\n")
        _idle_chat(services, chats, session, fake, opened, person)
        counted = metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id))

        turn = _send(chats, opened, person, "Two")

        assert turn.message == "Two"
        assert metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id)) == counted

    def test_the_notice_comes_once_per_change(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        handbook = container.document_service().bear_handbook(opened, "# Handbook\n")
        assert _send(chats, opened, person, "Two").message.startswith(
            STORE_NOTIFICATION
        )
        clear_after_commit_callbacks()
        assert run.controller_session is not None
        fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()

        assert _send(chats, opened, person, "Three").message == "Three"
        clear_after_commit_callbacks()
        fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()
        container.document_service().publish(handbook, "# Handbook\n\n- Salt last.\n")
        assert _send(chats, opened, person, "Four").message == (
            f"{STORE_NOTIFICATION}\n\nFour"
        )

    def test_the_chats_own_handbook_edits_bring_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        """Slice 025: the chat's own saves are credited to it, so its turn's
        Versions are its Session's."""
        documents = container.document_service()
        handbook = documents.bear_handbook(opened, "# Handbook\n")
        run = _idle_chat(services, chats, session, fake, opened, person)
        documents.publish(handbook, "# Handbook\n\n- Salt last.\n")
        documents.cut_version(handbook, VersionCause.TURN, run.id)
        counted = metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id))

        turn = _send(chats, opened, person, "Two")

        assert turn.message == "Two"
        assert metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id)) == counted

    def test_the_chats_own_save_after_its_turn_ended_brings_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        """Its save that lands once its turn ended cuts its own Version at
        once (P-103's ruling): no change of anyone else's."""
        handbook = container.document_service().bear_handbook(opened, "# Handbook\n")
        run = _idle_chat(services, chats, session, fake, opened, person)
        container.ingest_service().ingest(
            tree_path(opened, handbook.path),
            b"# Handbook\n\n- Salt last.\n",
            None,
            session.get_one(Environment, STORE_ENVIRONMENT_ID),
            run,
        )
        counted = metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id))

        turn = _send(chats, opened, person, "Two")

        assert handbook.writing_session_id is None
        assert turn.message == "Two"
        assert metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id)) == counted

    @pytest.mark.parametrize("writer", ["a job", "nobody", "unversioned"])
    def test_a_handbook_edit_not_the_chats_own_brings_the_notice(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        writer: str,
    ) -> None:
        """A job's Version, one of no Session, or a publication not yet cut
        into a Version, each beside the chat's own since its last turn."""
        documents = container.document_service()
        handbook = documents.bear_handbook(opened, "# Handbook\n")
        run = _idle_chat(services, chats, session, fake, opened, person)
        job = models.Session(
            project_id=opened.id,
            environment_id=STORE_ENVIRONMENT_ID,
            kind_code="job",
            cwd="/work/PilotProjects",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(job)
        session.flush()
        documents.publish(handbook, "# Handbook\n\n- Salt last.\n")
        documents.cut_version(handbook, VersionCause.TURN, run.id)
        documents.publish(handbook, "# Handbook\n\n- Salt last.\n- Pepper too.\n")
        if writer != "unversioned":
            documents.cut_version(
                handbook, VersionCause.TURN, job.id if writer == "a job" else None
            )

        turn = _send(chats, opened, person, "Two")

        assert turn.message == f"{STORE_NOTIFICATION}\n\nTwo"

    def test_a_send_that_failed_counts_no_notice(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        _idle_chat(services, chats, session, fake, opened, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        counted = metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id))
        fake.unreachable(STORE_ENVIRONMENT_ID)

        turn = _send(chats, opened, person, "Two")

        assert turn.error is not None
        assert turn.message == f"{STORE_NOTIFICATION}\n\nTwo"
        assert metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id)) == counted

    def test_a_retry_after_a_failed_send_carries_the_notice_again(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        """A Turn whose send failed never reached the brain, nor its notice."""
        _idle_chat(services, chats, session, fake, opened, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        fake.unreachable(STORE_ENVIRONMENT_ID)
        assert _send(chats, opened, person, "Two").error is not None
        fake.unreachable(STORE_ENVIRONMENT_ID, on=False)
        counted = metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id))

        retried = _send(chats, opened, person, "Two")

        assert retried.error is None
        assert retried.message == f"{STORE_NOTIFICATION}\n\nTwo"
        assert metric_value(HANDBOOK_CHANGED_TOTAL, project=str(opened.id)) == (
            counted + 1
        )

    def test_a_turn_stopped_before_its_send_carried_no_notice(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
    ) -> None:
        """A Turn a Stop ended before it was sent never reached the brain, so a
        handbook published before it is still news to the next."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        _stopped_unsent(container, session, run, person, "Two")

        turn = _send(chats, opened, person, "Three")

        assert turn.message == f"{STORE_NOTIFICATION}\n\nThree"


def _turn_ended(
    services: tuple[SessionStartService, RelayService],
    fake: _Sent,
    run: models.Session,
) -> None:
    """The chat's turn in flight ended, as its relay ends it."""
    assert run.controller_session is not None
    fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "success", "Done.")
    services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
    clear_after_commit_callbacks()


def _stopped_unsent(
    container: ServiceContainer,
    db: DbSession,
    run: models.Session,
    author: User,
    words: str,
) -> None:
    """A Turn of `author`'s after the chat's last, ended by a Stop before it
    was sent, its `stopped-unsent` record its last, as `_stop` ends a held or
    starting Session's Turn."""
    now = datetime.now(UTC)
    seq = db.scalars(
        select(Turn.seq).where(Turn.session_id == run.id).order_by(Turn.seq.desc())
    ).first()
    assert seq is not None
    turn = Turn(
        session_id=run.id,
        seq=seq + 1,
        author_user_id=author.id,
        message=words,
        words=words,
        started_at=now,
        ended_at=now,
        cause_code=TurnCause.PERSON,
    )
    db.add(turn)
    db.flush()
    SessionRecordService(
        db,
        container.session_stream_service(),
        container.session_uses(),
    ).append(
        run.id, RecordKind.SERVER, payload={"type": STOPPED_UNSENT}, turn_id=turn.id
    )
    db.flush()


class TestNamedMessage:
    """A person's message after another person's names its author, as the
    brief names the first (design 3 §5.3; DB decision 61, assertion 251)."""

    def test_a_message_after_another_persons_names_its_author_before_its_words(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)

        turn = _send(chats, opened, bea, "Two")

        assert (turn.message, turn.words, turn.author_user_id) == (
            "The message, from bea (member):\nTwo",
            "Two",
            bea.id,
        )
        assert fake.sent == [turn.message]
        assert _sends(session, run.id) == [(1, "One"), (2, "Two")]

    def test_each_change_of_author_is_named_and_a_repeat_is_not(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        run = _idle_chat(services, chats, session, fake, opened, person)
        _send(chats, opened, bea, "Two")
        clear_after_commit_callbacks()
        _turn_ended(services, fake, run)

        named = _send(chats, opened, person, "Three")
        clear_after_commit_callbacks()
        _turn_ended(services, fake, run)
        repeated = _send(chats, opened, person, "Four")

        assert (named.message, repeated.message) == (
            "The message, from ada (not a member):\nThree",
            "Four",
        )

    def test_a_server_turn_between_names_no_one(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        """The previous Turn with an author is the one compared: the server's
        own, a follow-up or a "continue", has none."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        _send(chats, opened, bea, "Two")
        clear_after_commit_callbacks()
        _turn_ended(services, fake, run)
        now = datetime.now(UTC)
        session.add(
            Turn(
                session_id=run.id,
                seq=3,
                message="continue",
                started_at=now,
                ended_at=now,
                cause_code=TurnCause.CARRY_ON,
            )
        )
        session.flush()

        turn = _send(chats, opened, bea, "Three")

        assert (turn.seq, turn.message) == (4, "Three")

    def test_a_retry_after_a_failed_send_is_named_again(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        """A Turn whose send failed never reached the brain, so its naming
        line names no one: the retry names its author again."""
        _idle_chat(services, chats, session, fake, opened, person)
        fake.unreachable(STORE_ENVIRONMENT_ID)
        failed = _send(chats, opened, bea, "Approve the red badge")
        assert failed.error is not None
        fake.unreachable(STORE_ENVIRONMENT_ID, on=False)

        retried = _send(chats, opened, bea, "Approve the red badge")

        assert retried.error is None
        assert retried.message == (
            "The message, from bea (member):\nApprove the red badge"
        )

    def test_a_turn_stopped_before_its_send_names_no_one(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        """A Turn a Stop ended before it was sent never reached the brain: the
        Turn compared is the one before it."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        _stopped_unsent(container, session, run, bea, "Approve the red badge")

        assert _send(chats, opened, person, "Two").message == "Two"

    def test_a_turn_that_failed_after_its_send_went_out_is_not_named_again(
        self,
        session: DbSession,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        """A Turn that failed in the brain reached it, naming line and all."""
        run = _idle_chat(services, chats, session, fake, opened, person)
        _send(chats, opened, bea, "Two")
        clear_after_commit_callbacks()
        assert run.controller_session is not None
        fake.finish(STORE_ENVIRONMENT_ID, run.controller_session, "error", "Broke.")
        services[1].relay(run.id, LoopHandle(f"relay:{run.id}"))
        clear_after_commit_callbacks()
        assert session.scalars(
            select(Turn.error).where(Turn.session_id == run.id, Turn.seq == 2)
        ).one()

        assert _send(chats, opened, bea, "Three").message == "Three"

    def test_the_handbooks_notice_goes_before_the_naming_line(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
    ) -> None:
        _idle_chat(services, chats, session, fake, opened, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")

        turn = _send(chats, opened, bea, "Two")

        assert (turn.message, turn.words) == (
            f"{STORE_NOTIFICATION}\n\nThe message, from bea (member):\nTwo",
            "Two",
        )

    def test_a_quote_goes_after_the_handbooks_notice_before_the_naming_line(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        services: tuple[SessionStartService, RelayService],
        fake: _Sent,
        opened: Project,
        person: User,
        bea: User,
        item: Item,
    ) -> None:
        """The naming line heads the words, which the message ends with."""
        _before_the_chat(session, item)
        _idle_chat(services, chats, session, fake, opened, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        words = f'<quoted_item id="{item.id}">Badge</quoted_item id="{item.id}"> Blue.'

        turn = _send(chats, opened, bea, words)

        assert (turn.message, turn.words) == (
            f"{STORE_NOTIFICATION}\n\n{_badge(item)}\n\n"
            f"The message, from bea (member):\n{words}",
            words,
        )
