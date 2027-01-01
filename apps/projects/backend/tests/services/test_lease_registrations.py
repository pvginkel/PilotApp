"""What needs a lease, by the record, and the step that brings the registrations in line
with it."""

from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.agents.calls import GONE
from app.agents.lease_rules import awaited, free
from app.agents.models import Environment as AgentsEnvironment
from app.database import scoped_session
from app.models import Item, Project, StandaloneChatRun, StoreUpdate
from app.models import Session as AgentSession
from app.models.reference import ProjectState, SessionState, StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.lease_registrations import STEP_LOCK, STORES_REASON
from app.services.leases_ahead import stands_ahead, take_off
from app.services.standalone_chat_use import lock_chat, run_chat
from tests.support.environments import (
    HAND_MADE_STORE,
    chat_run,
    environment_copy,
    environment_row,
    invented_project,
    names_the_store,
    pool_environment,
    store_elsewhere,
    store_environment,
)
from tests.support.leases import (
    KEPT_RUNNING,
    RESERVED,
    WAITING_REPO,
    Record,
    add_the_stores,
    by_reason,
    record_of_every_kind,
    registered,
    send_leases,
)
from tests.support.locks import in_thread, lock_waits
from tests.support.store_updates import hold, lift
from tests.support.supervisor import wait_until

LONG_AGO = datetime(2021, 3, 4, 5, 6, tzinfo=UTC)


@pytest.fixture
def record(session: Session, container: ServiceContainer, project: Project) -> Record:
    return Record(session, container, project)


class TestNeeds:
    def test_each_kind_of_row_has_the_lease_that_it_needs_and_no_other_has_one(
        self, session: Session, container: ServiceContainer, project: Project
    ) -> None:
        record = record_of_every_kind(session, container, project)
        store = add_the_stores(record)

        needs = container.lease_registrations().needs(session)

        assert by_reason(needs) == record.leases | {
            STORES_REASON: (store, KEPT_RUNNING)
        }

    def test_a_work_item_from_the_pool_says_how_its_environment_is_to_be(
        self, session: Session, record: Record
    ) -> None:
        run = record.waiting_work(
            "Renaming the badge", SessionState.STARTING, KEPT_RUNNING
        )
        record.project.slug, record.project.state_code = "garden", ProjectState.OPEN
        item = session.get_one(Item, run.id)
        item.created_at = LONG_AGO
        session.flush()

        [need] = record.container.lease_registrations().needs(session)

        assert (need.work_id, need.standalone_chat_id) == (run.id, None)
        assert (need.repo, need.environment_name) == (WAITING_REPO, "garden")
        assert need.since == LONG_AGO

    def test_one_by_name_says_nothing_of_the_pool(
        self, session: Session, record: Record
    ) -> None:
        record.project.slug, record.project.state_code = "garden", ProjectState.OPEN
        record.work("by name", SessionState.RUNNING, KEPT_RUNNING, by_name=True)

        [need] = record.container.lease_registrations().needs(session)

        assert (need.repo, need.environment_name) == (None, None)

    def test_a_chats_is_for_the_chat_since_its_message(
        self, session: Session, record: Record
    ) -> None:
        run = record.chat("Why it is slow", SessionState.RUNNING, KEPT_RUNNING)
        chat = run_chat(session, run.id)
        chat.last_message_at = LONG_AGO
        session.flush()

        [need] = record.container.lease_registrations().needs(session)

        assert (need.work_id, need.standalone_chat_id) == (None, chat.id)
        assert need.since == LONG_AGO

    def test_the_store_has_its_since_it_was_made(
        self, session: Session, container: ServiceContainer
    ) -> None:
        store = store_environment(session)
        made = session.scalars(select(StoreUpdate)).one()
        made.made_at = LONG_AGO
        session.flush()

        [need] = container.lease_registrations().needs(session)

        assert (need.environment_id, need.since) == (store.id, LONG_AGO)
        assert need.strength is KEPT_RUNNING

    def test_the_store_of_the_setting_keeps_its_lease_once_there_is_another(
        self, session: Session, container: ServiceContainer
    ) -> None:
        store_elsewhere(container, session, "hand-made")
        assert _stores(session, container) == {HAND_MADE_STORE}

        store = store_environment(session)
        assert _stores(session, container) == {HAND_MADE_STORE, store.id}

        store.last_state = GONE
        session.flush()
        assert _stores(session, container) == {HAND_MADE_STORE}

    def test_a_setting_that_names_the_records_store_gives_it_one_lease(
        self, session: Session, container: ServiceContainer
    ) -> None:
        store = store_environment(session)
        names_the_store(container, store.id)

        assert len(container.lease_registrations().needs(session)) == 1

    @pytest.mark.parametrize("by_the_setting", [True, False])
    def test_a_chat_has_none_in_the_store_and_its_own_in_one_that_was(
        self, session: Session, container: ServiceContainer, by_the_setting: bool
    ) -> None:
        store_elsewhere(container, session, "hand-made")
        chat_run(session, SessionState.RUNNING, HAND_MADE_STORE)
        if not by_the_setting:
            store_environment(session)

        needs = container.lease_registrations().needs(session)

        assert len([need for need in needs if need.standalone_chat_id]) == (
            0 if by_the_setting else 1
        )


