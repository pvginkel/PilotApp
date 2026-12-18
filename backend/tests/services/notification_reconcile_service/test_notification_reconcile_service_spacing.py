"""A member's notifications of a project: the service's startup, the window between two pushes in one project, the bus, a work item's progress, two processes and the connections they hold."""

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import patch

from sqlalchemy import Integer, cast, func, literal, select
from sqlalchemy.pool import QueuePool

from app.database import scoped_session
from app.engine.bus import EngineBus, ProjectChanged, WorkMoved
from app.models import PushSubscription, User
from app.models.reference import ProgressState, TransitionKind
from app.schemas.pilot_work import ProgressStepRequestSchema
from app.services.advisory_turn import turn_key
from app.services.container import ServiceContainer
from app.services.fake_push_service import FakeSubscription
from app.services.notification_reconcile_service import (
    NOTIFICATION_JOB,
    NOTIFICATION_LOCK,
)
from app.services.supervisor import LoopHandle
from app.services.web_push import WebPushService
from tests.services.notification_reconcile_service.support import (
    DECISION,
    QUESTION,
    _answer,
    _ask,
    _bear,
    _bodies,
    _Built,
    _join,
    _leave,
    _memberships,
    _person_id,
    _project,
    _push,
    _pushes,
    _reconcile,
    _seen,
    _sent_at,
    _service,
    _subscribe,
    _transition,
    _work,
)
from tests.support.fake_push_service import ServedFakePushService
from tests.support.locks import in_thread, lock_waits, pool_capacity, turn_holders
from tests.support.supervisor import (
    WAIT_SECONDS,
    LogWaiter,
    RoundsHandle,
    Supervise,
    wait_until,
)

SPACING = 1.0


"""A member's window between two pushes in one project, in the tests of it."""


def _subscribed(container: ServiceContainer, handle: str) -> list[str]:
    """The endpoints of the person's browsers, in the order subscribed."""
    with scoped_session(container) as db:
        return list(
            db.scalars(
                select(PushSubscription.endpoint)
                .join(User, User.id == PushSubscription.user_id)
                .where(User.handle == handle)
                .order_by(PushSubscription.id)
            )
        )


def _checked_out(container: ServiceContainer) -> int:
    """The app's pooled database connections in use."""
    pool = container.session_maker().kw["bind"].pool
    assert isinstance(pool, QueuePool)
    return pool.checkedout()


def _turn_free(container: ServiceContainer, project_id: uuid.UUID) -> bool:
    """Whether Ada's turn in the project is free: taken and let go at once,
    on a session of its own."""
    person_id = _memberships(container, project_id)[0].user_id
    with container.session_maker()() as db:
        free: bool = db.scalar(
            select(
                func.pg_try_advisory_xact_lock(
                    cast(literal(NOTIFICATION_LOCK), Integer),
                    cast(literal(turn_key(person_id.bytes, project_id.bytes)), Integer),
                )
            )
        )
        db.rollback()
        return free


class _Window(RoundsHandle):
    """A loop's handle that keeps the seconds of each wait asked and calls
    `between` with their count, on the run's thread, before it sleeps."""

    def __init__(self, between: Callable[[int], None]) -> None:
        super().__init__("test", between)
        self.asked: list[float] = []

    def wait(self, seconds: float) -> bool:
        self.asked.append(seconds)
        return super().wait(seconds)


class _Clock:
    """A clock that stands still until the test moves it."""

    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


class _ClockedWindow(_Window):
    """A `_Window` whose waits take no time: each moves `clock` on by the
    seconds asked, after `between` ran, so that the window ends where the
    run waited for it to."""

    def __init__(self, between: Callable[[int], None], clock: _Clock) -> None:
        super().__init__(between)
        self._clock = clock

    def wait(self, seconds: float) -> bool:
        self.asked.append(seconds)
        self.waits += 1
        self._between(self.waits)
        self._clock.now += timedelta(seconds=seconds)
        return self.stopping


