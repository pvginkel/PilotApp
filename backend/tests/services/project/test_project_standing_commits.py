"""What a change of a project's standing moves, asks and announces once it commits, and the unattended flag switched off by a person (F151.1)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app.database import scoped_session
from app.engine.bus import (
    EngineEvent,
    ManifestChanged,
    ProjectChanged,
    TreeHashMoved,
    WorkMoved,
)
from app.engine.paths import TIMELINE, sha256_hex, tree_path
from app.exceptions import InvalidOperationException
from app.models import Document, Environment, Project, User
from app.models.reference import ProjectState, SessionState, TransitionKind
from app.services.container import ServiceContainer
from app.utils import after_commit as after_commit_module
from tests.services.project.support import (
    ADA,
    _make,
    _members,
    _pilot,
    _questions,
    _run,
    _standing,
    _transitions,
)

pytestmark = pytest.mark.usefixtures("store")


def _question(session: DbSession, project: Project) -> Document:
    """The project's one archive question's document."""
    (question,) = _questions(session, project)
    return session.get_one(Document, question.id)


def _published(document: Document) -> str:
    assert document.published_text is not None
    return document.published_text


@pytest.mark.usefixtures("person")
class TestTransition:
    @pytest.mark.parametrize("open_items", [0, 2])
    def test_a_finish_moves_its_question_and_the_timeline_to_its_last_hash(
        self,
        container: ServiceContainer,
        session: DbSession,
        engine_events: list[EngineEvent],
        environment: Environment,
        open_items: int,
    ) -> None:
        made = _make(
            container,
            name="Camp",
            autopilot=True,
            open_items=open_items,
            environment_id=environment.id,
        )
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().transition(
                ADA, made.id, TransitionKind.FINISHED
            )

        question = _question(session, made)
        timeline = tree_path(made, TIMELINE)
        moves = [event for event in engine_events if isinstance(event, TreeHashMoved)]
        assert moves[-1] == TreeHashMoved(
            timeline, container.view_service().timeline(made).hash
        )
        assert (
            TreeHashMoved(
                tree_path(made, question.path), sha256_hex(_published(question))
            )
            in moves
        )
        assert {move.path for move in moves} == {
            timeline,
            tree_path(made, question.path),
        }
        assert [
            event for event in engine_events if not isinstance(event, TreeHashMoved)
        ] == [ProjectChanged(made.id)]

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.PAUSED),
            ({"state": "open", "paused": True}, TransitionKind.RESUMED),
        ],
    )
    def test_a_pause_and_a_resume_move_the_project_and_no_timeline(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        """The pause is not in the store's tree (`timeline.json`)."""
        made = _make(container, name="Camp", **spec)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().transition(ADA, made.id, kind)

        assert engine_events == [ProjectChanged(made.id)]

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.PAUSED),
            ({"state": "open", "paused": True}, TransitionKind.RESUMED),
            ({"state": "open", "paused": True}, TransitionKind.FINISHED),
        ],
    )
    def test_a_pause_and_a_resume_move_the_held_work_items_reasons(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        engine_events: list[EngineEvent],
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        """Their lines read `held_reason`, the pause first (F26.1), and so
        do those of the work items whose nudge is owed (DB 232); a Chat's
        Session has no work item."""
        made = _make(container, name="Camp", **spec)
        held = _run(container, session, made, environment, SessionState.HELD)
        _run(container, session, made, environment, SessionState.HELD, "chat")
        _run(container, session, made, environment, SessionState.IDLE)
        owed = _run(container, session, made, environment, SessionState.IDLE)
        owed.nudge_owed_at = datetime.now(UTC)
        session.flush()
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().transition(ADA, made.id, kind)

        assert sorted(
            (event for event in engine_events if isinstance(event, WorkMoved)),
            key=lambda event: str(event.work_id),
        ) == sorted(
            [WorkMoved(made.id, held.id), WorkMoved(made.id, owed.id)],
            key=lambda event: str(event.work_id),
        )

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open", "paused": True}, TransitionKind.RESUMED),
            ({"state": "open"}, TransitionKind.PAUSED),
        ],
    )
    def test_a_pause_and_a_resume_ask_the_gate_again_once_they_commit(
        self,
        container: ServiceContainer,
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        """F141.5: the resume lets the held starts go on; and either turns
        their Holds to the reason the gate then reads (DB 362)."""
        made = _make(container, name="Camp", **spec)
        starts = container.session_start_service()
        after_commit_module.clear_after_commit_callbacks()
        try:
            container.project_service().transition(ADA, made.id, kind)

            assert starts.release_held in after_commit_module._callbacks.get()
        finally:
            after_commit_module.clear_after_commit_callbacks()

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open", "autopilot": True}, TransitionKind.AUTOPILOT_OFF),
            ({"state": "open", "paused": True}, TransitionKind.AUTOPILOT_ON),
        ],
    )
    def test_a_change_that_keeps_the_pause_asks_the_gate_nothing(
        self,
        container: ServiceContainer,
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        starts = container.session_start_service()
        after_commit_module.clear_after_commit_callbacks()
        try:
            container.project_service().transition(ADA, made.id, kind)

            assert starts.release_held not in after_commit_module._callbacks.get()
        finally:
            after_commit_module.clear_after_commit_callbacks()

    def test_a_project_brought_back_asks_the_gate_again_once_it_commits(
        self, container: ServiceContainer
    ) -> None:
        """A Session of its that is owed its nudge is held again by what
        withholds it, its pause here (DB Usage, Hold)."""
        made = _make(container, name="Camp", state="open", paused=True, archived=True)
        starts = container.session_start_service()
        after_commit_module.clear_after_commit_callbacks()
        try:
            container.project_service().transition(
                ADA, made.id, TransitionKind.BROUGHT_BACK
            )

            assert starts.release_held in after_commit_module._callbacks.get()
        finally:
            after_commit_module.clear_after_commit_callbacks()

    @pytest.mark.parametrize(
        ("spec", "kind", "nudged"),
        [
            ({"state": "open", "paused": True}, TransitionKind.RESUMED, True),
            ({"state": "open"}, TransitionKind.PAUSED, False),
        ],
    )
    def test_a_resume_sends_the_nudges_owed_once_it_commits(
        self,
        container: ServiceContainer,
        spec: dict[str, Any],
        kind: TransitionKind,
        nudged: bool,
    ) -> None:
        """F141.3: a run found ended under the pause is nudged at the
        resume (DB 232)."""
        made = _make(container, name="Camp", **spec)
        starts = container.session_start_service()
        after_commit_module.clear_after_commit_callbacks()
        try:
            container.project_service().transition(ADA, made.id, kind)

            callbacks = after_commit_module._callbacks.get()
            assert (starts.send_nudges in callbacks) is nudged
        finally:
            after_commit_module.clear_after_commit_callbacks()

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open", "autopilot": True}, TransitionKind.AUTOPILOT_OFF),
            ({"state": "open", "paused": True}, TransitionKind.AUTOPILOT_ON),
            (
                {"state": "open", "paused": True, "archived": True},
                TransitionKind.BROUGHT_BACK,
            ),
        ],
    )
    def test_a_change_that_keeps_the_pause_moves_no_held_work_item(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        engine_events: list[EngineEvent],
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        _run(container, session, made, environment, SessionState.HELD)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().transition(ADA, made.id, kind)

        assert not [event for event in engine_events if isinstance(event, WorkMoved)]

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.ARCHIVED),
            ({"state": "draft", "archived": True}, TransitionKind.BROUGHT_BACK),
        ],
    )
    def test_archive_and_bring_back_announce_the_manifest_once_committed(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().transition(ADA, made.id, kind)
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(
                tree_path(made, TIMELINE),
                container.view_service().timeline(made).hash,
            ),
            ProjectChanged(made.id),
            ManifestChanged(),
        ]

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.FINISHED),
            ({"state": "finished"}, TransitionKind.REOPENED),
            ({"state": "open"}, TransitionKind.AUTOPILOT_ON),
            ({"state": "open", "autopilot": True}, TransitionKind.AUTOPILOT_OFF),
        ],
    )
    def test_no_other_transition_announces_the_manifest(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().transition(ADA, made.id, kind)

        assert ProjectChanged(made.id) in engine_events
        assert ManifestChanged() not in engine_events

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"archived": True}, TransitionKind.ARCHIVED),
            ({"state": "open"}, TransitionKind.BROUGHT_BACK),
        ],
    )
    def test_a_refused_archive_or_bring_back_announces_nothing(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        with scoped_session(container):
            pass
        engine_events.clear()

        with pytest.raises(InvalidOperationException), scoped_session(container):
            container.project_service().transition(ADA, made.id, kind)

        assert engine_events == []

    def test_a_rolled_back_archive_announces_nothing(
        self, container: ServiceContainer, engine_events: list[EngineEvent]
    ) -> None:
        made = _make(container, name="Camp")
        with scoped_session(container):
            pass
        engine_events.clear()

        with pytest.raises(RuntimeError), scoped_session(container):
            container.project_service().transition(
                ADA, made.id, TransitionKind.ARCHIVED
            )
            raise RuntimeError("the transaction fails after the archive")

        assert engine_events == []
        assert container.project_service().head(ADA, made.id).project.archived is False


@pytest.mark.usefixtures("person")
class TestTakeOver:
    """The unattended flag switched off by a person, from the menu or with
    their Create, Finish or Reopen; Pilot's own leave it on (F151.1; DB
    340)."""

    @pytest.mark.parametrize(
        "spec",
        [
            {"state": "draft"},
            {"state": "open", "autopilot": True, "paused": True},
            {"state": "finished"},
        ],
        ids=["draft", "open", "finished"],
    )
    def test_the_take_over_switches_the_flag_off_and_nothing_else(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        spec: dict[str, Any],
    ) -> None:
        made = _make(container, name="Camp", unattended=True, **spec)
        before = _transitions(session, made)
        kept = (_standing(made), made.paused, _members(session, made))
        started = datetime.now(UTC)

        container.project_service().transition(
            ADA, made.id, TransitionKind.UNATTENDED_OFF
        )

        ((written, at, by),) = _transitions(session, made)[len(before) :]
        assert (written, by) == (TransitionKind.UNATTENDED_OFF, person.id)
        assert started <= at <= datetime.now(UTC)
        assert made.unattended is False
        assert (_standing(made), made.paused, _members(session, made)) == kept

    def test_the_take_over_moves_the_head_and_not_the_timeline(
        self, container: ServiceContainer, engine_events: list[EngineEvent]
    ) -> None:
        """The flag is not in the store's tree."""
        made = _make(container, name="Camp", unattended=True)
        with scoped_session(container):
            pass
        engine_events.clear()

        with scoped_session(container):
            container.project_service().transition(
                ADA, made.id, TransitionKind.UNATTENDED_OFF
            )

        assert engine_events == [ProjectChanged(made.id)]

    def test_a_persons_finish_takes_it_over_last_at_its_instant_and_asks_to_archive(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(
            container, name="Camp", unattended=True, autopilot=True, paused=True
        )
        before = _transitions(session, made)

        container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)

        written = _transitions(session, made)[len(before) :]
        assert written == [
            (kind, written[0][1], person.id)
            for kind in (
                TransitionKind.FINISHED,
                TransitionKind.AUTOPILOT_OFF,
                TransitionKind.RESUMED,
                TransitionKind.UNATTENDED_OFF,
            )
        ]
        assert (made.state_code, made.unattended) == (ProjectState.FINISHED, False)
        assert len(_questions(session, made)) == 1

    def test_a_persons_reopen_takes_it_over_at_its_instant(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        made = _make(container, name="Camp", state="finished", unattended=True)
        before = _transitions(session, made)

        container.project_service().transition(ADA, made.id, TransitionKind.REOPENED)

        written = _transitions(session, made)[len(before) :]
        assert written == [
            (TransitionKind.REOPENED, written[0][1], person.id),
            (TransitionKind.UNATTENDED_OFF, written[0][1], person.id),
        ]
        assert (made.state_code, made.unattended) == (ProjectState.OPEN, False)

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.ARCHIVED),
            ({"state": "open", "archived": True}, TransitionKind.BROUGHT_BACK),
            ({"state": "open"}, TransitionKind.AUTOPILOT_ON),
            ({"state": "open"}, TransitionKind.PAUSED),
        ],
    )
    def test_no_other_transition_of_a_person_takes_it_over(
        self,
        container: ServiceContainer,
        session: DbSession,
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp", unattended=True, **spec)
        before = _transitions(session, made)

        container.project_service().transition(ADA, made.id, kind)

        assert [kind for kind, _, _ in _transitions(session, made)[len(before) :]] == [
            kind
        ]
        assert made.unattended is True

    @pytest.mark.parametrize("archive", [False, True], ids=["finish", "and-archive"])
    def test_pilots_finish_leaves_it_on(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        archive: bool,
    ) -> None:
        made = _make(container, name="Camp", unattended=True)
        pilot = _pilot(session)
        before = _transitions(session, made)

        if archive:
            container.project_service().finish_and_archive(pilot, person, made.id)
        else:
            container.project_service().transition_as(
                pilot, made.id, TransitionKind.FINISHED
            )

        written = [kind for kind, _, _ in _transitions(session, made)[len(before) :]]
        assert TransitionKind.UNATTENDED_OFF not in written
        assert (made.state_code, made.unattended) == (ProjectState.FINISHED, True)
