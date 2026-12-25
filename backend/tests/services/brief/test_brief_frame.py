"""The frame every brief shares: the setup's first Turn and Create's pause (design 3 §5.3; F49;
D083), the pause a job's trigger came in (design 3 §5.2; F141.4; V11), the project's state
(F57.4, F129.3), the finish line and the project's link (design 3 §5.2, §5.4; F185.4, F181.3)."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Document, Project, ProjectMember, User, Work
from app.models.reference import ProjectState, TransitionKind, UserKind
from app.services.brief_frame import PROJECT_LINK, STAGE_ADDRESS
from app.services.brief_service import BriefService
from app.services.container import ServiceContainer
from tests.services.brief.support import (
    ASK,
    AT,
    DEFERRED,
    FINISH,
    HANDBOOK,
    ITEMS,
    LAST_WORDS,
    LATER,
    LINK,
    NOTES,
    PAUSE_LINE,
    PAUSED_AT,
    PLAN,
    PLAN_NOTES,
    PLANNED,
    RESUMED_AT,
    _after,
    _closed_chat,
    _closing,
    _dated,
    _seq,
    _setup,
    _transition,
    _turn_ended,
    _worker_run,
    _z,
)


class TestSetup:
    """The setup's first Turn, triggered at Create project (design 3 §5.3;
    F49)."""

    def test_it_names_the_drafts_folder_the_opening_and_the_empty_plan(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Its state is its own seq, its trigger naming no item, and the open
        items; the plan holds nothing and the handbook is born empty."""
        opening = container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        container.document_service().bear_handbook(opened, "")
        setup = _setup(session, container, opened)

        opening_path = session.get_one(Document, opening.id).path
        assert briefs.job(opened, setup, AT, AT) == (
            "/plan\n\n"
            'Pilot\'s brief · the setup · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z\n"
            f"{LINK}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            f"The project was created 2026-10-26T09:30:15Z from"
            f" draft-{opened.number}; its folder is now /work/Projects/soup-club.\n"
            f"The draft: project.md (the opening item {opening.id} holds the words"
            " that started it; the draft's copy and what the chat attached hang on"
            " it).\n"
            "The plan: plan.json, empty.\n\n"
            f"This job is seq {_seq(session, setup)} on the timeline.\n\n"
            f"{ITEMS}\n"
            f"{opening.seq} · opening · Ada Example started this project · open ·"
            f" {opening_path} · {opening.id}\n"
            f"{_seq(session, setup)} · work · Setting up the project · open ·"
            f" starting · no document · {setup.id}"
        )

    def test_under_creates_pause_it_says_what_it_adds_is_held(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Paused at Create's instant by Pilot, its trigger's, and still
        paused: the pause holds no setup, but every work item the setup adds
        is held until a person resumes it, and the brief says so under the
        switch (D083)."""
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        _transition(session, opened, pilot, TransitionKind.PAUSED, AT)
        opened.paused = True
        session.flush()

        assert (
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n"
            "Create project paused the project: every work item you add is held"
            " until a person resumes it.\n\n"
            "The project was created 2026-10-26T09:30:15Z from"
        ) in briefs.job(opened, _setup(session, container, opened), AT, LATER)

    def test_once_a_resume_ended_creates_pause_it_has_no_pause_line(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Resumed, and paused again by a person before a Retry: Create's
        pause is over, and the setup's brief has no pause line, the pause
        holding no setup."""
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        setup = _setup(session, container, opened)
        unpaused = briefs.job(opened, setup, AT, LATER)
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        _transition(session, opened, pilot, TransitionKind.PAUSED, AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)
        _transition(session, opened, person, TransitionKind.PAUSED, LATER)
        opened.paused = True
        session.flush()

        assert briefs.job(opened, setup, AT, LATER) == unpaused
        assert "paused" not in unpaused

    def test_composed_later_its_stamp_and_switch_are_then_its_creation_creates(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """Held, it is composed as it leaves the queue: the stamp and the
        switch are the record's then, Create's instant stays Create's (F59,
        F54.7)."""
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )
        opened.autopilot = True
        session.flush()

        brief = briefs.job(opened, _setup(session, container, opened), AT, LATER)

        assert brief.startswith(
            "/plan\n\n"
            'Pilot\'s brief · the setup · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T11:05:40Z\n"
            f"{LINK}\n\n"
            "Auto pilot: on — the granted column holds for this session"
            " (rules/grants.md).\n\n"
            "The project was created 2026-10-26T09:30:15Z from"
        )

    def test_a_project_with_no_title_is_named_by_its_folder_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        """A draft with a body and no title names no project (`_frame`)."""
        opened.name = None
        session.flush()
        container.document_service().bear_opening(
            opened, "Ada Example started this project", person, "Soup?"
        )

        assert briefs.job(
            opened, _setup(session, container, opened), AT, AT
        ).startswith(
            "/plan\n\n"
            "Pilot's brief · the setup · /work/Projects/soup-club ·"
            f" 2026-10-26T09:30:15Z\n{LINK}\n\n"
        )


class TestJobPause:
    """A job whose trigger came while its project was paused carries the
    pause it came in, its interval and that the record moved on (design 3
    §5.2; F141.4; V11), and one briefed under a pause that stands, Pilot's
    read of a document, that pause as the project's chat's brief has it. The
    setup carries neither: it says Create's pause instead (D083,
    `TestSetup`)."""

    @pytest.fixture
    def job(
        self, session: DbSession, container: ServiceContainer, opened: Project
    ) -> Work:
        """The job after a worker's turn, as the brief reads it."""
        run = _worker_run(session, container, opened, None)
        _turn_ended(session, container, run, LAST_WORDS)
        return _after(session, container, run)

    def test_a_trigger_in_a_pause_carries_it_after_the_switch(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        job: Work,
    ) -> None:
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(opened, job, AT, LATER).split("\n\n")[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{PAUSE_LINE}"
        )

    def test_while_a_pause_stands_it_says_what_the_job_starts_is_held(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        job: Work,
    ) -> None:
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        opened.paused = True

        brief = briefs.job(opened, job, AT, LATER)

        assert brief.split("\n\n")[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\nThe project is paused since {_z(PAUSED_AT)}:"
            " anything you start is held until it resumes — say so."
        )

    def test_of_two_pauses_it_names_the_one_its_trigger_came_in(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        job: Work,
    ) -> None:
        early = datetime(2026, 10, 26, 8, 0, 0, tzinfo=UTC)
        _transition(session, opened, person, TransitionKind.PAUSED, early)
        _transition(
            session, opened, person, TransitionKind.RESUMED, early.replace(minute=30)
        )
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)
        _transition(
            session, opened, person, TransitionKind.PAUSED, RESUMED_AT.replace(minute=6)
        )
        _transition(
            session,
            opened,
            person,
            TransitionKind.RESUMED,
            RESUMED_AT.replace(minute=7),
        )

        assert PAUSE_LINE in briefs.job(opened, job, AT, LATER)

    @pytest.mark.parametrize(
        ("paused", "resumed"),
        [
            # Over before the trigger came.
            (PAUSED_AT, PAUSED_AT.replace(minute=30)),
            # Begun after it, while the job waited its turn.
            (AT.replace(minute=45), RESUMED_AT),
        ],
    )
    def test_a_trigger_outside_a_pause_carries_none(
        self,
        session: DbSession,
        briefs: BriefService,
        opened: Project,
        person: User,
        paused: datetime,
        resumed: datetime,
        job: Work,
    ) -> None:
        _transition(session, opened, person, TransitionKind.PAUSED, paused)
        _transition(session, opened, person, TransitionKind.RESUMED, resumed)

        assert "Paused" not in briefs.job(opened, job, AT, LATER)