def _stores(session: Session, container: ServiceContainer) -> set[str | None]:
    return {
        need.environment_id
        for need in container.lease_registrations().needs(session)
        if need.reason == STORES_REASON
    }


class TestWhatFollowsAtAgents:
    """What the needs of the whole record come to, once Agents has their leases."""

    def test_what_needs_nothing_alone_is_free(
        self, session: Session, container: ServiceContainer, project: Project
    ) -> None:
        record = record_of_every_kind(session, container, project)
        send_leases(container)
        leased = {env_id for env_id, _ in record.leases.values()}

        is_free = {
            env_id for env_id in record.pooled if free(session, _row(session, env_id))
        }

        assert is_free == {
            env_id
            for env_id in record.pooled
            if env_id not in leased and _row(session, env_id).last_state != GONE
        }
        assert {"free", "stopped, done", "chat idle"} <= is_free

    def test_as_many_stay_up_as_there_is_work_that_waits_for_one(
        self, session: Session, container: ServiceContainer, project: Project
    ) -> None:
        record_of_every_kind(session, container, project)
        send_leases(container)
        ups = [f"up-{number}" for number in range(6)]
        for env_id in ups:
            pool_environment(
                session, env_id, state="running", repo=WAITING_REPO, claimed=True
            )

        kept = [env_id for env_id in ups if awaited(session, _row(session, env_id))]

        # One on its way, and three that a slot, the outage and another run hold; none for
        # what a pause or a halt holds.
        assert len(kept) == 4


def _row(session: Session, env_id: str) -> AgentsEnvironment:
    row = environment_row(session, env_id)
    assert row is not None
    return row


