"""The store's refresh (design 6 decision 8; F172.1, F172.2; DB 648): its image
drift read hourly, by a timer of its own, and a Store
Update of act `restart` made when an image is stale and the store at rest.
The sequence the update then runs is `store_updater/`'s."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import Project, StoreUpdate, User
from app.models import Session as AgentSession
from app.models.reference import ProjectState, SessionState, StoreUpdateAct, UserKind
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerProblem, ControllerUnreachable
from app.services.environment_store_refresh import (
    OWED_TOO_LONG,
    REFRESH_EVERY,
    StoreRefresh,
)
from app.services.fake_controller_records import ComposedImage
from app.services.store_update_service import unlifted
from app.services.supervisor import Supervisor
from tests.support.agents import no_answer, unanswered
from tests.support.environments import names_the_store
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.store_updates import hold, updates
from tests.support.supervisor import Supervise, listening

HOME_LOCAL: ComposedImage = {
    "kind": "image-volume",
    "name": "home-local",
    "image": "registry.example/kubecoder/home-local:stable",
}
SIDECAR: ComposedImage = {
    "kind": "container",
    "name": "pilot-sync",
    "image": "registry.example/pilot/pilot-sync:main",
}
DRIFT = f"GET /environments/{STORE_ENVIRONMENT_ID}/image-drift"
REFRESH_LOGGER = "app.services.environment_store_refresh"


class _Clock:
    """The time a refresh is owed since, moved by the test."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class _Seconds:
    """The clock that the hour is read on, moved by the test."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def made(
    container: ServiceContainer, monkeypatch: pytest.MonkeyPatch
) -> list[StoreUpdate]:
    """Each update the refresh hands the store's update to run."""
    handed: list[StoreUpdate] = []
    monkeypatch.setattr(container.store_updater(), "made", handed.append)
    return handed


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


def _refresh(
    container: ServiceContainer,
    supervisor: Supervisor,
    clock: _Clock | None = None,
    seconds: _Seconds | None = None,
) -> StoreRefresh:
    """The refresh on `supervisor`, the container's store its store."""
    return StoreRefresh(
        container=container,
        supervisor=supervisor,
        environment_store=container.environment_store(),
        store_updater=container.store_updater(),
        agents=container.agents(),
        now=clock or _Clock(),
        clock=seconds or _Seconds(),
    )


@pytest.fixture
def refresh(
    container: ServiceContainer,
    controller_client: ControllerClient,
    supervise: Supervise,
    made: list[StoreUpdate],
    clock: _Clock,
) -> StoreRefresh:
    return _refresh(container, supervise(container)[0], clock)


def _store(fake: ServedFakeController, env_id: str = STORE_ENVIRONMENT_ID) -> None:
    fake.add_environment(env_id, status="running", exempt=True)


def _under_way(db: Session, kind: str, state: SessionState) -> None:
    """A Session of `kind` in `state`, of a project of its own."""
    person = User(
        kind_code=UserKind.PERSON,
        subject="subject-ada",
        handle="ada",
        name="Ada Example",
        avatar_slot=1,
    )
    db.add(person)
    db.flush()
    camp = Project(
        created_by_user_id=person.id, state_code=ProjectState.OPEN, slug="camp"
    )
    db.add(camp)
    db.flush()
    db.add(
        AgentSession(
            project_id=camp.id,
            kind_code=kind,
            cwd="/work/PilotProjects",
            token_hash=f"token-{kind}",
            state_code=state,
        )
    )
    db.flush()