NAMED = """# Soup questions

```decision id=D1
options:
  - Leek
  - Onion
answer: Leek
by: ada
at: 2026-10-12T09:30:00Z
via: chat
```

```action id=A1
done: 2026-10-12T11:00:00Z
by: ada
```

```question id=Q1
```
"""


"""An item whose blocks a note names, each read as it stands: answered by a
person through the chat, done, and open."""


class TestState:
    """The project's state in a brain brief, each part as `pilot.py` prints
    its listing: the tasks not done, the open items, every open note whole
    with the blocks it names as they stand, and the handbook (design 3 §5.2;
    F57.4, F129.3)."""

    def test_a_removed_task_and_a_done_one_are_left_out(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
    ) -> None:
        plans = container.plan_service()
        gone = {"id": "skim", "title": "Skim it", "status": "pending"}
        assert (
            plans.save(
                opened, json.dumps(PLAN | {"tasks": [gone, *PLAN["tasks"]]}).encode()
            )
            == []
        )
        assert plans.save(opened, json.dumps(PLAN).encode()) == []

        assert PLANNED in briefs.project_chat(opened, person, "Hi", AT).split("\n\n")

    def test_a_notes_content_and_blocks_read_whole_as_they_stand(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        """Its content line by line, a blank one indented as the others; each
        block its item's title, else its document's, and its answer line: a
        person's with its `via`, a Done, none; in the order of the blocks'
        rows, as `plan.json` lists them."""
        item = container.document_service().bear_item(
            opened, "decision", "Soup questions", project_session, NAMED
        )
        item.title = None
        session.flush()
        note = {
            "id": "n1",
            "summary": "Settle the soup",
            "content": "Leek it is.\n\nStir once more.",
            "refs": [f"{item.id}/Q1", f"{item.id}/D1", f"{item.id}/A1"],
        }
        assert (
            container.plan_service().save(
                opened, json.dumps({"notes": [note]}).encode()
            )
            == []
        )

        brief = briefs.project_chat(opened, person, "Hi", AT).split("\n\n")

        assert (
            f"{NOTES}\n"
            "n1 · plan · Settle the soup\n"
            "    Leek it is.\n"
            "    \n"
            "    Stir once more.\n"
            f"    {item.id}/D1 · Soup questions · answer: Leek by ada via chat\n"
            f"    {item.id}/A1 · Soup questions · done: 2026-10-12T11:00:00Z by ada\n"
            f"    {item.id}/Q1 · Soup questions · no answer"
        ) in brief

    def test_a_jobs_brief_ends_with_the_handbook(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = container.document_service().bear_item(
            opened, "question", "When to taste", project_session, ASK
        )
        container.record_service().answer(
            session.get_one(Document, item.id), "Q1", person, "Now"
        )
        container.document_service().bear_handbook(opened, "# Handbook\n\n- Taste.\n")

        brief = briefs.job(opened, _closing(session, container, item), AT, LATER)

        assert brief.endswith(f"\n\n{HANDBOOK}\n# Handbook\n\n- Taste.")


class TestFinishedProjectChat:
    def test_the_finish_line_stands_in_place_of_the_switch_and_no_deferrals(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        session.add(
            ProjectMember(project_id=opened.id, user_id=person.id, joined_at=AT)
        )
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        item = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)
        container.document_service().bear_handbook(
            opened, "# Handbook\n\n- Salt the stock last.\n"
        )
        for kind, at in (
            (TransitionKind.FINISHED, datetime(2026, 10, 20, tzinfo=UTC)),
            (TransitionKind.REOPENED, datetime(2026, 10, 21, tzinfo=UTC)),
            (TransitionKind.FINISHED, datetime(2026, 10, 25, 18, tzinfo=UTC)),
        ):
            _transition(session, opened, person, kind, at)
        _dated(session, opened, datetime(2026, 10, 19, tzinfo=UTC))
        opened.state_code = ProjectState.FINISHED
        _closed_chat(session, opened, datetime(2026, 10, 25, 18, tzinfo=UTC))

        brief = briefs.project_chat(opened, person, "What was settled?", AT)

        assert brief == (
            "/chat\n\n"
            "Pilot's brief · a finished project's chat · project \"Soup club\" ·"
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z\n"
            f"{LINK}\n\n"
            f"{FINISH}\n\n"
            f"{PLANNED}\n\n"
            f"{PLAN_NOTES}\n\n"
            f"{HANDBOOK}\n"
            "# Handbook\n\n"
            "- Salt the stock last.\n\n"
            "Earlier chats of this project are in chat.md; the latest closed"
            " 2026-10-25T18:00:00Z.\n\n"
            "The message, from ada (member):\n"
            "What was settled?"
        )


class TestTheProjectsLink:
    """Every brief's frame and a worker's trailer carry the project's link, on
    the deployment's stage, and a brief on no project the stage's address
    (design 3 §5.2, §5.4; F185.4, F181.3)."""

    @pytest.fixture
    def staged(self, session: DbSession, container: ServiceContainer) -> BriefService:
        """The briefs of a stage at another address than the suite's."""
        return BriefService(
            session, container.plan_service(), "https://pilot.example.com"
        )

    def test_it_stands_under_the_kind_line_on_the_stages_address(
        self, staged: BriefService, opened: Project, person: User
    ) -> None:
        assert staged.project_chat(opened, person, "Hi", AT).split("\n")[2:4] == [
            "Pilot's brief · the project's chat · project \"Soup club\" ·"
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z",
            "The project's link: https://pilot.example.com/projects/soup-club/",
        ]

    def test_a_drafts_names_its_draft_folder(
        self, staged: BriefService, project: Project, person: User
    ) -> None:
        assert staged.definition_chat(project, person, "Hi", AT).split("\n")[3] == (
            "The project's link:"
            f" https://pilot.example.com/projects/draft-{project.number}/"
        )

    def test_a_workers_trailer_carries_it_before_the_handbook(
        self,
        container: ServiceContainer,
        staged: BriefService,
        opened: Project,
    ) -> None:
        container.document_service().bear_handbook(opened, "# Soup club\n")

        assert staged.work_item(
            opened, "Rename the badge.", None, "Ask first.", "pilot/soup-club/t3"
        ).endswith(
            "Ask first.\n"
            "- The project's link: https://pilot.example.com/projects/soup-club/\n"
            "- The project's handbook:\n# Soup club\n"
        )

    def test_a_pilot_chats_carries_the_stages_address(
        self, staged: BriefService
    ) -> None:
        assert staged.pilot_chat("Which projects wait?", AT).split("\n\n")[:2] == [
            "/chat",
            "Pilot's brief · a chat with Pilot · 2026-10-26T09:30:15Z\n"
            "The stage's address: https://pilot.example.com/projects/",
        ]

    @pytest.mark.parametrize(
        "opening", [PROJECT_LINK, STAGE_ADDRESS], ids=["project", "stage"]
    )
    def test_its_opening_holds_an_apostrophe(self, opening: str) -> None:
        """The one that ends the brief's first word. Claude Code splits a
        skill's arguments as a shell does, so the word that opens on "Pilot's"
        runs on to the next apostrophe, and each of PilotProjects' skills
        repeats that word. With none in this line, the brief would stand twice
        in its session up to the next one, wherever that comes."""
        assert "'" in opening
