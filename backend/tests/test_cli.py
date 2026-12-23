"""The CLI: its database announcement keeps the password out of the log,
`update-store` makes the store's update and reports it to the lift, as its act
has its phases (F144.1, F170.3),
and `create-service-user` makes a service user's row (DB 338)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from click.testing import CliRunner
from dependency_injector import providers
from flask import Flask
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import cli, models
from app.app import App
from app.models import Item, Project, StoreUpdate, User, Work
from app.models.reference import ProjectState, StoreUpdateAct, UserKind
from app.service_user_cli import create_service_user, handle_create_service_user
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.environment_service import GONE
from app.services.health_service import HealthService
from app.services.store_update_service import unlifted, utc_time
from app.store_update_cli import POLL_SECONDS, handle_update_store, update_store
from tests.support.environments import names_the_store, store_environment
from tests.support.fake_controller import ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.store_updates import stopped_job

URI = "postgresql+psycopg://pilot:s3cret-password@db.test/pilot?sslmode=prefer"


@pytest.fixture
def connected_app(app: Flask, monkeypatch: pytest.MonkeyPatch) -> App:
    assert isinstance(app, App)
    monkeypatch.setattr(cli, "check_db_connection", lambda: True)
    # The session app serves every later test: undo the URI at teardown.
    monkeypatch.setitem(app.config, "SQLALCHEMY_DATABASE_URI", URI)
    return app


def test_upgrade_db_masks_the_password(
    connected_app: App, capsys: pytest.CaptureFixture[str]
) -> None:
    # --recreate without --yes-i-am-sure exits right after the announcement.
    with pytest.raises(SystemExit):
        cli.handle_upgrade_db(connected_app, recreate=True)

    out = capsys.readouterr().out
    assert "s3cret-password" not in out
    assert "Using database: postgresql+psycopg://pilot:***@db.test/pilot" in out


def test_load_test_data_masks_the_password(
    connected_app: App, capsys: pytest.CaptureFixture[str]
) -> None:
    # Without --yes-i-am-sure it exits right after the announcement.
    with pytest.raises(SystemExit):
        cli.handle_load_test_data(connected_app)

    out = capsys.readouterr().out
    assert "s3cret-password" not in out
    assert "Using database: postgresql+psycopg://pilot:***@db.test/pilot" in out


AT = datetime(2026, 10, 13, 6, 2, 11, tzinfo=UTC)
"""Where the stand-in server's phases start."""

Step = Callable[[StoreUpdate], None]


def _set(**columns: object) -> Step:
    """A step of the stand-in server: these columns written on the row."""

    def write(update: StoreUpdate) -> None:
        for column, value in columns.items():
            setattr(update, column, value)

    return write


class _Server:
    """Stands in for the server's sequence: each of the command's sleeps
    writes the next step on the row it polls."""

    def __init__(self, session: Session, *steps: Step) -> None:
        self._session = session
        self._steps = list(steps)
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        step = self._steps.pop(0)
        update = self._session.scalars(
            select(StoreUpdate).order_by(StoreUpdate.id.desc()).limit(1)
        ).one()
        step(update)
        self._session.flush()


def _no_sleep(seconds: float) -> None:
    raise AssertionError("the command waited")


@pytest.fixture
def cli_app(app: Flask, container: ServiceContainer) -> App:
    """The session app, its commands' sessions the test's."""
    assert isinstance(app, App)
    return app


def _project(db: Session, name: str, *, archived: bool = False) -> Project:
    person = db.scalars(select(User).where(User.handle == "ada")).one_or_none()
    if person is None:
        person = User(
            kind_code=UserKind.PERSON,
            subject="subject-ada",
            handle="ada",
            name="Ada Example",
            avatar_slot=1,
        )
        db.add(person)
        db.flush()
    made = Project(
        created_by_user_id=person.id,
        state_code=ProjectState.OPEN,
        slug=name.lower(),
        name=name,
        archived=archived,
    )
    db.add(made)
    db.flush()
    return made


def _retried(
    container: ServiceContainer,
    db: Session,
    project: Project,
    job: models.Session,
    placed: datetime,
) -> None:
    """The job marked retried by a job placed at `placed`, a person's stop
    of which leaves it no job of the update's."""
    person = db.get_one(User, project.created_by_user_id)
    retry = stopped_job(container, db, project, AT, by=person)
    retry.created_at = placed
    db.get_one(Work, job.id).retried_by_id = retry.id
    db.flush()


