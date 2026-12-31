"""`pilot-store`'s `add_item` of a work item (TD §4.5, F86): its start, and the adds it refuses."""

import json
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.engine.paths import TIMELINE, tree_path
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Environment, Item, Project, Turn, Work
from app.models.reference import EffectKind, ProjectState, SessionState
from app.schemas.timeline_work import HeldReason
from app.services.container import ServiceContainer
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.session_scope import GRANTS_FILE
from app.services.session_start_service import SessionStartService
from app.services.start_gate import Held
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    BRIEF,
    DUE,
    ELSEWHERE,
    LINK,
    REPO,
    TOOL_USE_ID,
    _added,
    _admitted,
    _brain,
    _effects,
    _opened,
    _plan_task,
    _starting,
)
from tests.support.agents import no_answer, unanswered
from tests.support.fake_controller import ControllerClient, ServedFakeController
from tests.support.fake_sidecar import STORE_ENVIRONMENT_ID
from tests.support.grants import (
    GRANTS_OFF,
    GRANTS_ON,
    granted,
    grants_file,
    put_grants,
    store_grants,
)
from tests.support.starts import configured_starts
from tests.support.supervisor import Supervise


class TestPilotStoreServiceAddWork:
    @pytest.fixture(autouse=True)
    def grants(
        self, controller_client: ControllerClient, fake_controller: ServedFakeController
    ) -> None:
        """The store's checkout holds its grants file."""
        store_grants(fake_controller)

    def test_a_work_item_is_started_on_add_its_brief_followed_by_pilots_trailer(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        opened = _opened(session, project)
        opened.autopilot = True
        session.add(_plan_task(opened, "badge"))
        container.document_service().bear_handbook(opened, "Badges are round.\n")
        run = _brain(session, opened, environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
                step="badge",
                agent="reviewer",
                model="sonnet",
                reasoning_effort="high",
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        work = session.get_one(Work, added.item.id)
        started = session.get_one(models.Session, added.item.id)
        assert (added.path, added.state, added.held) == (None, "starting", None)
        assert (added.item.kind_code, added.item.title, added.item.plan_task_id) == (
            "work",
            "Renaming the badge",
            "badge",
        )
        assert (work.repo, work.autopilot, work.brief) == (REPO, True, BRIEF)
        assert (
            started.state_code,
            started.cwd,
            started.agent,
            started.model,
            started.reasoning_effort,
        ) == (SessionState.STARTING, "/work/Example", "reviewer", "sonnet", "high")
        [turn] = session.scalars(select(Turn).where(Turn.session_id == started.id))
        assert turn.message == (
            "Rename the badge.\n\n"
            "From Pilot:\n"
            '- This work item serves plan task badge "The camp": write `step: badge`'
            " into the front matter of every document you register.\n"
            "- Auto pilot is on, and these grants hold for this session:\n"
            f"{granted(GRANTS_ON, 'pilot/camp/badge')}\n"
            f"- {LINK}\n"
            "- The project's handbook:\n"
            "Badges are round.\n"
        )
        assert added.line.label == "Work · Renaming the badge"
        [effect] = _effects(session)
        assert (effect.kind_code, effect.item_id) == (EffectKind.ADDED, added.item.id)

    def test_its_brief_is_kept_as_given_in_a_read_only_file_its_row_names(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 652: the brain's text whole, with no trailer, where its first
        Turn's message has the brief cut at its end and the trailer after."""
        opened = _opened(session, project)
        run = _brain(session, opened, environment)
        brief = "Rename the badge.\n\nKeep its colour.\n\n"

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=brief,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert session.get_one(Work, added.item.id).brief == brief
        [turn] = session.scalars(select(Turn).where(Turn.session_id == added.item.id))
        assert turn.message.startswith("Rename the badge.\n\nKeep its colour.\n\nFrom")
        path = f"briefs/{added.item.seq}-renaming-the-badge.md"
        tree = container.tree_service()
        assert tree.read(tree_path(opened, path)).content == brief.encode()
        [row] = [
            item
            for item in json.loads(tree.read(tree_path(opened, TIMELINE)).content)[
                "items"
            ]
            if item["id"] == str(added.item.id)
        ]
        assert row["brief"] == path

    def test_one_that_serves_no_task_takes_its_branch_from_its_title(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        [turn] = session.scalars(select(Turn).where(Turn.session_id == added.item.id))
        assert turn.message == (
            "Rename the badge.\n\n"
            "From Pilot:\n"
            "- Auto pilot is off, and these grants hold for this session:\n"
            f"{granted(GRANTS_OFF, 'pilot/camp/renaming-the-badge')}\n"
            f"- {LINK}"
        )

    def test_the_grants_are_the_stores_as_its_checkout_holds_them_at_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)
        service = _starting(container, starts)
        work = _added(
            kind="work", title="The badge", repo=REPO, cwd="/work/Example", brief=BRIEF
        )
        service.add_item(_admitted(run), work, TOOL_USE_ID)
        put_grants(
            fake_controller, grants_file(off="Ask before `pilot/<project>/<task>`.")
        )

        later = service.add_item(_admitted(run), work, "toolu_02")
        clear_after_commit_callbacks()

        [turn] = session.scalars(select(Turn).where(Turn.session_id == later.item.id))
        assert turn.message.endswith(
            "- Auto pilot is off, and these grants hold for this session:\n"
            "Ask before `pilot/camp/the-badge`.\n"
            f"- {LINK}"
        )

    def test_a_grants_file_the_controller_cannot_read_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.remove_file(STORE_ENVIRONMENT_ID, GRANTS_FILE)
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(ControllerProblem) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message.startswith(
            f"Cannot read {GRANTS_FILE} in environment {STORE_ENVIRONMENT_ID} because"
            " external service failed: the controller answered 404 not-found:"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_store_the_controller_cannot_read_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.unreadable(STORE_ENVIRONMENT_ID)
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(ControllerProblem) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert (
            refused.value.problem_type is ControllerProblemType.ENVIRONMENT_UNREADABLE
        )
        assert session.scalars(select(Item)).all() == []

    def test_a_controller_that_does_not_answer_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        controller_outage: ControllerOutage,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.outage()
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(ControllerUnreachable):
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert controller_outage.holds
        assert session.scalars(select(Item)).all() == []

    @no_answer
    def test_grants_that_agents_does_not_answer_for_refuse_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_outage: ControllerOutage,
        project: Project,
        environment: Environment,
        arrived: bool,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)

        with (
            unanswered(container, "read_file", arrived=arrived) as asked,
            pytest.raises(ControllerUnreachable),
        ):
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert asked == [(STORE_ENVIRONMENT_ID, GRANTS_FILE)]
        assert controller_outage.holds
        assert session.scalars(select(Item)).all() == []

    def test_a_grants_file_without_the_workers_section_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        put_grants(fake_controller, "# The grants\n\n## The table\n\n- reads\n")
        run = _brain(session, _opened(session, project), environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            f"Cannot add a work item because the store's {GRANTS_FILE} holds no"
            " section `## In a worker's brief`, where a work item's grants text is"
            " read from"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    @pytest.mark.parametrize(
        ("autopilot", "label"), [(True, "Auto pilot on:"), (False, "Auto pilot off:")]
    )
    def test_a_section_without_the_switchs_block_refuses_the_add(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        autopilot: bool,
        label: str,
    ) -> None:
        # The file holds the other position's block alone.
        put_grants(
            fake_controller,
            grants_file(
                on=None if autopilot else GRANTS_ON,
                off=GRANTS_OFF if autopilot else None,
            ),
        )
        opened = _opened(session, project)
        opened.autopilot = autopilot
        run = _brain(session, opened, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a work item because the section `## In a worker's brief` of"
            f" the store's {GRANTS_FILE} holds no text block under `{label}`, the"
            " grants text the project's switch selects"
        )
        assert session.scalars(select(Item)).all() == []
        assert _effects(session) == []

    def test_a_title_that_names_no_branch_is_refused_where_it_serves_no_task(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        opened = _opened(session, project)
        session.add(_plan_task(opened, "badge"))
        run = _brain(session, opened, environment)
        service = _starting(container, starts)
        work = {
            "kind": "work",
            "title": "?!",
            "repo": REPO,
            "cwd": "/w",
            "brief": BRIEF,
        }

        with pytest.raises(InvalidOperationException) as refused:
            service.add_item(_admitted(run), _added(**work), TOOL_USE_ID)

        assert refused.value.message == (
            "Cannot add a work item because its title holds no letter or digit to"
            " name its topic branch by, and it serves no task: give it a title in"
            " words, or its `step`"
        )
        assert session.scalars(select(Item)).all() == []
        served = service.add_item(
            _admitted(run), _added(**work, step="badge"), TOOL_USE_ID
        )
        clear_after_commit_callbacks()
        [turn] = session.scalars(select(Turn).where(Turn.session_id == served.item.id))
        assert "`pilot/camp/badge`" in turn.message

    def test_with_no_controller_configured_the_add_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        supervise: Supervise,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, _opened(session, project), environment)
        unconfigured = configured_starts(
            container, supervise, controller_configured=False
        )

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, unconfigured).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot place a work item because no controller is configured"
        )
        assert session.scalars(select(Item)).all() == []

    @pytest.mark.parametrize(
        ("paused", "reason"),
        [(True, HeldReason.PAUSED), (False, HeldReason.CONTROLLER_UNREACHABLE)],
    )
    def test_a_start_the_gate_holds_answers_held_and_why(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        controller_outage: ControllerOutage,
        project: Project,
        environment: Environment,
        paused: bool,
        reason: HeldReason,
    ) -> None:
        project.paused = paused
        session.flush()
        if not paused:
            controller_outage.call_unanswered()
        run = _brain(session, project, environment)

        added = _starting(container, starts).add_item(
            _admitted(run),
            _added(
                kind="work",
                title="Renaming the badge",
                repo=REPO,
                cwd="/work/Example",
                brief=BRIEF,
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        assert (added.state, added.held) == ("held", Held(reason))
        assert session.get_one(models.Session, added.item.id).state_code == (
            SessionState.HELD
        )

    def test_a_start_held_for_the_slot_answers_its_count(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        service = _starting(container, starts)
        work = _added(
            kind="work",
            title="Renaming the badge",
            repo=REPO,
            cwd="/work/Example",
            brief=BRIEF,
        )
        service.add_item(_admitted(run), work, TOOL_USE_ID)

        added = service.add_item(_admitted(run), work, TOOL_USE_ID)
        clear_after_commit_callbacks()

        assert (added.state, added.held) == ("held", Held(HeldReason.SLOT, 1))

    @pytest.mark.parametrize(
        ("fields", "cause"),
        [
            pytest.param(
                {"title": "Renaming the badge", "repo": REPO},
                "a work item needs `cwd`, `brief`",
                id="missing",
            ),
            pytest.param(
                {"title": "Renaming the badge", "repo": REPO, "brief": BRIEF},
                "a work item needs `cwd`",
                id="no-cwd",
            ),
            pytest.param(
                {
                    "title": "Renaming the badge",
                    "repo": REPO,
                    "cwd": "/work/Example",
                    "brief": BRIEF,
                    "markdown": "Rename it.\n",
                    "urgent": True,
                },
                "a work item takes no `markdown`, `urgent`",
                id="prose-fields",
            ),
            pytest.param(
                {
                    "title": "Renaming the badge",
                    "repo": REPO,
                    "cwd": "/work/Example",
                    "brief": BRIEF,
                    "due_at": DUE,
                },
                "a work item takes no `due_at`",
                id="wait-fields",
            ),
            pytest.param(
                {"title": "Renaming the badge", "cwd": "/work/Example", "brief": BRIEF},
                "a work item names exactly one of `repo` and `environment`",
                id="no-placement",
            ),
            pytest.param(
                {
                    "title": "Renaming the badge",
                    "repo": REPO,
                    "environment": ELSEWHERE,
                    "cwd": "/work/Example",
                    "brief": BRIEF,
                },
                "a work item names exactly one of `repo` and `environment`",
                id="two-placements",
            ),
        ],
    )
    def test_a_work_item_short_of_what_it_needs_or_with_another_kinds_field_is_refused(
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

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run), _added(kind="work", **fields), TOOL_USE_ID
            )

        assert refused.value.message == f"Cannot add a work item because {cause}"
        assert session.scalars(select(Item)).all() == []

    def test_a_task_not_in_the_plan_is_not_found_and_nothing_started(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                    step="nowhere",
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == f"Plan task {project.id}/nowhere was not found"
        assert session.scalars(select(Item)).all() == []

    def test_a_finished_project_refuses_the_start(
        self,
        session: DbSession,
        container: ServiceContainer,
        starts: SessionStartService,
        project: Project,
        environment: Environment,
    ) -> None:
        _opened(session, project).state_code = ProjectState.FINISHED
        session.flush()
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _starting(container, starts).add_item(
                _admitted(run),
                _added(
                    kind="work",
                    title="Renaming the badge",
                    repo=REPO,
                    cwd="/work/Example",
                    brief=BRIEF,
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            f"Cannot place a work item of {REPO} because its project is finished"
        )
        assert _effects(session) == []
