"""What a project's finish, archive and reopen close, stop and hand, and the transitions its standing refuses."""

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Chat, Environment, Item, User
from app.models.reference import (
    CloseCause,
    ProjectState,
    RecordKind,
    SessionState,
    TransitionKind,
)
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.handing import sides
from app.services.project_draft import ADOPTED_REFUSAL, ARCHIVED_REFUSAL
from app.services.session_record_service import read_records
from app.services.supervisor import LoopHandle
from app.utils import after_commit as after_commit_module
from tests.services.project.support import (
    ADA,
    NEWCOMER,
    _adopted,
    _chat,
    _last_record,
    _make,
    _run,
    _standing,
    _transitions,
)
from tests.support.working_on import Camp

pytestmark = pytest.mark.usefixtures("store")


_PITCH = """# Where do we pitch?

```question id=Q1
```
"""


_CUT_OVER = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```

```action id=A2
```
"""


"""An action the pass claimed beside one that waits on the person."""


@pytest.mark.usefixtures("person")
class TestTransition:
    def test_finish_closes_the_open_items_at_its_instant(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(
            container, name="Camp", open_items=2, environment_id=environment.id
        )
        service = container.project_service()

        service.transition(ADA, made.id, TransitionKind.FINISHED)

        ((_, at, _),) = [
            transition
            for transition in _transitions(session, made)
            if transition[0] is TransitionKind.FINISHED
        ]
        items = session.scalars(
            select(Item).where(
                Item.project_id == made.id,
                Item.kind_code.not_in(["opening", "archive_question"]),
            )
        )
        assert [
            (item.done_at, item.done_cause_code, item.done_by_user_id) for item in items
        ] == [(at, "finished", person.id)] * 2
        assert service.head(ADA, made.id).open_items == 1

    @pytest.mark.parametrize("kind", [TransitionKind.FINISHED, TransitionKind.ARCHIVED])
    def test_finish_and_archive_stop_every_running_starting_or_held_session(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp")
        stopping = [
            _run(container, session, made, environment, state)
            for state in (
                SessionState.RUNNING,
                SessionState.STARTING,
                SessionState.HELD,
            )
        ]
        stopping.append(
            _run(container, session, made, environment, SessionState.RUNNING, "chat")
        )
        idle = _run(container, session, made, environment, SessionState.IDLE)

        container.project_service().transition(ADA, made.id, kind)

        ((_, at, _),) = [
            transition
            for transition in _transitions(session, made)
            if transition[0] is kind
        ]
        assert [
            (run.state_code, run.stopped_at, run.stopped_by_user_id) for run in stopping
        ] == [(SessionState.STOPPED, at, person.id)] * 4
        assert idle.state_code is SessionState.IDLE

    def test_archive_hands_the_blocks_of_the_pass_it_stops_at_the_archive(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        camp = Camp(container, session)
        writer = camp.worker()
        pitch = camp.registered(writer, _PITCH)
        camp.ended(writer)
        job = camp.job_after(writer)
        asked = camp.block(pitch, "Q1")
        assert asked.id in sides(session, camp.project.id).pilots

        container.project_service().transition(
            ADA, camp.project.id, TransitionKind.ARCHIVED
        )

        ((_, at, _),) = [
            transition
            for transition in _transitions(session, camp.project)
            if transition[0] is TransitionKind.ARCHIVED
        ]
        assert job.state_code is SessionState.STOPPED
        assert asked.id not in sides(session, camp.project.id).pilots
        assert asked.handed_at == at

    def test_archive_hands_the_block_the_run_it_stops_held_at_the_archive(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        camp = Camp(container, session)
        writer = camp.worker()
        cut_over = camp.registered(writer, _CUT_OVER)
        camp.ended(writer)
        camp.ended(camp.job_after(writer))
        camp.claim(cut_over, "A1", camp.worker(conversation="conversation-2"))
        claimed, beside = camp.block(cut_over, "A1"), camp.block(cut_over, "A2")
        assert sides(session, camp.project.id).pilots == {claimed.id}

        container.project_service().transition(
            ADA, camp.project.id, TransitionKind.ARCHIVED
        )

        ((_, at, _),) = [
            transition
            for transition in _transitions(session, camp.project)
            if transition[0] is TransitionKind.ARCHIVED
        ]
        assert (claimed.handed_at, beside.handed_at) == (at, None)

    def test_finish_hands_no_block_of_the_items_it_closes(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        camp = Camp(container, session)
        writer = camp.worker()
        pitch = camp.registered(writer, _PITCH)
        camp.ended(writer)
        camp.job_after(writer)
        asked = camp.block(pitch, "Q1")

        container.project_service().transition(
            ADA, camp.project.id, TransitionKind.FINISHED
        )

        assert pitch.done_cause_code == "finished"
        assert asked.handed_at is None

    def test_finish_closes_the_open_chat_finished_its_close_its_last_record(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        chat = _chat(container, session, made, environment, SessionState.IDLE)

        container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)

        ((_, at, _),) = [
            transition
            for transition in _transitions(session, made)
            if transition[0] is TransitionKind.FINISHED
        ]
        row = session.get_one(Chat, chat.id, populate_existing=True)
        assert (row.closed_at, row.close_cause_code) == (at, CloseCause.FINISHED)
        assert chat.state_code is SessionState.IDLE
        assert _last_record(session, chat) == (
            RecordKind.SERVER,
            {"type": CLOSED, "cause": "finished"},
        )

    def test_finish_closes_a_running_chat_it_stops_leaving_its_close_to_the_turns_end(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp")
        chat = _chat(container, session, made, environment, SessionState.RUNNING)

        container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)

        row = session.get_one(Chat, chat.id, populate_existing=True)
        assert row.close_cause_code is CloseCause.FINISHED
        assert (chat.state_code, chat.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert read_records(session, chat.id, limit=10) == []
        assert {type(c).__name__ for c in after_commit_module._callbacks.get()} >= {
            "_InterruptStart"
        }

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.HELD])
    def test_reopen_stops_the_finished_projects_chat_and_closes_it_reopened(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
        state: SessionState,
    ) -> None:
        made = _make(container, name="Camp", state="finished")
        chat = _chat(container, session, made, environment, state)

        container.project_service().transition(ADA, made.id, TransitionKind.REOPENED)

        ((_, at, _),) = [
            transition
            for transition in _transitions(session, made)
            if transition[0] is TransitionKind.REOPENED
        ]
        row = session.get_one(Chat, chat.id, populate_existing=True)
        assert (row.closed_at, row.close_cause_code) == (at, CloseCause.REOPENED)
        assert (chat.state_code, chat.stopped_at, chat.stopped_by_user_id) == (
            SessionState.STOPPED,
            at,
            person.id,
        )
        # A held start's turn ends at the stop, so the close stands now; a
        # running one's end writes it after the interrupt's records.
        closed = (RecordKind.SERVER, {"type": CLOSED, "cause": "reopened"})
        if state is SessionState.HELD:
            assert _last_record(session, chat) == closed
        else:
            assert read_records(session, chat.id, limit=10) == []

    @pytest.mark.parametrize("state", [SessionState.IDLE, SessionState.RUNNING])
    def test_archive_closes_the_open_chat_archived_after_stopping_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
        state: SessionState,
    ) -> None:
        """An idle chat's close is its last record now; a running one's turn
        is stopped, its close's record left to the turn's end (F128.1; DB
        decision 60, assertion 245)."""
        made = _make(container, name="Camp")
        chat = _chat(container, session, made, environment, state)

        container.project_service().transition(ADA, made.id, TransitionKind.ARCHIVED)

        ((_, at, _),) = [
            transition
            for transition in _transitions(session, made)
            if transition[0] is TransitionKind.ARCHIVED
        ]
        row = session.get_one(Chat, chat.id, populate_existing=True)
        assert (row.closed_at, row.close_cause_code) == (at, CloseCause.ARCHIVED)
        if state is SessionState.IDLE:
            assert chat.state_code is SessionState.IDLE
            assert _last_record(session, chat) == (
                RecordKind.SERVER,
                {"type": CLOSED, "cause": "archived"},
            )
        else:
            assert (chat.state_code, chat.stopped_by_user_id) == (
                SessionState.STOPPED,
                person.id,
            )
            assert read_records(session, chat.id, limit=10) == []

    @pytest.mark.parametrize(
        ("spec", "kind"),
        [
            ({"state": "open"}, TransitionKind.PAUSED),
            ({"state": "open"}, TransitionKind.AUTOPILOT_ON),
            ({"state": "open", "archived": True}, TransitionKind.BROUGHT_BACK),
        ],
    )
    def test_no_other_transition_closes_the_chat(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        spec: dict[str, Any],
        kind: TransitionKind,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        chat = _chat(container, session, made, environment, SessionState.IDLE)

        container.project_service().transition(ADA, made.id, kind)

        assert session.get_one(Chat, chat.id, populate_existing=True).closed_at is None
        assert read_records(session, chat.id, limit=10) == []

    def test_finishs_resume_opens_no_held_start_of_the_finished_project(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
    ) -> None:
        made = _make(container, name="Camp", paused=True)
        held = _run(container, session, made, environment, SessionState.HELD)

        container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)
        container.session_start_service().release(LoopHandle("start:held"))

        assert held.state_code is SessionState.STOPPED
        assert made.paused is False

    def test_finish_closes_the_stopped_work_items_with_the_other_open_items(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        made = _make(
            container, name="Camp", open_items=1, environment_id=environment.id
        )
        run = _run(container, session, made, environment, SessionState.RUNNING)

        container.project_service().transition(ADA, made.id, TransitionKind.FINISHED)

        item = session.get_one(Item, run.id)
        assert (item.done_cause_code, item.done_by_user_id) == ("finished", person.id)
        assert item.done_at == run.stopped_at

    def test_reopen_leaves_auto_pilot_off(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp", autopilot=True)
        service = container.project_service()
        service.transition(ADA, made.id, TransitionKind.FINISHED)
        before = _transitions(session, made)

        service.transition(ADA, made.id, TransitionKind.REOPENED)

        assert [kind for kind, _, _ in _transitions(session, made)[len(before) :]] == [
            TransitionKind.REOPENED
        ]
        assert _standing(made) == (ProjectState.OPEN, False, False)

    def test_the_timeline_carries_the_new_standing(
        self, container: ServiceContainer
    ) -> None:
        made = _make(container, name="Camp", autopilot=True)
        service = container.project_service()

        service.transition(ADA, made.id, TransitionKind.FINISHED)
        service.transition(ADA, made.id, TransitionKind.ARCHIVED)

        timeline = json.loads(container.view_service().timeline(made).text)
        assert {
            key: timeline["project"][key] for key in ("state", "archived", "autopilot")
        } == {"state": "finished", "archived": True, "autopilot": False}

    @pytest.mark.parametrize(
        ("spec", "kind", "cause"),
        [
            ({"state": "draft"}, TransitionKind.FINISHED, "it is a draft"),
            ({"state": "finished"}, TransitionKind.FINISHED, "it is finished already"),
            ({"state": "draft"}, TransitionKind.REOPENED, "it is not finished"),
            ({"state": "open"}, TransitionKind.REOPENED, "it is not finished"),
            ({"state": "open"}, TransitionKind.BROUGHT_BACK, "it is not archived"),
            ({"state": "draft"}, TransitionKind.AUTOPILOT_ON, "it is a draft"),
            ({"state": "finished"}, TransitionKind.AUTOPILOT_ON, "it is finished"),
            (
                {"state": "open", "autopilot": True},
                TransitionKind.AUTOPILOT_ON,
                "auto pilot is on already",
            ),
            (
                {"state": "open"},
                TransitionKind.AUTOPILOT_OFF,
                "auto pilot is off already",
            ),
            ({"archived": True}, TransitionKind.ARCHIVED, ARCHIVED_REFUSAL),
            ({"archived": True}, TransitionKind.FINISHED, ARCHIVED_REFUSAL),
            (
                {"state": "finished", "archived": True},
                TransitionKind.REOPENED,
                ARCHIVED_REFUSAL,
            ),
            ({"archived": True}, TransitionKind.AUTOPILOT_ON, ARCHIVED_REFUSAL),
            (
                {"autopilot": True, "archived": True},
                TransitionKind.AUTOPILOT_OFF,
                ARCHIVED_REFUSAL,
            ),
            ({"state": "draft"}, TransitionKind.PAUSED, "it is a draft"),
            ({"state": "finished"}, TransitionKind.PAUSED, "it is finished"),
            (
                {"state": "open", "paused": True},
                TransitionKind.PAUSED,
                "it is paused already",
            ),
            ({"state": "open"}, TransitionKind.RESUMED, "it is not paused"),
            ({"state": "finished"}, TransitionKind.RESUMED, "it is not paused"),
            ({"state": "draft"}, TransitionKind.RESUMED, "it is not paused"),
            ({"archived": True}, TransitionKind.PAUSED, ARCHIVED_REFUSAL),
            (
                {"paused": True, "archived": True},
                TransitionKind.RESUMED,
                ARCHIVED_REFUSAL,
            ),
            ({"state": "open"}, TransitionKind.UNATTENDED_OFF, "it is not unattended"),
            (
                {"state": "draft", "unattended": True, "archived": True},
                TransitionKind.UNATTENDED_OFF,
                ARCHIVED_REFUSAL,
            ),
        ],
    )
    def test_a_transition_its_standing_does_not_allow_is_refused(
        self,
        container: ServiceContainer,
        session: DbSession,
        spec: dict[str, Any],
        kind: TransitionKind,
        cause: str,
    ) -> None:
        made = _make(container, name="Camp", **spec)
        before = (_transitions(session, made), _standing(made))

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition(ADA, made.id, kind)

        assert refused.value.cause == cause
        assert (_transitions(session, made), _standing(made)) == before
        assert made.paused is spec.get("paused", False)

    @pytest.mark.parametrize("kind", list(TransitionKind))
    def test_no_transition_is_taken_on_an_adopted_project(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        service_user: User,
        kind: TransitionKind,
    ) -> None:
        """DB 170: nothing follows the one it is born with, Bring back
        included."""
        adopted = _adopted(container)
        before = (_transitions(session, adopted), _standing(adopted))

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition(ADA, adopted.id, kind)

        assert refused.value.cause == ADOPTED_REFUSAL
        assert (_transitions(session, adopted), _standing(adopted)) == before
        assert [kind for kind, _, _ in before[0]] == [TransitionKind.ADOPTED]

    def test_bring_back_of_an_adopted_project_says_why(
        self, container: ServiceContainer, person: User, service_user: User
    ) -> None:
        adopted = _adopted(container)

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition(
                ADA, adopted.id, TransitionKind.BROUGHT_BACK
            )

        assert refused.value.message == (
            "Cannot bring back The first menus because it is adopted, and an adopted"
            " project stays as it was born"
        )

    @pytest.mark.parametrize(
        "spec", [{"state": "draft"}, {"state": "open"}, {"archived": True}]
    )
    def test_no_project_is_adopted_after_its_birth(
        self, container: ServiceContainer, session: DbSession, spec: dict[str, Any]
    ) -> None:
        made = _make(container, name="Camp", **spec)
        before = (_transitions(session, made), _standing(made))

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition(ADA, made.id, TransitionKind.ADOPTED)

        assert refused.value.message == (
            "Cannot adopt Camp because a project is adopted at its birth alone"
        )
        assert (_transitions(session, made), _standing(made)) == before

    @pytest.mark.parametrize(
        "spec",
        [
            {"state": "draft"},
            {"state": "open"},
            {"state": "finished"},
            {"archived": True},
            {"state": "draft", "unattended": True},
        ],
    )
    def test_no_person_turns_the_unattended_flag_on(
        self, container: ServiceContainer, session: DbSession, spec: dict[str, Any]
    ) -> None:
        """F151.1; DB 340: a call's `unattended_on`, at its draft's birth
        alone."""
        made = _make(container, name="Camp", **spec)
        before = (_transitions(session, made), _standing(made), made.unattended)

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition(
                ADA, made.id, TransitionKind.UNATTENDED_ON
            )

        assert refused.value.message == (
            "Cannot turn the unattended flag on for Camp because a call starts a"
            " project unattended at its birth alone"
        )
        assert (_transitions(session, made), _standing(made), made.unattended) == (
            before
        )

    @pytest.mark.parametrize(
        ("name", "kind", "message"),
        [
            (
                "Camp",
                TransitionKind.AUTOPILOT_ON,
                "Cannot turn auto pilot on for Camp because it is a draft",
            ),
            (
                None,
                TransitionKind.FINISHED,
                "Cannot finish the untitled project because it is a draft",
            ),
            (
                "Camp",
                TransitionKind.UNATTENDED_OFF,
                "Cannot take over Camp because it is not unattended",
            ),
        ],
    )
    def test_a_refusal_names_the_change_and_the_project(
        self,
        container: ServiceContainer,
        name: str | None,
        kind: TransitionKind,
        message: str,
    ) -> None:
        made = _make(container, name=name, state="draft")

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition(ADA, made.id, kind)

        assert refused.value.message == message

    def test_a_caller_without_a_handle_is_refused(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        made = _make(container, name="Camp")
        before = _transitions(session, made)

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().transition(
                NEWCOMER, made.id, TransitionKind.FINISHED
            )

        assert refused.value.message == (
            "Cannot finish Camp because you have not chosen your handle yet"
        )
        assert (_transitions(session, made), made.state_code) == (
            before,
            ProjectState.OPEN,
        )

    def test_an_unknown_project_is_not_found(self, container: ServiceContainer) -> None:
        unknown = uuid.uuid4()

        with pytest.raises(RecordNotFoundException) as raised:
            container.project_service().transition(
                ADA, unknown, TransitionKind.FINISHED
            )

        assert raised.value.message == f"Project {unknown} was not found"