def _started(built: _Built, log: LogWaiter, *project_ids: uuid.UUID) -> None:
    """STARTUP fired, and the reconciles it asked for of `project_ids`
    ended."""
    built.coordinator.fire_startup()
    for project_id in project_ids:
        log.wait_for(rf"Loop {NOTIFICATION_JOB}:{project_id} ended")


class TestNotificationReconcileServiceStartup:
    def test_startup_reconciles_every_project_that_may_push_or_forget(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
        log: LogWaiter,
    ) -> None:
        unpushed = _project(container)
        archived = _project(container, environment_id=None)
        left = _project(container, ("ada", "ben"), environment_id=None)
        untouched = _project(container, environment_id=None)
        tent = _bear(container, unpushed, "decision", "Which tent?", DECISION)
        asks = [_ask(container, project_id) for project_id in (archived, left)]
        _ask(container, untouched)
        earlier = _service(container, supervise, web_push_service)
        _reconcile(earlier, archived)
        _reconcile(earlier, left)
        # Committed, and the process stopped before their reconciles.
        _transition(container, archived, TransitionKind.ARCHIVED)
        _leave(container, "ada", left)
        _transition(container, untouched, TransitionKind.ARCHIVED)
        later = _service(container, supervise, web_push_service)

        _started(later, log, unpushed, archived, left)

        assert [push.tag for push in _pushes(fake_push_service, browsers["ada"])] == [
            *(str(ask) for ask in asks),
            str(tent),
        ]
        assert _seen(container, unpushed) == {tent}
        assert _seen(container, archived) == _seen(container, left) == set()
        assert log.matching(rf"Loop {NOTIFICATION_JOB}:{untouched} .*") == []


