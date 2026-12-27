"""The read-only view `timeline.json`, the shapes of its rows pinned."""

import hashlib
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import EngineEvent, ProjectChanged, TreeHashMoved
from app.engine.views import utc_time
from app.models import (
    CardTransition,
    Environment,
    Item,
    Project,
    User,
    Wait,
    WaitFiring,
)
from app.models.reference import FiringCause, SessionState, UserKind, WorkTrigger
from app.services.container import ServiceContainer
from tests.engine.views.support import _at, _json
from tests.support.pilot_notes import a_turn, alerted, noted

NOTED = """---
title: Camp plan
---

```question id=Q1
default: By the lake
```

```action id=A1
```
"""


SITE = """---
title: Camp site
---

```decision id=D1
options:
  - Lake
  - Hill
```
"""


class TestViewService:
    def test_a_wait_carries_what_it_waits_on_its_firings_and_its_note(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        pilot = session.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()
        card, marked, finished = (
            Item(
                project_id=project.id,
                seq=seq,
                kind_code=kind,
                title=title,
                created_by_session_id=project_session.id,
                created_at=_at(9),
                **done,
            )
            for seq, kind, title, done in (
                (1, "card_wait", "The night shift takes SR-1 and SR-4", {}),
                (
                    2,
                    "timed_wait",
                    "ESO refreshes",
                    {
                        "done_at": _at(10),
                        "done_cause_code": "marked",
                        "done_by_user_id": pilot.id,
                        "consumed_at": _at(10),
                        "consumed_session_id": project_session.id,
                    },
                ),
                (
                    3,
                    "timed_wait",
                    "A 24-hour soak",
                    {
                        "done_at": _at(11),
                        "done_cause_code": "finished",
                        "done_by_user_id": person.id,
                    },
                ),
            )
        )
        session.add_all([card, marked, finished])
        session.flush()
        transition = CardTransition(
            card="SR-4",
            from_state="In Progress",
            to_state="Done",
            at=_at(9, 30),
            by="pieter",
            received_at=_at(9, 31),
        )
        session.add_all(
            [
                Wait(
                    id=card.id,
                    kind_code="card_wait",
                    cards=["SR-1", "SR-4"],
                    states=["Done", "Won't fix"],
                ),
                Wait(
                    id=marked.id,
                    kind_code="timed_wait",
                    due_at=_at(9, 45),
                    done_note="Read the ESO sync at 09:46; the importer goes on",
                ),
                Wait(id=finished.id, kind_code="timed_wait", due_at=_at(12)),
                transition,
            ]
        )
        session.flush()
        session.add_all(
            [
                WaitFiring(
                    wait_id=card.id,
                    wait_kind_code="card_wait",
                    seq=2,
                    cause_code=FiringCause.REQUESTED,
                    requested_by_user_id=person.id,
                    fired_at=_at(9, 40),
                ),
                WaitFiring(
                    wait_id=card.id,
                    wait_kind_code="card_wait",
                    seq=1,
                    cause_code=FiringCause.TRANSITION,
                    transition_id=transition.id,
                    fired_at=_at(9, 31),
                ),
                WaitFiring(
                    wait_id=marked.id,
                    wait_kind_code="timed_wait",
                    seq=1,
                    cause_code=FiringCause.DUE,
                    fired_at=_at(9, 45),
                ),
            ]
        )
        session.flush()

        items = _json(container.view_service().timeline(project))["items"]

        common = {
            "path": None,
            "step": None,
            "urgent": False,
            "for": None,
            "summary": None,
            "created_at": "2026-10-12T09:00:00Z",
            "attachments": [],
        }
        assert items == [
            {
                "id": str(card.id),
                "seq": 1,
                "kind": "card_wait",
                "title": "The night shift takes SR-1 and SR-4",
                **common,
                "done": None,
                "cards": ["SR-1", "SR-4"],
                "states": ["Done", "Won't fix"],
                "firings": [
                    {
                        "seq": 1,
                        "cause": "transition",
                        "fired_at": "2026-10-12T09:31:00Z",
                        "transition": {
                            "card": "SR-4",
                            "from": "In Progress",
                            "to": "Done",
                            "at": "2026-10-12T09:30:00Z",
                            "by": "pieter",
                        },
                        "requested_by": None,
                        "job": None,
                    },
                    {
                        "seq": 2,
                        "cause": "requested",
                        "fired_at": "2026-10-12T09:40:00Z",
                        "transition": None,
                        "requested_by": "ada",
                        "job": None,
                    },
                ],
            },
            {
                "id": str(marked.id),
                "seq": 2,
                "kind": "timed_wait",
                "title": "ESO refreshes",
                **common,
                "done": {
                    "at": "2026-10-12T10:00:00Z",
                    "cause": "marked",
                    "by": "agent",
                    "note": "Read the ESO sync at 09:46; the importer goes on",
                },
                "due_at": "2026-10-12T09:45:00Z",
                "firings": [
                    {
                        "seq": 1,
                        "cause": "due",
                        "fired_at": "2026-10-12T09:45:00Z",
                        "transition": None,
                        "requested_by": None,
                        "job": None,
                    }
                ],
            },
            {
                "id": str(finished.id),
                "seq": 3,
                "kind": "timed_wait",
                "title": "A 24-hour soak",
                **common,
                "done": {
                    "at": "2026-10-12T11:00:00Z",
                    "cause": "finished",
                    "by": "ada",
                    "note": None,
                },
                "due_at": "2026-10-12T12:00:00Z",
                "firings": [],
            },
        ]

    def test_a_prose_items_row_carries_pilots_notes_and_its_alert(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        documents = container.document_service()
        camp = documents.bear_item(
            project, "document", "Camp plan", project_session, NOTED
        )
        site = documents.bear_item(
            project, "decision", "Camp site", project_session, SITE
        )
        turn = a_turn(session, project_session)
        noted(session, camp, "Q1", turn, text="The lake froze.")
        on_q1 = noted(
            session,
            camp,
            "Q1",
            turn,
            suggested_answer="On the hill",
            suggested_note="The lake froze over",
        )
        on_a1 = noted(
            session,
            camp,
            "A1",
            turn,
            offer="Book the gear",
            offer_taken_at=_at(10),
            offer_taken_by_user_id=person.id,
        )
        whole = noted(session, camp, None, turn, text="Read the survey first.")
        noted(session, site, "D1", turn, text="Gone.", withdrawn=True)
        alert = alerted(session, camp, site, "D1", turn, "Pick the site first.")
        for row in (on_q1, on_a1, whole, alert):
            session.refresh(row)

        items = _json(container.view_service().timeline(project))["items"]

        assert [(item["notes"], item["alert"]) for item in items] == [
            (
                [
                    {
                        "block": None,
                        "text": "Read the survey first.",
                        "suggested_answer": None,
                        "suggested_note": None,
                        "offer": None,
                        "offer_taken": False,
                        "at": utc_time(whole.created_at),
                    },
                    {
                        "block": "Q1",
                        "text": None,
                        "suggested_answer": "On the hill",
                        "suggested_note": "The lake froze over",
                        "offer": None,
                        "offer_taken": False,
                        "at": utc_time(on_q1.created_at),
                    },
                    {
                        "block": "A1",
                        "text": None,
                        "suggested_answer": None,
                        "suggested_note": None,
                        "offer": "Book the gear",
                        "offer_taken": True,
                        "at": utc_time(on_a1.created_at),
                    },
                ],
                {
                    "text": "Pick the site first.",
                    "awaits": f"{site.id}/D1",
                    "at": utc_time(alert.created_at),
                },
            ),
            ([], None),
        ]

    def test_a_row_that_is_no_prose_items_carries_no_notes(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        container.record_service().place_work(
            project, project_session, "Pitch the tent", repo="example/Camp"
        )

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry["kind"] == "work"
        assert "notes" not in entry
        assert "alert" not in entry

    def test_a_work_items_row_carries_its_runs_facts_beside_the_common_keys(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        project_session: models.Session,
    ) -> None:
        project_session.model = "opus"
        project_session.reasoning_effort = "xhigh"
        project_session.controller_session = "camp-1"
        container.record_service().place_work(
            project, project_session, "Pitch the tent", repo="example/Camp"
        )
        placed = session.get_one(Item, project_session.id)

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry == {
            "id": str(project_session.id),
            "seq": 1,
            "kind": "work",
            "title": "Pitch the tent",
            "path": None,
            "step": None,
            "urgent": False,
            "for": None,
            "summary": None,
            "created_at": utc_time(placed.created_at),
            "done": None,
            "attachments": [],
            "repo": "example/Camp",
            "environment": environment.id,
            "cwd": "/work/Example",
            "model": "opus",
            "reasoning_effort": "xhigh",
            "session": "camp-1",
            "state": "running",
            "session_kind": "work",
            "brief": None,
        }

    def test_a_jobs_row_carries_them_with_no_repository(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        job = models.Session(
            project_id=project.id,
            environment_id=environment.id,
            kind_code="job",
            cwd="/work/PilotProjects",
            model="opus",
            reasoning_effort="high",
            controller_session="pilotprojects-3",
            token_hash="2" * 64,
            state_code=SessionState.RUNNING,
        )
        session.add(job)
        session.flush()
        container.record_service().place_work(
            project, job, "Setting up the project", trigger=WorkTrigger.SETUP
        )

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert {key: entry[key] for key in _RUN_FACTS} == {
            "repo": None,
            "environment": environment.id,
            "cwd": "/work/PilotProjects",
            "model": "opus",
            "reasoning_effort": "high",
            "session": "pilotprojects-3",
            "state": "running",
            "session_kind": "job",
            "brief": None,
        }

    def test_a_run_not_yet_started_is_null_but_its_repository_and_no_other_kind_has_them(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        item: Item,
    ) -> None:
        run = models.Session(
            project_id=project.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="3" * 64,
            state_code=SessionState.STARTING,
        )
        session.add(run)
        session.flush()
        container.record_service().place_work(
            project, run, "Pitch the tent", repo="example/Camp"
        )

        decision, work = _json(container.view_service().timeline(project))["items"]

        assert (decision["kind"], work["kind"]) == ("decision", "work")
        assert not set(_RUN_FACTS) & set(decision)
        assert {key: work[key] for key in _RUN_FACTS} == {
            "repo": "example/Camp",
            "environment": None,
            "cwd": "/work/Example",
            "model": None,
            "reasoning_effort": None,
            "session": None,
            "state": "starting",
            "session_kind": "work",
            "brief": None,
        }

    @pytest.mark.parametrize("state", list(SessionState))
    def test_a_rows_state_is_its_sessions_as_the_record_holds_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        state: SessionState,
    ) -> None:
        """F74.1: the state as stored, with nothing derived from it."""
        container.record_service().place_work(project, project_session, "Pitch it")
        project_session.state_code = state
        session.flush()

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry["state"] == state.value

    def test_a_done_rows_state_stays_its_sessions(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
    ) -> None:
        records = container.record_service()
        records.place_work(project, project_session, "Pitch the tent")
        project_session.state_code = SessionState.IDLE
        records.work_done(project_session.id, datetime.now(UTC))

        [entry] = _json(container.view_service().timeline(project))["items"]

        assert entry["done"]["cause"] == "turn_ended"
        assert (entry["state"], entry["session_kind"]) == ("idle", "work")

    def test_a_workers_run_names_its_brief_and_a_later_run_its_conversations_first(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 652: every run of a conversation shows the brief its first run
        was given, a run not yet on a conversation its own, a job none."""
        records = container.record_service()

        def run(title: str, conversation: str | None, kind: str = "work") -> None:
            placed = models.Session(
                project_id=project.id,
                environment_id=environment.id,
                kind_code=kind,
                conversation_id=conversation,
                cwd="/work/Example",
                token_hash=hashlib.sha256(title.encode()).hexdigest(),
                state_code=SessionState.IDLE,
            )
            session.add(placed)
            session.flush()
            records.place_work(
                project,
                placed,
                title,
                trigger=WorkTrigger.SETUP if kind == "job" else None,
                brief=None if title.startswith("Its") or kind == "job" else "Do it.",
            )

        run("Pitch the tent", "c-1")
        run("Setting up", None, kind="job")
        run("Fold the chairs", None)
        run("Its follow-up", "c-1")
        run("Its clarification", "c-1")
        run("Its own run", "c-2")

        items = _json(container.view_service().timeline(project))["items"]

        assert [(item["title"], item["brief"]) for item in items] == [
            ("Pitch the tent", "briefs/1-pitch-the-tent.md"),
            ("Setting up", None),
            ("Fold the chairs", "briefs/3-fold-the-chairs.md"),
            ("Its follow-up", "briefs/1-pitch-the-tent.md"),
            ("Its clarification", "briefs/1-pitch-the-tent.md"),
            ("Its own run", None),
        ]

    def test_timeline_moved_tells_the_bus_after_the_commit(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        project: Project,
    ) -> None:
        views = container.view_service()
        with scoped_session(container):
            views.timeline_moved(project)
            assert engine_events == []

        assert engine_events == [
            TreeHashMoved(
                f"draft-{project.number}/timeline.json", views.timeline(project).hash
            ),
            ProjectChanged(project.id),
        ]


_RUN_FACTS = (
    "repo",
    "environment",
    "cwd",
    "model",
    "reasoning_effort",
    "session",
    "state",
    "session_kind",
    "brief",
)


"""The keys of a work item's run in its row."""