HAND_MADE = "pvginkel-pilotprojects-8b0225"
"""The hand-made store the setting names."""

CREATED = "pvginkel-pilotprojects-7d40c1"
"""The store a create records."""


def _made(update: StoreUpdate) -> str:
    """A reset's first line."""
    return (
        f"Update made at {utc_time(update.made_at)}, a reset of the store: "
        "Pilot's chats and jobs are held.\n"
    )


def _created(db: Session) -> Step:
    """The stand-in server's switch: the store its create made recorded."""

    def record(update: StoreUpdate) -> None:
        store_environment(db, CREATED)

    return record


REFLOG = "/work/PilotProjects/.git/logs/HEAD"
"""The reflog of the store's checkout of PilotProjects."""

CLONED = "3f9c1e07b2d84a65c0e7f1a9d3b6528e4c7a0f1d"
"""The commit the store's checkout was cloned at."""

LATER = "a41d7be95c02f6833e19d4b0c8576fa2e1d93b60"
"""A commit the store's checkout moved to after its clone."""


def _reflog(*commits: str) -> bytes:
    """A checkout's reflog: its clone at the first of `commits`, then a commit
    made there for each other."""
    lines, before = [], "0" * 40
    for commit in commits:
        act = "commit: Tidy the map" if lines else "clone: from https://git.example/P"
        lines.append(f"{before} {commit} Ada Example <ada@x> 1791871331 +0000\t{act}\n")
        before = commit
    return "".join(lines).encode()


@pytest.fixture
def checkout(
    container: ServiceContainer,
    fake_controller: ServedFakeController,
    controller_client: ControllerClient,
) -> ServedFakeController:
    """The controller the command's settings name, with the store on it, its
    checkout as a clone of PilotProjects leaves it."""
    settings = container.app_config().model_copy(
        update={"controller_url": fake_controller.url}
    )
    container.app_config.override(providers.Object(settings))
    fake_controller.add_environment(STORE_ENVIRONMENT_ID, status="running")
    fake_controller.put_file(STORE_ENVIRONMENT_ID, REFLOG, _reflog(CLONED))
    return fake_controller


def _tree_written(db: Session, act: StoreUpdateAct) -> StoreUpdate:
    """An update of the act `act` whose tree is written down, not yet lifted."""
    update = StoreUpdate(
        act_code=act, made_at=AT, reconciled_at=AT + timedelta(seconds=79)
    )
    db.add(update)
    db.flush()
    return update


def _tree_lines(out: str) -> list[str]:
    """What the command printed of the tree written down."""
    return [line for line in out.splitlines() if "tree written down" in line]


TREE = "The store's tree written down again at 2026-10-13 06:03:30 UTC"