class TestStoreRefresh:
    @pytest.mark.usefixtures("store")
    def test_a_stale_image_at_rest_makes_a_restart_and_hands_it_to_the_update(
        self,
        refresh: StoreRefresh,
        fake_controller: ServedFakeController,
        session: Session,
        made: list[StoreUpdate],
    ) -> None:
        _store(fake_controller)
        fake_controller.image_drift(
            STORE_ENVIRONMENT_ID, stale=[HOME_LOCAL, SIDECAR], unchecked=[]
        )
        # A held start, or one at rest, is not the store's work under way.
        _under_way(session, "chat", SessionState.HELD)

        with listening(REFRESH_LOGGER) as log:
            refresh.run(session)

        update = unlifted(session)
        assert update is not None and update.act_code == StoreUpdateAct.RESTART
        assert made == [update]
        assert fake_controller.calls == [DRIFT]
        assert log.matching(r"The store .*") == [
            f"The store {STORE_ENVIRONMENT_ID}'s images drifted (home-local, "
            f"pilot-sync): made the store's update {update.id}, a restart"
        ]

    @pytest.mark.usefixtures("store")
    @pytest.mark.parametrize("unchecked", [[], [HOME_LOCAL]])
    def test_no_stale_image_restarts_nothing(
        self,
        refresh: StoreRefresh,
        fake_controller: ServedFakeController,
        session: Session,
        made: list[StoreUpdate],
        unchecked: list[ComposedImage],
    ) -> None:
        """`unchecked` alone never restarts (F172.2)."""
        _store(fake_controller)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID, unchecked=unchecked)

        refresh.run(session)

        assert (updates(session), made) == ([], [])

    @pytest.mark.usefixtures("store")
    @pytest.mark.parametrize("kind", ["job", "chat", "conversation"])
    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STARTING])
    def test_the_stores_work_under_way_makes_none(
        self,
        refresh: StoreRefresh,
        fake_controller: ServedFakeController,
        session: Session,
        made: list[StoreUpdate],
        kind: str,
        state: SessionState,
    ) -> None:
        _store(fake_controller)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID, stale=[HOME_LOCAL])
        _under_way(session, kind, state)

        with listening(REFRESH_LOGGER) as log:
            refresh.run(session)

        assert (updates(session), made) == ([], [])
        assert log.matching(r"The store .*") == [
            f"The store {STORE_ENVIRONMENT_ID}'s images drifted (home-local): its "
            "restart waits for it at rest"
        ]

    @pytest.mark.usefixtures("store")
    @pytest.mark.parametrize("act", list(StoreUpdateAct))
    def test_an_update_unlifted_makes_none(
        self,
        refresh: StoreRefresh,
        fake_controller: ServedFakeController,
        session: Session,
        made: list[StoreUpdate],
        act: StoreUpdateAct,
    ) -> None:
        _store(fake_controller)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID, stale=[HOME_LOCAL])
        standing = hold(session, act)

        refresh.run(session)

        assert (updates(session), made) == ([standing], [])

    def test_while_the_record_names_none_it_reads_the_settings_store(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
        made: list[StoreUpdate],
    ) -> None:
        names_the_store(container, "env-hand-made")
        refresh = _refresh(container, supervise(container)[0])
        _store(fake_controller, "env-hand-made")
        fake_controller.image_drift("env-hand-made", stale=[HOME_LOCAL])

        refresh.run(session)

        assert fake_controller.calls == ["GET /environments/env-hand-made/image-drift"]
        assert [update.act_code for update in made] == [StoreUpdateAct.RESTART]

    def test_with_no_store_it_reads_nothing(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
        made: list[StoreUpdate],
    ) -> None:
        names_the_store(container, "")
        refresh = _refresh(container, supervise(container)[0])

        refresh.run(session)

        assert (fake_controller.calls, updates(session), made) == ([], [], [])

    @pytest.mark.usefixtures("store")
    @no_answer
    def test_with_no_answer_it_makes_none(
        self,
        container: ServiceContainer,
        refresh: StoreRefresh,
        fake_controller: ServedFakeController,
        session: Session,
        made: list[StoreUpdate],
        arrived: bool,
    ) -> None:
        _store(fake_controller)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID, stale=[HOME_LOCAL])

        with (
            unanswered(container, "stale_images", arrived=arrived),
            pytest.raises(ControllerUnreachable),
        ):
            refresh.run(session)

        assert (updates(session), made) == ([], [])

    @pytest.mark.usefixtures("store")
    def test_a_refresh_owed_for_more_than_a_day_is_logged_at_each_read(
        self,
        refresh: StoreRefresh,
        fake_controller: ServedFakeController,
        session: Session,
        clock: _Clock,
    ) -> None:
        """Design 6's risk "A store busy around the clock is never at rest"."""
        _store(fake_controller)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID, stale=[HOME_LOCAL])
        _under_way(session, "job", SessionState.RUNNING)
        owed_since = clock.now

        with listening(REFRESH_LOGGER) as log:
            refresh.run(session)
            clock.now += OWED_TOO_LONG
            refresh.run(session)
            assert log.matching(r".* is owed since .*") == []
            clock.now += REFRESH_EVERY
            refresh.run(session)
            refresh.run(session)

        assert log.matching(r".* is owed since .*") == 2 * [
            f"The store {STORE_ENVIRONMENT_ID}'s refresh is owed since "
            f"{owed_since.isoformat()}: it has not been at rest at any read since"
        ]

    @pytest.mark.usefixtures("store")
    def test_a_read_with_no_stale_image_ends_what_is_owed(
        self,
        refresh: StoreRefresh,
        fake_controller: ServedFakeController,
        session: Session,
        clock: _Clock,
    ) -> None:
        _store(fake_controller)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID, stale=[HOME_LOCAL])
        _under_way(session, "job", SessionState.RUNNING)
        refresh.run(session)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID)
        refresh.run(session)
        fake_controller.image_drift(STORE_ENVIRONMENT_ID, stale=[HOME_LOCAL])
        clock.now += OWED_TOO_LONG + REFRESH_EVERY

        with listening(REFRESH_LOGGER) as log:
            refresh.run(session)

        assert log.matching(r".* is owed since .*") == []


class TestOnItsTimer:
    @pytest.mark.usefixtures("store")
    def test_it_reads_the_drift_at_the_first_tick_then_once_an_hour(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        assert REFRESH_EVERY == timedelta(hours=1)
        seconds = _Seconds()
        refresh = _refresh(container, supervise(container)[0], seconds=seconds)
        _store(fake_controller)
        _under_way(session, "job", SessionState.RUNNING)

        refresh.run_timer(session)
        seconds.now += REFRESH_EVERY.total_seconds() - 1
        refresh.run_timer(session)
        assert fake_controller.calls == [DRIFT]
        seconds.now += 1
        refresh.run_timer(session)

        assert fake_controller.calls == [DRIFT, DRIFT]

    def test_a_read_that_raised_is_made_again_an_hour_later(
        self,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        supervise: Supervise,
        session: Session,
    ) -> None:
        """A store that KubeCoder has none of."""
        names_the_store(container, "env-hand-made")
        seconds = _Seconds()
        refresh = _refresh(container, supervise(container)[0], seconds=seconds)

        with pytest.raises(ControllerProblem):
            refresh.run_timer(session)
        refresh.run_timer(session)
        assert len(fake_controller.calls) == 1
        seconds.now += REFRESH_EVERY.total_seconds()

        with pytest.raises(ControllerProblem):
            refresh.run_timer(session)