class TestBringInLine:
    def test_there_is_a_registration_for_each_need_and_all_are_on_the_list(
        self, session: Session, container: ServiceContainer, project: Project
    ) -> None:
        record = record_of_every_kind(session, container, project)
        store = add_the_stores(record)
        expected = record.leases | {STORES_REASON: (store, KEPT_RUNNING)}

        listed = container.lease_registrations().bring_in_line()

        rows = registered(session)
        assert by_reason(rows) == expected
        assert {(lease.id, lease.reason) for lease in listed.leases} == {
            (row.id, row.reason) for row in rows
        }
        assert {
            lease.reason: (lease.environment_id, lease.strength)
            for lease in listed.leases
        } == expected

    def test_the_list_says_what_each_is_for(
        self, session: Session, record: Record
    ) -> None:
        work = record.work("work", SessionState.RUNNING, KEPT_RUNNING)
        chat = record.chat("chat", SessionState.RUNNING, KEPT_RUNNING)
        store_environment(session)

        listed = record.container.lease_registrations().bring_in_line()

        assert {lease.held_for for lease in listed.leases} == {
            f"work/{work.id}",
            f"chat/{run_chat(session, chat.id).id}",
            "store",
        }

    def test_one_that_stays_keeps_its_id_and_has_the_rest_as_it_is_now(
        self, session: Session, record: Record
    ) -> None:
        run = record.waiting_work("badge", SessionState.STARTING, KEPT_RUNNING)
        before = record.container.lease_registrations().bring_in_line().leases[0]

        run.environment_id = record.environment("env-a")
        run.state_code = SessionState.STOPPED
        session.get_one(Item, run.id).title = "Renaming the badge"
        session.flush()
        after = record.container.lease_registrations().bring_in_line().leases[0]

        assert after == before._replace(
            environment_id="env-a", strength=RESERVED, reason="Renaming the badge"
        )

    def test_one_that_goes_and_comes_again_is_another_since_the_same_moment(
        self, session: Session, record: Record
    ) -> None:
        run = record.work("badge", SessionState.STOPPED, RESERVED)
        lines = record.container.lease_registrations()
        [first] = lines.bring_in_line().leases
        item = session.get_one(Item, run.id)
        record.close(item)
        assert lines.bring_in_line().leases == ()
        assert registered(session) == []

        item.done_at = item.done_cause_code = None
        session.flush()
        [again] = lines.bring_in_line().leases

        assert again.id != first.id
        assert again == first._replace(id=again.id)

    def test_none_goes_for_its_age(self, session: Session, record: Record) -> None:
        run = record.work("badge", SessionState.STOPPED, RESERVED)
        session.get_one(Item, run.id).created_at = LONG_AGO
        chat = record.chat("chat", SessionState.RUNNING, KEPT_RUNNING)
        run_chat(session, chat.id).last_message_at = LONG_AGO
        session.flush()
        lines = record.container.lease_registrations()
        first = lines.bring_in_line()

        assert {lease.since for lease in first.leases} == {LONG_AGO}
        assert lines.bring_in_line().leases == first.leases

    def test_each_list_has_a_higher_number(
        self, container: ServiceContainer, session: Session
    ) -> None:
        numbers = [
            container.lease_registrations().bring_in_line().number for _ in range(3)
        ]

        assert numbers == sorted(set(numbers))

    def test_the_settings_store_has_a_copy_from_its_lease_on(
        self, session: Session, container: ServiceContainer
    ) -> None:
        """Nothing else may have touched it. It is as Agents has it, by its id alone where
        Agents has none of it, and since the same moment from list to list."""
        names_the_store(container, "example-hand-made")
        lines = container.lease_registrations()

        [first] = lines.bring_in_line().leases
        assert first.environment_id == "example-hand-made"
        copy = environment_copy(session, "example-hand-made")
        assert copy is not None
        assert (copy.name, copy.as_of) == ("example-hand-made", None)

        assert lines.bring_in_line().leases == (first,)

    def test_the_settings_store_that_agents_has_is_named_as_there(
        self, session: Session, container: ServiceContainer
    ) -> None:
        container.agents().put_environment("example-hand-made", "The store")
        names_the_store(container, "example-hand-made")

        container.lease_registrations().bring_in_line()

        copy = environment_copy(session, "example-hand-made")
        assert copy is not None
        assert copy.name == "The store"

    def test_a_create_puts_the_new_stores_lease_in_place_of_the_old_ones(
        self, session: Session, container: ServiceContainer
    ) -> None:
        store_environment(session, "example-store-1")
        lines = container.lease_registrations()
        [old] = lines.bring_in_line().leases
        store_environment(session, "example-store-2", ago=timedelta(hours=1))

        [new] = lines.bring_in_line().leases

        assert (old.environment_id, new.environment_id) == (
            "example-store-1",
            "example-store-2",
        )
        assert old.id != new.id


