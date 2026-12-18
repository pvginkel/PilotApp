"""`pilot-store`'s `add_item` of a work item that replaces another (TD §4.5, F86)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, Item, Project, User, Work
from app.models.reference import EffectKind, SessionState
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_client import ControllerClient
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    BRIEF,
    CLOSE_REASON,
    DECISION,
    ELSEWHERE,
    REPO,
    TOOL_USE_ID,
    _added,
    _admitted,
    _bear,
    _brain,
    _effects,
    _other_project,
    _pass,
    _pilot,
    _starting,
    _work,
)
from tests.support.fake_controller import ServedFakeController
from tests.support.grants import store_grants


def _replaced(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment: Environment,
    standing: str,
) -> models.Session:
    """A worker's run in `standing`: a Session state, `idle` with its nudge
    owed, or `waiting`, done at its turn's end, a document of it open."""
    if standing == "waiting":
        run = _work(db, container, project, SessionState.IDLE)
        run.environment_id = environment.id
        run.conversation_id = "conversation-tent"
        db.flush()
        container.document_service().register(
            project, run, "/work/Example/docs/tent.md"
        )
        container.record_service().work_done(run.id, datetime.now(UTC))
        return run
    if standing == "owed":
        run = _work(db, container, project, SessionState.IDLE)
        run.nudge_owed_at = datetime.now(UTC)
        return run
    return _work(db, container, project, SessionState(standing))


REPLACING = {
    "kind": "work",
    "title": "Renaming the badge",
    "repo": REPO,
    "cwd": "/work/Example",
    "brief": BRIEF,
    "reason": CLOSE_REASON,
}


INHERITING = {
    "kind": "work",
    "title": "Renaming the badge",
    "brief": BRIEF,
    "reason": CLOSE_REASON,
}


"""A work item that replaces another and gives none of what it may take
from it (P-543)."""


def _placed(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    environment_id: str,
    *,
    repo: str | None,
) -> models.Session:
    """A stopped worker's run with every field of its placement: placed by
    `repo` and started in `environment_id`, or, with no `repo`, placed there
    by name."""
    run = _work(db, container, project, SessionState.STOPPED)
    run.environment_id = environment_id
    run.cwd = "/work/Camp"
    run.agent = "reviewer"
    run.model = "opus"
    run.reasoning_effort = "xhigh"
    db.get_one(Work, run.id).repo = repo
    db.flush()
    return run


def _elsewhere_known(db: DbSession, fake_controller: ServedFakeController) -> None:
    """The environment elsewhere, the controller's and Pilot's."""
    fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
    db.add(Environment(id=ELSEWHERE, name=ELSEWHERE, exempt=False))
    db.flush()