class TestNotificationReconcileServiceSpacing:
    def test_a_members_pushes_are_two_seconds_apart(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """F94.4: the window the service keeps of its own runs two seconds
        from the member's last push."""
        project_id = _project(container)
        built = _service(container, supervise, web_push_service, spacing_seconds=None)
        _ask(container, project_id)
        _reconcile(built, project_id)
        last = _sent_at(container, project_id)
        assert last is not None
        _ask(container, project_id, "Which site?")
        entered: list[datetime] = []

        def stop(waits: int) -> None:
            entered.append(datetime.now(UTC))
            handle._request_stop()

        handle = _Window(stop)
        before = datetime.now(UTC)
        built.service.reconcile(project_id, handle)

        window_end = last + timedelta(seconds=2)
        [asked] = handle.asked
        assert (
            (window_end - entered[0]).total_seconds()
            <= asked
            <= (window_end - before).total_seconds()
        )
        assert len(_pushes(fake_push_service, browsers["ada"])) == 1

    def test_items_come_to_wait_inside_the_window_go_out_at_its_end_a_push_each(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """DB 226: the site and the stove, come to wait inside the window, go
        out at its end, a push each; the wait holds no turn and no database
        connection."""
        project_id = _project(container)
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(built, project_id)
        first = _sent_at(container, project_id)
        assert first is not None
        _ask(container, project_id, "Which site?")
        during: list[tuple[int, int, bool]] = []

        def in_the_window(waits: int) -> None:
            during.append(
                (
                    _checked_out(container),
                    len(_pushes(fake_push_service, browsers["ada"])),
                    _turn_free(container, project_id),
                )
            )
            if waits == 1:
                _ask(container, project_id, "Which stove?")

        built.service.reconcile(project_id, _ClockedWindow(in_the_window, clock))

        assert during[0] == (0, 1, True)
        assert _bodies(fake_push_service, browsers["ada"]) == [
            "Which tent?",
            "Which site?",
            "Which stove?",
        ]
        last = _sent_at(container, project_id)
        assert last is not None and last - first >= timedelta(seconds=SPACING)

    def test_what_the_compare_forgot_inside_the_window_is_forgotten_at_its_end(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """The compare that finds the site due inside the window deletes the
        answered tent's sighting and rolls it back; the write at its end
        deletes it again."""
        project_id = _project(container)
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        tent = _bear(container, project_id, "decision", "Which tent?", DECISION)
        _reconcile(built, project_id)
        _answer(container, "ada", tent, "Dome")
        site = _bear(container, project_id, "decision", "Which site?", DECISION)
        during: list[set[uuid.UUID]] = []

        built.service.reconcile(
            project_id,
            _ClockedWindow(
                lambda waits: during.append(_seen(container, project_id)), clock
            ),
        )

        assert during == [{tent}]
        assert _pushes(fake_push_service, browsers["ada"])[1:] == [
            _push(container, project_id, site, "Which site?")
        ]
        assert _seen(container, project_id) == {site}

    def test_an_item_that_stops_waiting_inside_the_window_pushes_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(built, project_id)
        site = _bear(container, project_id, "decision", "Which site?", DECISION)

        def answer(waits: int) -> None:
            if waits == 1:
                _answer(container, "ada", site, "Dome")

        built.service.reconcile(project_id, _ClockedWindow(answer, clock))

        assert _bodies(fake_push_service, browsers["ada"]) == ["Which tent?"]

    def test_a_window_is_one_persons_in_one_project(
        self,
        container: ServiceContainer,
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """F94.4: Ada's window in Camp holds neither Ben's push in it nor
        hers in another project."""
        camp = _project(container, ("ada", "ben"))
        lake = _project(container, environment_id=None)
        ada = _subscribe(container, fake_push_service, web_push_service, "ada")
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        tent = _ask(container, camp)
        _reconcile(built, camp)
        ben = _subscribe(container, fake_push_service, web_push_service, "ben")
        site = _ask(container, camp, "Which site?")
        shore = _ask(container, lake, "Which lake?")
        during: list[tuple[int, int]] = []

        def in_the_window(waits: int) -> None:
            if waits == 1:
                _reconcile(built, lake)
                during.append(
                    (
                        len(_pushes(fake_push_service, ada)),
                        len(_pushes(fake_push_service, ben)),
                    )
                )

        built.service.reconcile(camp, _ClockedWindow(in_the_window, clock))

        assert during == [(2, 2)]
        assert [push.tag for push in _pushes(fake_push_service, ada)] == [
            str(tent),
            str(shore),
            str(site),
        ]
        assert [push.tag for push in _pushes(fake_push_service, ben)] == [
            str(tent),
            str(site),
        ]

    def test_a_rejoin_waits_for_the_window_of_the_push_before_its_leave(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container, ("ada", "ben"))
        clock = _Clock()
        built = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(built, project_id)
        _leave(container, "ada", project_id)
        _reconcile(built, project_id)
        _join(container, "ada", project_id)
        pushed: list[int] = []

        def in_the_window(waits: int) -> None:
            pushed.append(len(_pushes(fake_push_service, browsers["ada"])))

        built.service.reconcile(project_id, _ClockedWindow(in_the_window, clock))

        assert pushed[0] == 1
        assert _bodies(fake_push_service, browsers["ada"]) == ["Which tent?"] * 2

    def test_a_stop_during_the_wait_pushes_nothing_and_leaves_it_to_the_next_run(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
        log: LogWaiter,
    ) -> None:
        """A roll's old process drained inside the window pushes nothing;
        what it held is unsighted in the record, which the new one's next
        reconcile of the member pushes."""
        project_id = _project(container)
        clock = _Clock()
        old = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        new = _service(container, supervise, web_push_service)
        _ask(container, project_id)
        _reconcile(old, project_id)
        site = _ask(container, project_id, "Which site?")
        handle = _ClockedWindow(lambda waits: handle._request_stop(), clock)

        old.service.reconcile(project_id, handle)

        assert len(handle.asked) == 1
        assert len(_pushes(fake_push_service, browsers["ada"])) == 1
        log.wait_for(
            rf"The pushes of project {project_id}'s items to "
            rf"{_person_id(container, 'ada')} are left to their next reconcile: "
            "the run stopped inside its window"
        )

        _reconcile(new, project_id)

        assert _pushes(fake_push_service, browsers["ada"])[1:] == [
            _push(container, project_id, site, "Which site?")
        ]

    def test_a_stop_before_a_persons_compare_pushes_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        built = _service(container, supervise, web_push_service)
        _ask(container, project_id)
        handle = LoopHandle("test")
        handle._request_stop()

        built.service.reconcile(project_id, handle)

        assert _pushes(fake_push_service, browsers["ada"]) == []
        assert _seen(container, project_id) == set()

    def test_two_processes_keep_one_window_and_push_once_at_its_end(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """The new process, which pushed nothing yet, keeps the window of the
        old one's push, and of the two reconciles inside it one pushes."""
        project_id = _project(container)
        clock = _Clock()
        old = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        new = _service(
            container, supervise, web_push_service, spacing_seconds=SPACING, clock=clock
        )
        _ask(container, project_id)
        _reconcile(old, project_id)
        first = _sent_at(container, project_id)
        assert first is not None
        _ask(container, project_id, "Which site?")
        during: list[int] = []

        def old_reconciles_too(waits: int) -> None:
            during.append(len(_pushes(fake_push_service, browsers["ada"])))
            if waits == 1:
                _ask(container, project_id, "Which stove?")
                old.service.reconcile(project_id, _ClockedWindow(lambda _: None, clock))

        new.service.reconcile(project_id, _ClockedWindow(old_reconciles_too, clock))

        assert during[0] == 1
        assert _bodies(fake_push_service, browsers["ada"]) == [
            "Which tent?",
            "Which site?",
            "Which stove?",
        ]
        last = _sent_at(container, project_id)
        assert last is not None and last - first >= timedelta(seconds=SPACING)


class TestNotificationReconcileServiceBus:
    def test_a_project_changed_asks_for_its_reconcile_and_a_work_moved_alone_not(
        self,
        container: ServiceContainer,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        bus = EngineBus()
        built = _service(container, supervise, web_push_service, engine_bus=bus)
        project_id, work_id = uuid.uuid4(), uuid.uuid4()

        with patch.object(
            built.supervisor, "start_loop", wraps=built.supervisor.start_loop
        ) as start:
            with scoped_session(container):
                bus.emit(WorkMoved(project_id, work_id))
            with scoped_session(container):
                bus.emit(ProjectChanged(project_id))

        assert [(call.args[0], call.kwargs) for call in start.call_args_list] == [
            (NOTIFICATION_JOB, {"key": str(project_id), "again": True})
        ]

    def test_a_commit_is_reconciled_off_its_thread(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
        log: LogWaiter,
    ) -> None:
        project_id = _project(container)
        built = _service(
            container, supervise, web_push_service, engine_bus=container.engine_bus()
        )
        _started(built, log, project_id)
        released = threading.Event()
        fake_push_service.on_push = lambda: released.wait(WAIT_SECONDS)

        # The commit returns while the push service holds the reconcile's push.
        item_id = _bear(container, project_id, "decision", "Which tent?", DECISION)

        log.wait_for(rf"Loop {NOTIFICATION_JOB}:{project_id} started", 2)
        released.set()
        log.wait_for(rf"Loop {NOTIFICATION_JOB}:{project_id} ended", 2)
        assert _pushes(fake_push_service, browsers["ada"]) == [
            _push(container, project_id, item_id, "Which tent?")
        ]


class TestNotificationReconcileServiceProgress:
    def test_a_change_of_a_work_items_steps_pushes_nothing(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """F145.4: a notification never names a work item's progress,
        so a change of it, heard on the bus and reconciled after, pushes
        nothing. A question waits on Ada, so that something is pushed."""
        project_id = _project(container)
        _bear(container, project_id, "question", "Your boots?", QUESTION)
        worker = _work(container, project_id)
        built = _service(
            container, supervise, web_push_service, engine_bus=container.engine_bus()
        )
        _reconcile(built, project_id)
        pushed = _pushes(fake_push_service, browsers["ada"])
        assert pushed != []
        lists = [
            [
                ProgressStepRequestSchema(
                    code="test", label="Test", state=ProgressState.ACTIVE
                ),
                ProgressStepRequestSchema(code="docs", label="Docs", state=None),
            ],
            [
                ProgressStepRequestSchema(
                    code="test", label="Test", state=ProgressState.DONE
                ),
                ProgressStepRequestSchema(
                    code="docs", label="Docs", state=ProgressState.ACTIVE
                ),
            ],
            [],
        ]

        for steps in lists:
            with scoped_session(container):
                container.pilot_work_service().set_progress(worker, steps)
            _reconcile(built, project_id)

        assert _pushes(fake_push_service, browsers["ada"]) == pushed


class TestNotificationReconcileServiceTwoProcesses:
    def test_two_processes_take_turns_and_push_the_member_once_each_change(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        project_id = _project(container)
        old = _service(container, supervise, web_push_service)
        new = _service(container, supervise, web_push_service)
        _ask(container, project_id)
        _reconcile(old, project_id)
        _ask(container, project_id, "Which site?")
        turns = []

        def change_and_reconcile_in_the_other() -> None:
            _ask(container, project_id, "Which stove?")
            turns.append(in_thread(lambda: _reconcile(new, project_id)))
            wait_until(lambda: lock_waits(container) == 1, "the other's turn waiting")

        fake_push_service.on_push = change_and_reconcile_in_the_other

        _reconcile(old, project_id)
        turns[0].result()

        assert _bodies(fake_push_service, browsers["ada"]) == [
            "Which tent?",
            "Which site?",
            "Which stove?",
        ]
        assert len(_seen(container, project_id)) == 3


class TestNotificationReconcileServiceConnections:
    def test_across_the_push_its_lock_is_a_transactions_that_holds_no_table(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """Across the push, a transaction holds the member's lock, as a
        pooler in transaction mode keeps it, and no lock on a row or a
        table."""
        project_id = _project(container)
        _ask(container, project_id)
        built = _service(container, supervise, web_push_service)
        holders: list[tuple[str, list[str]]] = []
        fake_push_service.on_push = lambda: holders.extend(
            turn_holders(container, NOTIFICATION_LOCK)
        )

        _reconcile(built, project_id)

        assert holders == [("idle in transaction", [])]
        assert _pushes(fake_push_service, browsers["ada"])
        assert _seen(container, project_id)

    def test_across_each_of_its_pushes_it_holds_no_table_a_browser_gone_or_not(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """Two items pushed in one turn, Ada's first browser answering the
        first push gone: across every call, the second push's too, the turn
        holds its lock alone, and the gone browser is deleted after them and
        pushed no more."""
        project_id = _project(container)
        asks = {_ask(container, project_id), _ask(container, project_id, "Which site?")}
        desktop = _subscribe(container, fake_push_service, web_push_service, "ada")
        fake_push_service.fail(browsers["ada"].endpoint, "gone")
        built = _service(container, supervise, web_push_service)
        holders: list[tuple[str, list[str]]] = []

        def every_push() -> None:
            holders.extend(turn_holders(container, NOTIFICATION_LOCK))
            fake_push_service.on_push = every_push

        fake_push_service.on_push = every_push

        _reconcile(built, project_id)

        assert holders == [("idle in transaction", [])] * 3
        assert _bodies(fake_push_service, desktop) == ["Which tent?", "Which site?"]
        assert _subscribed(container, "ada") == [desktop.endpoint]
        assert _seen(container, project_id) == asks

    def test_more_turns_at_once_than_the_pool_holds_each_complete(
        self,
        container: ServiceContainer,
        browsers: dict[str, FakeSubscription],
        fake_push_service: ServedFakePushService,
        web_push_service: WebPushService,
        supervise: Supervise,
    ) -> None:
        """A member's turn holds one connection at a time: with as many turns
        in their pushes at once as the pool has connections, and one turn
        more waiting on the pool, each completes."""
        capacity = pool_capacity(container)
        projects = [_project(container) for _ in range(capacity + 1)]
        asks = [_ask(container, project_id) for project_id in projects]
        built = _service(container, supervise, web_push_service)
        held = fake_push_service.hold(capacity)

        turns = [
            in_thread(partial(_reconcile, built, project_id)) for project_id in projects
        ]
        for turn in turns:
            turn.result()

        assert held.is_set()
        assert sorted(
            push.tag for push in _pushes(fake_push_service, browsers["ada"])
        ) == sorted(str(ask) for ask in asks)
        assert all(_seen(container, project_id) for project_id in projects)