class TestUpdateStore:
    def test_without_waiting_it_sets_the_hold_and_returns(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        store_environment(session)

        handle_update_store(cli_app, lift=False, wait=False, sleep=_no_sleep)

        update = session.scalars(select(StoreUpdate)).one()
        assert unlifted(session) is update
        assert capsys.readouterr().out == _made(update)

    def test_it_prints_each_phase_as_the_server_writes_it_and_returns_at_the_lift(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        store_environment(session)
        server = _Server(
            session,
            _set(),
            _set(stopped_at=AT),
            _set(acted_at=AT + timedelta(seconds=48)),
            _set(),
            _set(
                reconciled_at=AT + timedelta(seconds=79),
                lifted_at=AT + timedelta(seconds=80),
            ),
        )

        handle_update_store(cli_app, lift=False, wait=True, sleep=server.sleep)

        update = session.scalars(select(StoreUpdate)).one()
        assert server.sleeps == [POLL_SECONDS] * 5
        assert capsys.readouterr().out == (
            _made(update)
            + "The store's chats and jobs stopped at 2026-10-13 06:02:11 UTC.\n"
            "The store reset and running again at 2026-10-13 06:02:59 UTC.\n"
            "The store's tree written down again at 2026-10-13 06:03:30 UTC.\n"
            "Lifted at 2026-10-13 06:03:31 UTC: Pilot's chats and jobs go on.\n"
        )

    def test_a_create_names_the_store_it_made_and_the_one_it_replaced(
        self,
        cli_app: App,
        container: ServiceContainer,
        session: Session,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The record names no store, its last gone; the setting names the
        hand-made one (DB 647)."""
        store_environment(session, state=GONE)
        names_the_store(container, HAND_MADE)
        server = _Server(
            session,
            _set(stopped_at=AT),
            _created(session),
            _set(acted_at=AT + timedelta(seconds=139)),
            _set(
                reconciled_at=AT + timedelta(seconds=150),
                lifted_at=AT + timedelta(seconds=151),
            ),
        )

        handle_update_store(cli_app, lift=False, wait=True, sleep=server.sleep)

        update = session.scalars(select(StoreUpdate)).one()
        assert update.act_code == StoreUpdateAct.CREATE
        assert capsys.readouterr().out == (
            f"Update made at {utc_time(update.made_at)}, the store's create, "
            "Pilot having none: Pilot's chats and jobs are held.\n"
            "The store's chats and jobs stopped at 2026-10-13 06:02:11 UTC.\n"
            f"The store {CREATED} created and running at 2026-10-13 06:04:30 "
            f"UTC; {HAND_MADE}, which it replaces, stopped.\n"
            "The store's tree written down again at 2026-10-13 06:04:41 UTC.\n"
            "Lifted at 2026-10-13 06:04:42 UTC: Pilot's chats and jobs go on.\n"
        )

    def test_the_tree_of_a_reset_names_the_commit_the_store_was_cloned_at(
        self,
        cli_app: App,
        session: Session,
        checkout: ServedFakeController,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Read once, as the line prints: a move of the checkout between two
        polls neither prints the line again nor changes it."""
        store_environment(session)

        def moved(update: StoreUpdate) -> None:
            checkout.put_file(STORE_ENVIRONMENT_ID, REFLOG, _reflog(CLONED, LATER))

        server = _Server(
            session,
            _set(stopped_at=AT, acted_at=AT + timedelta(seconds=48)),
            _set(reconciled_at=AT + timedelta(seconds=79)),
            moved,
            _set(lifted_at=AT + timedelta(seconds=80)),
        )

        handle_update_store(cli_app, lift=False, wait=True, sleep=server.sleep)

        assert capsys.readouterr().out.splitlines()[2:] == [
            "The store reset and running again at 2026-10-13 06:02:59 UTC.",
            f"{TREE}, on PilotProjects {CLONED}.",
            "Lifted at 2026-10-13 06:03:31 UTC: Pilot's chats and jobs go on.",
        ]

    def test_the_tree_of_a_create_names_the_commit_of_the_store_it_made(
        self,
        cli_app: App,
        container: ServiceContainer,
        session: Session,
        checkout: ServedFakeController,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Never of the one it replaced, which stands on a commit of its own."""
        names_the_store(container, STORE_ENVIRONMENT_ID)
        checkout.add_environment(CREATED, status="running")
        checkout.put_file(CREATED, REFLOG, _reflog(LATER))
        server = _Server(
            session,
            _set(stopped_at=AT),
            _created(session),
            _set(reconciled_at=AT + timedelta(seconds=79)),
            _set(lifted_at=AT + timedelta(seconds=80)),
        )

        handle_update_store(cli_app, lift=False, wait=True, sleep=server.sleep)

        update = session.scalars(select(StoreUpdate)).one()
        assert update.act_code == StoreUpdateAct.CREATE
        assert _tree_lines(capsys.readouterr().out) == [
            f"{TREE}, on PilotProjects {LATER}."
        ]

    def test_the_lift_of_a_reset_names_where_its_checkout_stands_then(
        self,
        cli_app: App,
        session: Session,
        checkout: ServedFakeController,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The reflog's last line, its checkout moved since the clone."""
        store_environment(session)
        _tree_written(session, StoreUpdateAct.RESET)
        checkout.put_file(STORE_ENVIRONMENT_ID, REFLOG, _reflog(CLONED, LATER))

        handle_update_store(cli_app, lift=True, wait=False, sleep=_no_sleep)

        assert _tree_lines(capsys.readouterr().out) == [
            f"{TREE}, on PilotProjects {LATER}."
        ]

    def test_the_tree_of_a_restart_names_no_commit(
        self,
        cli_app: App,
        session: Session,
        checkout: ServedFakeController,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        store_environment(session)
        _tree_written(session, StoreUpdateAct.RESTART)

        handle_update_store(cli_app, lift=True, wait=False, sleep=_no_sleep)

        assert _tree_lines(capsys.readouterr().out) == [f"{TREE}."]

    @pytest.mark.parametrize(
        "fails",
        [
            pytest.param(lambda fake: fake.outage(), id="no answer"),
            pytest.param(
                lambda fake: fake.unreadable(STORE_ENVIRONMENT_ID), id="refused"
            ),
            pytest.param(
                lambda fake: fake.remove_file(STORE_ENVIRONMENT_ID, REFLOG),
                id="no reflog",
            ),
        ],
    )
    def test_a_commit_that_cannot_be_read_leaves_the_trees_line_without_it(
        self,
        cli_app: App,
        session: Session,
        checkout: ServedFakeController,
        capsys: pytest.CaptureFixture[str],
        fails: Callable[[ServedFakeController], None],
    ) -> None:
        store_environment(session)
        _tree_written(session, StoreUpdateAct.RESET)
        fails(checkout)
        server = _Server(session, _set(lifted_at=AT + timedelta(seconds=80)))

        handle_update_store(cli_app, lift=True, wait=True, sleep=server.sleep)

        printed = capsys.readouterr().out
        assert _tree_lines(printed) == [f"{TREE}."]
        assert printed.splitlines()[-1] == (
            "Lifted at 2026-10-13 06:03:31 UTC: Pilot's chats and jobs go on."
        )

    @pytest.mark.parametrize(
        "reflog",
        [
            pytest.param(b"", id="empty"),
            pytest.param(b"\xff\x00 not a reflog\n", id="no reflog's line"),
            pytest.param(_reflog(CLONED[:12]), id="a short commit"),
            pytest.param(_reflog(CLONED) + b"cut\n", id="its last line cut"),
        ],
    )
    def test_a_reflog_that_names_no_commit_leaves_the_trees_line_without_it(
        self,
        cli_app: App,
        session: Session,
        checkout: ServedFakeController,
        capsys: pytest.CaptureFixture[str],
        reflog: bytes,
    ) -> None:
        store_environment(session)
        _tree_written(session, StoreUpdateAct.RESET)
        checkout.put_file(STORE_ENVIRONMENT_ID, REFLOG, reflog)

        handle_update_store(cli_app, lift=True, wait=False, sleep=_no_sleep)

        assert _tree_lines(capsys.readouterr().out) == [f"{TREE}."]

    def test_a_ca_file_that_is_not_there_leaves_the_trees_line_without_it(
        self,
        cli_app: App,
        container: ServiceContainer,
        session: Session,
        checkout: ServedFakeController,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        store_environment(session)
        _tree_written(session, StoreUpdateAct.RESET)
        client = ControllerClient(
            base_url=checkout.url.replace("http://", "https://"),
            token="a-token",
            health_service=HealthService(
                lifecycle_coordinator=container.lifecycle_coordinator(),
                settings=container.config(),
            ),
            outage=container.controller_outage(),
            ca_file=tmp_path / "ca.crt",
        )
        container.controller_client.override(providers.Object(client))

        handle_update_store(cli_app, lift=True, wait=False, sleep=_no_sleep)

        assert _tree_lines(capsys.readouterr().out) == [f"{TREE}."]

    def test_a_stages_first_create_replaces_none(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        server = _Server(
            session,
            _created(session),
            _set(stopped_at=AT, acted_at=AT + timedelta(seconds=139)),
            _set(lifted_at=AT + timedelta(seconds=151)),
        )

        handle_update_store(cli_app, lift=False, wait=True, sleep=server.sleep)

        assert capsys.readouterr().out.splitlines()[2] == (
            f"The store {CREATED} created and running at 2026-10-13 06:04:30 "
            "UTC; it replaces none."
        )

    def test_the_lift_says_how_many_jobs_it_retried_and_which_it_left(
        self,
        cli_app: App,
        container: ServiceContainer,
        session: Session,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """As the record has them at the lift (DB 281): a retry placed after
        it is a person's, and a job whose item closed before it neither."""
        lifted_at = AT + timedelta(minutes=2)
        camp = _project(session, "Camp")
        soup = _project(session, "Soup", archived=True)
        standing = StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT)
        session.add(standing)
        session.flush()
        stopped = AT + timedelta(seconds=5)
        retried = [stopped_job(container, session, camp, stopped) for _ in range(2)]
        stopped_job(container, session, soup, stopped, title="Deciding what is next")
        closed = stopped_job(container, session, camp, stopped)
        line = session.get_one(Item, closed.id)
        line.done_at, line.done_cause_code = AT + timedelta(minutes=1), "turn_ended"
        retried_late = stopped_job(container, session, camp, stopped)
        for job, placed in (
            (retried[0], lifted_at - timedelta(seconds=2)),
            (retried[1], lifted_at - timedelta(seconds=1)),
            (retried_late, lifted_at + timedelta(seconds=1)),
        ):
            _retried(container, session, camp, job, placed)
        server = _Server(session, _set(lifted_at=lifted_at))

        handle_update_store(cli_app, lift=True, wait=True, sleep=server.sleep)

        assert capsys.readouterr().out.splitlines()[-2:] == [
            "Retried 2 jobs; 2 left to a person's Retry: Deciding what is next "
            "in Soup (its project is archived), Setting up the project in Camp "
            "(it was retried already).",
            "Lifted at 2026-10-13 06:04:11 UTC: Pilot's chats and jobs go on.",
        ]

    def test_a_lift_that_left_none_says_how_many_it_retried(
        self,
        cli_app: App,
        container: ServiceContainer,
        session: Session,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        lifted_at = AT + timedelta(minutes=2)
        camp = _project(session, "Camp")
        session.add(StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT))
        session.flush()
        job = stopped_job(container, session, camp, AT + timedelta(seconds=5))
        _retried(container, session, camp, job, lifted_at - timedelta(seconds=1))
        server = _Server(session, _set(lifted_at=lifted_at))

        handle_update_store(cli_app, lift=True, wait=True, sleep=server.sleep)

        assert capsys.readouterr().out.splitlines()[-2:] == [
            "Retried 1 job.",
            "Lifted at 2026-10-13 06:04:11 UTC: Pilot's chats and jobs go on.",
        ]

    def test_it_prints_the_rows_error_each_time_it_appears(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        store_environment(session)
        refused = "the reset settled error: setup failed"
        server = _Server(
            session,
            _set(stopped_at=AT, error=refused),
            _set(),
            _set(error=None),
            _set(error=refused),
            _set(error="the controller refused the reset"),
            _set(error=None, acted_at=AT + timedelta(minutes=5)),
            _set(lifted_at=AT + timedelta(minutes=6)),
        )

        handle_update_store(cli_app, lift=False, wait=True, sleep=server.sleep)

        update = session.scalars(select(StoreUpdate)).one()
        failed = "The update's last attempt failed, the server tries again: "
        assert capsys.readouterr().out == (
            _made(update)
            + "The store's chats and jobs stopped at 2026-10-13 06:02:11 UTC.\n"
            f"{failed}{refused}\n"
            f"{failed}{refused}\n"
            f"{failed}the controller refused the reset\n"
            "The store reset and running again at 2026-10-13 06:07:11 UTC.\n"
            "Lifted at 2026-10-13 06:08:11 UTC: Pilot's chats and jobs go on.\n"
        )

    def test_it_is_refused_while_an_update_is_unlifted_naming_when_and_the_lift(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        session.add(StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT))
        # Past the refusal's rollback, which returns to the last commit.
        session.commit()

        with pytest.raises(SystemExit) as exited:
            handle_update_store(cli_app, lift=False, wait=True, sleep=_no_sleep)

        assert exited.value.code == 1
        printed = capsys.readouterr()
        assert printed.out == ""
        assert printed.err == (
            "Cannot update the store because an update is under way since "
            "2026-10-13 06:02:11 UTC\n"
            "`update-store --lift` asks the server to lift it.\n"
        )
        assert session.scalar(select(func.count()).select_from(StoreUpdate)) == 1

    def test_the_lift_asks_the_server_and_waits_for_it(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        standing = StoreUpdate(
            act_code=StoreUpdateAct.RESET,
            made_at=AT,
            stopped_at=AT + timedelta(seconds=2),
        )
        session.add(standing)
        session.flush()
        server = _Server(session, _set(), _set(lifted_at=AT + timedelta(hours=1)))

        handle_update_store(cli_app, lift=True, wait=True, sleep=server.sleep)

        assert standing.lift_requested_at is not None
        assert server.sleeps == [POLL_SECONDS] * 2
        assert capsys.readouterr().out == (
            _made(standing)
            + "The store's chats and jobs stopped at 2026-10-13 06:02:13 UTC.\n"
            f"Lift asked at {utc_time(standing.lift_requested_at)}: the server "
            "skips what remains, retries what the update stopped and lifts the "
            "hold.\n"
            "Lifted at 2026-10-13 07:02:11 UTC: Pilot's chats and jobs go on.\n"
        )

    def test_without_waiting_the_lift_returns_once_asked(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        standing = StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT)
        session.add(standing)
        session.flush()

        handle_update_store(cli_app, lift=True, wait=False, sleep=_no_sleep)

        assert standing.lift_requested_at is not None
        assert standing.lifted_at is None
        assert capsys.readouterr().out == (
            _made(standing)
            + f"Lift asked at {utc_time(standing.lift_requested_at)}: the server "
            "skips what remains, retries what the update stopped and lifts the "
            "hold.\n"
        )

    def test_the_lift_is_refused_while_no_update_is_under_way(
        self, cli_app: App, session: Session, capsys: pytest.CaptureFixture[str]
    ) -> None:
        session.add(
            StoreUpdate(
                act_code=StoreUpdateAct.RESET,
                made_at=AT,
                lifted_at=AT + timedelta(minutes=1),
            )
        )
        session.flush()

        with pytest.raises(SystemExit) as exited:
            handle_update_store(cli_app, lift=True, wait=True, sleep=_no_sleep)

        assert exited.value.code == 1
        assert capsys.readouterr().err == (
            "Cannot lift the store's update because no update is under way\n"
        )

    @pytest.mark.parametrize(
        ("arguments", "asked"),
        [(["--no-wait"], False), (["--lift", "--no-wait"], True)],
    )
    def test_its_flags_reach_the_command(
        self, cli_app: App, session: Session, arguments: list[str], asked: bool
    ) -> None:
        if asked:
            session.add(StoreUpdate(act_code=StoreUpdateAct.RESET, made_at=AT))
            session.flush()

        result = CliRunner().invoke(update_store, arguments, obj={"app": cli_app})

        assert result.exit_code == 0, result.output
        update = session.scalars(select(StoreUpdate)).one()
        assert (update.lift_requested_at is not None) is asked
        assert update.lifted_at is None


def _service_users(session: Session) -> list[tuple[str, str, str | None]]:
    return [
        (user.handle, user.name, user.subject)
        for user in session.scalars(
            select(User).where(User.kind_code == UserKind.SERVICE)
        )
    ]


class TestCreateServiceUser:
    def test_it_takes_a_handle_a_name_and_a_subject(self, cli_app: App) -> None:
        result = CliRunner().invoke(create_service_user, [], obj={"app": cli_app})

        assert result.exit_code == 2
        assert "Missing option '--handle'" in result.output
        assert {option.name for option in create_service_user.params} == {
            "handle",
            "name",
            "subject",
        }

    def test_the_command_makes_the_row(self, cli_app: App, session: Session) -> None:
        result = CliRunner().invoke(
            create_service_user,
            [
                "--handle",
                "fleet",
                "--name",
                "KubeCoder fleet",
                "--subject",
                "subject-fleet",
            ],
            obj={"app": cli_app},
        )

        assert result.exit_code == 0
        assert result.output == (
            "Made the service user 'fleet', named 'KubeCoder fleet', of subject "
            "'subject-fleet'.\n"
        )
        assert _service_users(session) == [
            ("fleet", "KubeCoder fleet", "subject-fleet")
        ]

    @pytest.mark.parametrize(
        ("handle", "subject", "refusal"),
        [
            pytest.param(
                "agent",
                "subject-fleet",
                "Cannot make the service user 'agent' because the handle is Pilot's",
                id="the agent's handle",
            ),
            pytest.param(
                "ada",
                "subject-fleet",
                "Cannot make the service user 'ada' because the handle is taken",
                id="a handle taken",
            ),
            pytest.param(
                "fleet",
                "subject-ada",
                "Cannot make the service user 'fleet' because 'ada' holds the "
                "subject 'subject-ada' already",
                id="a subject that is a User's",
            ),
            pytest.param(
                "Fleet",
                "subject-fleet",
                "Cannot make the service user 'Fleet' because a handle holds only "
                "lower-case letters, digits and hyphens",
                id="a handle out of the pattern",
            ),
        ],
    )
    def test_a_refusal_exits_1_and_writes_nothing(
        self,
        cli_app: App,
        session: Session,
        person: User,
        capsys: pytest.CaptureFixture[str],
        handle: str,
        subject: str,
        refusal: str,
    ) -> None:
        with pytest.raises(SystemExit) as exited:
            handle_create_service_user(
                cli_app, handle=handle, name="KubeCoder fleet", subject=subject
            )

        assert exited.value.code == 1
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", refusal + "\n")
        assert _service_users(session) == []