class TestPilotStoreServiceAddWorkReplaces:
    """`add_item`'s `replaces` (DB 650): the work item it names closed for
    good by Pilot, with the call's reason, before the new one starts."""

    @pytest.fixture(autouse=True)
    def grants(
        self, controller_client: ControllerClient, fake_controller: ServedFakeController
    ) -> None:
        """The store's checkout holds its grants file."""
        store_grants(fake_controller)

    @pytest.mark.parametrize(
        ("standing", "after"),
        [
            ("running", SessionState.STOPPED),
            ("starting", SessionState.STOPPED),
            ("held", SessionState.STOPPED),
            ("owed", SessionState.STOPPED),
            ("stopped", SessionState.STOPPED),
            ("failed", SessionState.FAILED),
            ("waiting", SessionState.IDLE),
        ],
    )
    def test_the_item_replaced_is_closed_for_good_and_the_new_one_started(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        standing: str,
        after: SessionState,
    ) -> None:
        """DB 345, 346, 350, 650: from any standing a close takes, one a Stop
        takes stopped by Pilot first; the reason is its `done_note`, and the
        call's Effects are the new item's `added` and the replaced one's
        `stopped`. The project's one slot, which a running or starting item
        replaced held, is free for the new one's start."""
        run = _brain(session, project, environment)
        replaced = _replaced(session, container, project, environment, standing)
        pilot = _pilot(session)

        added = _starting(container, starts).add_item(
            _admitted(run), _added(**REPLACING, replaces=replaced.id), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert replaced.state_code == after
        assert replaced.nudge_owed_at is None
        item = session.get_one(Item, replaced.id)
        assert (item.done_cause_code, item.done_by_user_id) == ("cancelled", pilot.id)
        assert session.get_one(Work, replaced.id).done_note == CLOSE_REASON
        assert (added.state, added.held) == ("starting", None)
        assert session.get_one(Work, added.item.id).done_note is None
        assert (added.line.verb, added.line.label) == (
            "Added",
            "Work · Renaming the badge",
        )
        assert [(effect.kind_code, effect.item_id) for effect in _effects(session)] == [
            (EffectKind.ADDED, added.item.id),
            (EffectKind.STOPPED, replaced.id),
        ]

    @pytest.mark.parametrize("by_repo", [True, False], ids=["by-repo", "by-name"])
    def test_what_it_leaves_out_it_takes_from_the_item_it_replaces(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        by_repo: bool,
    ) -> None:
        """P-543: its `cwd`, its model, its effort and its placement, as one:
        the repository a run placed by one was placed by, never the
        environment it started in, and the environment a run placed by name
        was placed in. Its agent is its own, none."""
        _elsewhere_known(session, fake_controller)
        run = _brain(session, project, environment)
        if by_repo:
            replaced = _placed(session, container, project, environment.id, repo=REPO)
        else:
            replaced = _placed(session, container, project, ELSEWHERE, repo=None)

        added = _starting(container, starts).add_item(
            _admitted(run), _added(**INHERITING, replaces=replaced.id), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (session.get_one(Work, started.id).repo, started.environment_id) == (
            (REPO, None) if by_repo else (None, ELSEWHERE)
        )
        assert (
            started.cwd,
            started.model,
            started.reasoning_effort,
            started.agent,
        ) == ("/work/Camp", "opus", "xhigh", None)
        assert added.state == "starting"
        assert session.get_one(Item, replaced.id).done_cause_code == "cancelled"

    def test_the_fields_it_gives_stand_beside_those_it_takes(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """P-543: a `cwd` and a model given stand; the effort and the
        placement left out are taken."""
        run = _brain(session, project, environment)
        replaced = _placed(session, container, project, environment.id, repo=REPO)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                **INHERITING,
                cwd="/work/Example",
                model="sonnet",
                agent="writer",
                replaces=replaced.id,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (
            session.get_one(Work, started.id).repo,
            started.cwd,
            started.model,
            started.reasoning_effort,
            started.agent,
        ) == (REPO, "/work/Example", "sonnet", "xhigh", "writer")

    @pytest.mark.parametrize("by_repo", [True, False], ids=["by-repo", "by-name"])
    def test_a_placement_it_names_stands_and_takes_nothing_of_the_replaced_ones(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        by_repo: bool,
    ) -> None:
        """P-543: the placement is taken as one: an environment named over a
        run placed by repository is its placement alone, and a repository
        named over a run placed by name its alone."""
        _elsewhere_known(session, fake_controller)
        run = _brain(session, project, environment)
        if by_repo:
            replaced = _placed(session, container, project, environment.id, repo=REPO)
            given: dict[str, str] = {"environment": ELSEWHERE}
        else:
            replaced = _placed(session, container, project, ELSEWHERE, repo=None)
            given = {"repo": "example/Other"}

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(**INHERITING, **given, replaces=replaced.id),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (session.get_one(Work, started.id).repo, started.environment_id) == (
            (None, ELSEWHERE) if by_repo else ("example/Other", None)
        )
        assert started.cwd == "/work/Camp"

    def test_an_environment_it_takes_is_checked_as_one_given_is(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """P-543, DB 344: one the controller no longer has is not found, and
        nothing is closed or added."""
        session.add(Environment(id=ELSEWHERE, name=ELSEWHERE, exempt=False))
        run = _brain(session, project, environment)
        replaced = _placed(session, container, project, ELSEWHERE, repo=None)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**INHERITING, replaces=replaced.id), TOOL_USE_ID
            )

        assert refused.value.message == f"Environment {ELSEWHERE} was not found"
        assert session.get_one(Item, replaced.id).done_at is None
        assert session.scalars(select(Item.id)).all() == [replaced.id]
        assert _effects(session) == []

    def test_a_run_replaced_that_holds_no_placement_leaves_it_to_the_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        replaced = _work(session, container, project, SessionState.STOPPED)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**INHERITING, replaces=replaced.id), TOOL_USE_ID
            )

        assert refused.value.message == (
            "Cannot add a work item because a work item names exactly one of `repo`"
            " and `environment`"
        )
        assert session.get_one(Item, replaced.id).done_at is None

    def test_without_replaces_the_running_item_holds_the_slot(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        running = _work(session, container, project, SessionState.RUNNING)
        fields = {key: value for key, value in REPLACING.items() if key != "reason"}

        added = _starting(container, starts).add_item(
            _admitted(run), _added(**fields), TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert (added.state, added.held) == ("held", Held(HeldReason.SLOT, 1))
        assert running.state_code == SessionState.RUNNING
        assert session.get_one(Item, running.id).done_at is None

    @pytest.mark.parametrize(
        ("standing", "cause"),
        [
            ("ended", "its session has ended"),
            ("idle", "its turn has ended"),
            ("done", "no document of its conversation is open"),
        ],
    )
    def test_a_close_the_record_refuses_refuses_the_call_and_adds_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        standing: str,
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)
        if standing == "done":
            replaced = _work(session, container, project, SessionState.IDLE)
            replaced.conversation_id = "conversation-tent"
            container.record_service().work_done(replaced.id, datetime.now(UTC))
        else:
            replaced = _replaced(session, container, project, environment, standing)
        before = replaced.state_code

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**REPLACING, replaces=replaced.id), TOOL_USE_ID
            )

        assert (
            refused.value.message == f"Cannot close Pitching the tent because {cause}"
        )
        assert session.scalars(select(Item.id)).all() == [replaced.id]
        assert replaced.state_code == before
        assert session.get_one(Work, replaced.id).done_note is None
        assert _effects(session) == []

    @pytest.mark.parametrize(
        "fields", [REPLACING, INHERITING], ids=["placed", "inheriting"]
    )
    def test_a_job_of_pilots_own_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        fields: dict[str, Any],
    ) -> None:
        """Refused before anything is taken from it: the controller is asked
        nothing."""
        run = _brain(session, project, environment)
        worker = _work(session, container, project, SessionState.IDLE)
        job = _pass(session, container, project, environment, worker, token="job")

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**fields, replaces=job.id), TOOL_USE_ID
            )

        assert refused.value.message == (
            "Cannot close Pre-ruling camp/2 because it is Pilot's own work"
        )
        assert session.get_one(Item, job.id).done_at is None
        assert set(session.scalars(select(Work.id))) == {worker.id, job.id}
        assert fake_controller.calls == []

    def test_an_item_that_is_no_work_item_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**REPLACING, replaces=item.id), TOOL_USE_ID
            )

        assert refused.value.message == (
            "Cannot close Which tent? because it is no work item"
        )
        assert (item.done_at, session.scalars(select(Work)).all()) == (None, [])

    def test_a_work_item_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        theirs = _work(session, container, _other_project(session, person))
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(**REPLACING, replaces=theirs.id), TOOL_USE_ID
            )

        assert refused.value.message == f"Item {theirs.id} was not found"
        assert theirs.state_code == SessionState.RUNNING
        assert session.scalars(select(Item.id)).all() == [theirs.id]

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {"reason": None},
                "a work item that names `replaces` needs `reason`, why the item it"
                " replaces is closed for good",
                id="replaces-alone",
            ),
            pytest.param(
                {"replaces": None},
                "a work item takes `reason` only with `replaces`",
                id="reason-alone",
            ),
            pytest.param(
                {"kind": "notice", "repo": None, "cwd": None, "brief": None},
                "a notice item takes no `replaces`, `reason`",
                id="a-prose-item",
            ),
            pytest.param(
                {"environment": ELSEWHERE},
                "a work item names exactly one of `repo` and `environment`",
                id="two-placements",
            ),
            pytest.param(
                {"repo": None, "cwd": None, "brief": None},
                "a work item needs `brief`",
                id="no-brief",
            ),
        ],
    )
    def test_replaces_and_reason_go_together_on_a_work_item_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        fields: dict[str, Any],
        cause: str,
    ) -> None:
        run = _brain(session, project, environment)
        replaced = _work(session, container, project, SessionState.STOPPED)
        given = {**REPLACING, "replaces": replaced.id, **fields}
        item = _added(
            **{key: value for key, value in given.items() if value is not None}
        )

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(_admitted(run), item, TOOL_USE_ID)

        assert refused.value.message == (
            f"Cannot add a {item.kind} item because {cause}"
        )
        assert session.get_one(Item, replaced.id).done_at is None
        assert session.scalars(select(Item.id)).all() == [replaced.id]
