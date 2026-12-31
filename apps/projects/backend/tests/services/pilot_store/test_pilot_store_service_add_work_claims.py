"""`pilot-store`'s `add_item` of a work item (TD §4.5, F86): one placed in an environment by name, and one named for the blocks it claims and researches."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.models import Environment as AgentsEnvironment
from app.engine.claims import standing
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, Item, Project, ResearchAssignment, Turn, Work
from app.models.reference import EffectKind, SessionState
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    BRIEF,
    CUT_OVER,
    ELSEWHERE,
    REPO,
    TOOL_USE_ID,
    _added,
    _admitted,
    _bear,
    _block,
    _brain,
    _claims,
    _effects,
    _opened,
    _registered,
    _researches,
    _service,
    _starting,
)
from tests.support.environments import environment_rows
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import store_grants


class TestPilotStoreServiceAddWork:
    @pytest.fixture(autouse=True)
    def grants(
        self, controller_client: ControllerClient, fake_controller: ServedFakeController
    ) -> None:
        """The store's checkout holds its grants file."""
        store_grants(fake_controller)

    def test_a_work_item_placed_in_an_environment_by_name_is_started_there(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        # F86.9: the environment's row is made at the placing.
        fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
        run = _brain(session, _opened(session, project), environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                environment=ELSEWHERE,
                cwd="/work/Elsewhere",
                brief=BRIEF,
                agent="reviewer",
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        work = session.get_one(Work, added.item.id)
        started = session.get_one(models.Session, added.item.id)
        assert (added.path, added.state, added.held) == (None, "starting", None)
        assert (work.session_kind_code, work.repo) == ("work", None)
        assert (
            started.state_code,
            started.environment_id,
            started.cwd,
            started.agent,
        ) == (SessionState.STARTING, ELSEWHERE, "/work/Elsewhere", "reviewer")
        named = session.get_one(AgentsEnvironment, ELSEWHERE)
        assert (named.name, named.server_created_at, named.repo) == (
            "Elsewhere-1",
            None,
            "example/Example",
        )
        [turn] = session.scalars(select(Turn).where(Turn.session_id == started.id))
        assert turn.message.startswith("Rename the badge.\n\nFrom Pilot:\n")
        assert added.line.label == "Work · Renaming the badge"
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, added.item.id)
        # It starts the environment, and makes, renames and resets none.
        assert [
            call for call in fake_controller.calls if not call.startswith("GET ")
        ] == []

    def test_one_placed_by_name_in_a_paused_project_is_held_in_its_environment(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
        _opened(session, project).paused = True
        session.flush()
        run = _brain(session, project, environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                environment=ELSEWHERE,
                cwd="/work/Elsewhere",
                brief=BRIEF,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        started = session.get_one(models.Session, added.item.id)
        assert (added.state, added.held) == ("held", Held(HeldReason.PAUSED))
        assert started.environment_id == ELSEWHERE

    @pytest.mark.parametrize("known_to_pilot", [False, True])
    def test_an_environment_the_controller_does_not_have_is_not_found_and_nothing_added(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        known_to_pilot: bool,
    ) -> None:
        if known_to_pilot:
            # A conversation's caller the controller had no report on.
            session.add_all(environment_rows(ELSEWHERE, ELSEWHERE))
            session.flush()
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    environment=ELSEWHERE,
                    cwd="/work/Elsewhere",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == f"Environment {ELSEWHERE} was not found"
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_the_stores_environment_is_refused_and_nothing_added(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    environment=STORE_ENVIRONMENT_ID,
                    cwd="/work/PilotProjects",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            f"Cannot place a work item in {STORE_ENVIRONMENT_ID} because it is the"
            " store's environment, where no work item runs"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_work_item_is_named_for_the_claimed_actions_it_does(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Rotating the CI token",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{document.id}/A1", f"{document.id}/A2"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _claims(session) == [
            (added.item.id, _block(session, document, "A1").id),
            (added.item.id, _block(session, document, "A2").id),
        ]
        assert _block(session, document, "A1").answer == "Pilot does it"

    def test_a_claimed_action_its_work_item_holds_has_no_handed_at(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """The action Pilot claimed was the person's, handed to them
        earlier; the work item added for it holds it, so it is Pilot's. The
        open action beside it stays theirs, as it was handed."""
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        handed = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
        for local_id in ("A1", "A2"):
            _block(session, document, local_id).handed_at = handed
        session.flush()

        _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Rotating the CI token",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{document.id}/A1"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        session.expire_all()
        assert _block(session, document, "A1").handed_at is None
        assert _block(session, document, "A2").handed_at == handed

    def test_a_work_item_is_named_for_an_open_action_of_an_item_of_pilots_own(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """D224: a claim names an action of an item a session of Pilot's own
        added, as one of a worker's document."""
        run = _brain(session, project, environment, "job")
        own = _bear(container, project, run, "document", "Cut-over", CUT_OVER)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Rotating the CI token",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{own.id}/A1", f"{own.id}/A2"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _claims(session) == [
            (added.item.id, _block(session, own, "A1").id),
            (added.item.id, _block(session, own, "A2").id),
        ]

    def test_a_retrys_work_item_names_the_block_again_the_earlier_kept(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)
        service = _starting(container, starts)

        def rotating(title: str) -> Item:
            return service.add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title=title,
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    claims=[f"{document.id}/A1"],
                ),
                TOOL_USE_ID,
            ).item

        first = rotating("Rotating the CI token and the runners")
        retry = rotating("Rotating the CI token")
        clear_after_commit_callbacks()

        a1 = _block(session, document, "A1").id
        assert sorted(_claims(session)) == sorted([(first.id, a1), (retry.id, a1)])
        assert session.execute(standing()).all() == [(a1, retry.id)]

    @pytest.mark.parametrize(
        ("claim", "refusal"),
        [
            pytest.param(
                "D1",
                InvalidOperationException,
                id="no-action",
            ),
            pytest.param("A9", RecordNotFoundException, id="no-block"),
        ],
    )
    def test_a_claim_the_record_refuses_starts_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        claim: str,
        refusal: type[Exception],
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(refusal):
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Rotating the CI token",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    claims=[f"{document.id}/{claim}"],
                ),
                TOOL_USE_ID,
            )

        assert session.scalars(select(Work)).all() == []
        assert _claims(session) == []
        assert _effects(session) == []

    def test_a_prose_item_takes_no_claims(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(kind="notice", title="Rotating", claims=[f"{document.id}/A1"]),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a notice item because a notice item takes no `claims`"
        )

    def test_a_work_item_is_named_for_the_blocks_it_researches_beside_its_claims(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Checking which hosts take the key",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                claims=[f"{document.id}/A1"],
                researches=[f"{document.id}/D1", f"{document.id}/A2"],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert _researches(session) == sorted(
            [
                (added.item.id, _block(session, document, "D1").id),
                (added.item.id, _block(session, document, "A2").id),
            ]
        )
        assert _claims(session) == [(added.item.id, _block(session, document, "A1").id)]
        assert _block(session, document, "D1").answer is None
        # DB 292: `add_item`'s naming is at its Work's `created_at`.
        assert set(
            session.scalars(
                select(ResearchAssignment.named_at).where(
                    ResearchAssignment.work_id == added.item.id
                )
            )
        ) == {session.get_one(Item, added.item.id).created_at}

    @pytest.mark.parametrize(
        ("research", "refusal"),
        [
            pytest.param("A1", InvalidOperationException, id="claimed"),
            pytest.param("D9", RecordNotFoundException, id="no-block"),
        ],
    )
    def test_a_research_the_record_refuses_starts_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
        research: str,
        refusal: type[Exception],
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(refusal):
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Checking which hosts take the key",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    claims=[f"{document.id}/A2"],
                    researches=[f"{document.id}/{research}"],
                ),
                TOOL_USE_ID,
            )

        assert session.scalars(select(Work)).all() == []
        assert _claims(session) == []
        assert _researches(session) == []
        assert _effects(session) == []

    def test_a_prose_item_takes_no_researches(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment, CUT_OVER)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice", title="Checking", researches=[f"{document.id}/D1"]
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a notice item because a notice item takes no `researches`"
        )