class TestAStoreThatIsToBeCreated:
    def test_it_has_its_lease_from_the_update_on_on_no_environment(
        self, session: Session, container: ServiceContainer
    ) -> None:
        update = hold(session, StoreUpdateAct.CREATE)

        [need] = container.lease_registrations().needs(session)

        assert (need.environment_id, need.repo, need.environment_name) == (
            None,
            None,
            None,
        )
        assert (need.strength, need.reason) == (KEPT_RUNNING, STORES_REASON)
        assert need.since == update.made_at
        lift(session, update)
        assert container.lease_registrations().needs(session) == []

    @pytest.mark.parametrize("act", [StoreUpdateAct.RESET, StoreUpdateAct.RESTART])
    def test_no_other_act_has_one(
        self, session: Session, container: ServiceContainer, act: StoreUpdateAct
    ) -> None:
        hold(session, act)

        assert container.lease_registrations().needs(session) == []

    def test_once_the_record_names_it_it_has_the_same_one(
        self, session: Session, container: ServiceContainer
    ) -> None:
        """Beside that of the setting's store, which keeps its own."""
        store_elsewhere(container, session, "hand-made")
        update = hold(session, StoreUpdateAct.CREATE)
        lines = container.lease_registrations()
        before = {
            lease.environment_id: lease.id for lease in lines.bring_in_line().leases
        }
        assert before.keys() == {None, HAND_MADE_STORE}

        store = store_environment(session, by=update).id

        after = {
            lease.environment_id: lease.id for lease in lines.bring_in_line().leases
        }
        assert after == {
            store: before[None],
            HAND_MADE_STORE: before[HAND_MADE_STORE],
        }

    def test_one_that_was_lost_before_it_came_up_leaves_another_to_create(
        self, session: Session, container: ServiceContainer
    ) -> None:
        update = hold(session, StoreUpdateAct.CREATE)
        store = store_environment(session, by=update)
        lines = container.lease_registrations()
        [lost] = lines.bring_in_line().leases
        store.last_state = GONE
        session.flush()

        [next_one] = lines.bring_in_line().leases

        assert (lost.environment_id, next_one.environment_id) == (store.id, None)
        assert next_one.id != lost.id


class TestAheadOfAMessage:
    def test_it_stands_whatever_the_record_says_until_its_mark_is_off(
        self, session: Session, record: Record
    ) -> None:
        run = _on_its_way(record, "badge")
        lines = record.container.lease_registrations()
        [lease] = lines.bring_in_line().leases
        session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
        run.state_code = SessionState.ENDED
        session.flush()

        assert lines.bring_in_line().leases == (lease,)
        assert stands_ahead(session, lease.id)

        chat_id = run_chat(session, run.id).id
        assert take_off(session, chat_id)
        assert not stands_ahead(session, lease.id)
        assert not take_off(session, chat_id)
        assert lines.bring_in_line().leases == ()

    def test_none_goes_for_its_age(self, session: Session, record: Record) -> None:
        _on_its_way(record, "badge")
        [row] = registered(session)
        row.ahead_since = LONG_AGO
        session.flush()

        [kept] = record.container.lease_registrations().bring_in_line().leases

        assert kept.id == row.id
        assert stands_ahead(session, row.id)

    def test_a_second_message_stands_behind_the_first_ones(
        self, session: Session, record: Record
    ) -> None:
        run = _on_its_way(record, "badge")
        [first] = registered(session)
        since = first.ahead_since

        record.container.lease_registrations().step(
            session, ahead_for=run_chat(session, run.id).id
        )

        [row] = registered(session)
        assert (row.id, row.ahead_since) == (first.id, since)

    def test_an_answering_chat_that_is_marked_has_one_lease_as_the_record_has_it(
        self, session: Session, record: Record
    ) -> None:
        run = record.chat("badge", SessionState.RUNNING, KEPT_RUNNING)
        chat = run_chat(session, run.id)
        lines = record.container.lease_registrations()
        [before] = lines.bring_in_line().leases

        assert lines.step(session, ahead_for=chat.id).leases == (before,)
        chat.title = "Why it is slow"
        session.flush()
        [after] = lines.bring_in_line().leases

        assert after == before._replace(reason="Why it is slow")
        assert stands_ahead(session, before.id)

    def test_a_chat_with_no_open_run_gets_none(
        self, session: Session, record: Record
    ) -> None:
        run = record.chat("badge", SessionState.ENDED, None)
        session.get_one(StandaloneChatRun, run.id).closed_at = datetime.now(UTC)
        session.flush()

        listed = record.container.lease_registrations().step(
            session, ahead_for=run_chat(session, run.id).id
        )

        assert listed.leases == ()

    def test_a_mark_that_is_left_over_goes_and_the_record_decides(
        self, session: Session, record: Record
    ) -> None:
        """One of them was sent since: Claude is answering."""
        _on_its_way(record, "never sent")
        sent = _on_its_way(record, "sent")
        sent.state_code = SessionState.RUNNING
        session.flush()

        listed = record.container.lease_registrations().bring_in_line(
            looks_for_left_marks=True
        )

        assert by_reason(listed.leases) == {"sent": ("sent", KEPT_RUNNING)}
        assert [row.ahead_since for row in registered(session)] == [None]


def _on_its_way(record: Record, title: str) -> AgentSession:
    """The run of a chat at rest that a message is on its way to, its registration
    there."""
    run = record.chat(title, SessionState.IDLE, None)
    record.container.lease_registrations().step(
        record.db, ahead_for=run_chat(record.db, run.id).id
    )
    return run


class TestOneStepAtATime:
    @pytest.fixture
    def container(self, committed_app: Flask) -> ServiceContainer:
        container: ServiceContainer = committed_app.container
        return container

    def test_one_waits_for_the_other_and_reads_what_was_saved_meanwhile(
        self, container: ServiceContainer
    ) -> None:
        with scoped_session(container) as db:
            project = invented_project(db)
            Record(db, container, project).work(
                "first", SessionState.RUNNING, KEPT_RUNNING
            )
        with container.session_maker()() as other:
            other.execute(
                text("SELECT pg_advisory_xact_lock(:step, 0)"), {"step": STEP_LOCK}
            )
            step = in_thread(container.lease_registrations().bring_in_line)
            wait_until(lambda: lock_waits(container) == 1, "the step waiting")
            with scoped_session(container) as db:
                project = db.scalars(select(Project)).one()
                Record(db, container, project).work(
                    "second", SessionState.RUNNING, KEPT_RUNNING
                )

        assert {lease.reason for lease in step.result().leases} == {"first", "second"}

    def test_the_mark_of_a_chat_that_somebody_has_locked_is_not_left_over(
        self, container: ServiceContainer
    ) -> None:
        """Whoever has it holds the lock to a commit, and a step waits for none of it."""
        with scoped_session(container) as db:
            record = Record(db, container, invented_project(db))
            chats = {}
            for title in ("on its way", "left"):
                run = record.chat(title, SessionState.IDLE, None)
                chats[title] = run_chat(db, run.id).id
        lines = container.lease_registrations()
        for chat_id in chats.values():
            with scoped_session(container) as db:
                lines.step(db, ahead_for=chat_id)

        with container.session_maker()() as sending:
            lock_chat(sending, chats["on its way"])
            listed = in_thread(
                lambda: lines.bring_in_line(looks_for_left_marks=True)
            ).result()

        assert [lease.reason for lease in listed.leases] == ["on its way"]

    def test_a_record_that_cannot_be_read_changes_nothing(
        self, container: ServiceContainer
    ) -> None:
        with scoped_session(container) as db:
            Record(db, container, invented_project(db)).work(
                "badge", SessionState.RUNNING, KEPT_RUNNING
            )
        container.lease_registrations().bring_in_line()
        with scoped_session(container) as db:
            db.execute(text("ALTER TABLE holds RENAME TO unread"))
        try:
            with pytest.raises(ProgrammingError):
                container.lease_registrations().bring_in_line()
        finally:
            with scoped_session(container) as db:
                db.execute(text("ALTER TABLE unread RENAME TO holds"))

        with scoped_session(container) as db:
            assert [row.reason for row in registered(db)] == ["badge"]
