"""/api/projects/ui/projects: a project's timeline and the time its running work still
takes (F156.8), as the signed-in person reads them (F3, D012)."""

import base64
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, Environment, Item, Project, ProjectTransition, User
from app.models.reference import SessionState, TransitionKind
from app.schemas.testing_record import InventedFileSchema
from app.schemas.timeline import TimelineSchema
from app.services.container import ServiceContainer
from tests.api.projects.support import (
    BASE_URL,
    PROJECTS,
    _make,
    _run,
    _running,
    _sign_in,
)
from tests.support.chats import open_conversation
from tests.support.environments import add_environment
from tests.support.estimates import listed, timed
from tests.support.people import put_person
from tests.support.turns import turn_in_flight
from tests.support.unrouted_requests import UnroutedRequests

_DECISION = """---
title: Which tent?
step: build
---

# Which tent?

The dome stands up in five minutes.

```decision id=D1
options:
  - Dome: up in five minutes
  - Tunnel
recommend: Dome
```
"""


def _stamped(body: dict[str, Any], path: tuple[str | int, ...]) -> datetime:
    """The time at `path` in `body`, replaced by a placeholder."""
    *parents, key = path
    holder: Any = body
    for parent in parents:
        holder = holder[parent]
    moment = datetime.fromisoformat(holder[key])
    holder[key] = "<time>"
    return moment


@pytest.mark.usefixtures("person")
class TestGetTimeline:
    def test_the_timeline_of_a_project(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
        person: User,
    ) -> None:
        put_person(container, "ben", "Ben Example")
        camp = session.get_one(
            Project,
            _make(
                container,
                name="Camp",
                tasks=[{"id": "build", "title": "Build the camp", "status": "pending"}],
                opening="Let's camp.\n",
            ),
        )
        run = _run(session, camp, environment)
        documents = container.document_service()
        opening = session.scalars(select(Item).where(Item.project_id == camp.id)).one()
        decision = documents.bear_item(camp, "decision", "Which tent?", run, _DECISION)
        container.record_service().answer(
            session.get_one(Document, decision.id),
            "D1",
            person,
            "Tunnel",
            note="More room.",
        )
        notice = documents.bear_item(
            camp,
            "notice",
            "Storm",
            run,
            "---\ntitle: Storm\nurgent: true\nfor: ben\n---\n\nA storm comes.\n",
        )
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp.id}/timeline")

        assert response.status_code == 200
        body = response.get_json()
        assert [
            _stamped(body, ("items", index, "created_at")) for index in range(3)
        ] == [opening.created_at, decision.created_at, notice.created_at]
        assert _stamped(body, ("items", 1, "done", "at")) == decision.done_at
        assert (
            _stamped(body, ("items", 1, "body", 1, "block", "at")) == decision.done_at
        )
        ada = {
            "kind": "person",
            "handle": "ada",
            "name": "Ada Example",
            "initials": "AE",
            "avatar_slot": 1,
        }
        url = f"{BASE_URL}/projects/{camp.slug}"
        assert body == {
            "finished_at": None,
            "archive_question": None,
            "items": [
                {
                    "id": str(opening.id),
                    "seq": 1,
                    "link": f"{url}/items/1-camp",
                    "kind": "opening",
                    "form": "prose",
                    "title": "Camp",
                    "file_name": None,
                    "created_at": "<time>",
                    "step": None,
                    "urgent": False,
                    "for_user": None,
                    "done": None,
                    "folded": False,
                    "close_starts_work": False,
                    "concept": False,
                    "author": ada,
                    "words": "Let's camp.\n",
                    "body": None,
                    "summary": None,
                    "word_count": None,
                    "read_minutes": None,
                    "writing": False,
                    "awaiting_read": False,
                    "edited_at": None,
                    "attachments": [],
                    "clarifications": [],
                    "work": None,
                    "wait": None,
                    "debriefs": None,
                    "pilots_work": None,
                    "cancel": None,
                    "job": None,
                    "after_turn": None,
                    "pilots_note": None,
                    "send_alert": None,
                },
                {
                    "id": str(decision.id),
                    "seq": 2,
                    "link": f"{url}/items/2-which-tent",
                    "kind": "decision",
                    "form": "prose",
                    "title": "Which tent?",
                    "file_name": None,
                    "created_at": "<time>",
                    "step": {"id": "build", "title": "Build the camp"},
                    "urgent": False,
                    "for_user": None,
                    "done": {
                        "at": "<time>",
                        "cause": "answered",
                        "by": ada,
                        "undo": True,
                    },
                    "folded": False,
                    "close_starts_work": False,
                    "concept": False,
                    "author": None,
                    "words": None,
                    "body": [
                        {
                            "type": "prose",
                            "markdown": "The dome stands up in five minutes.",
                            "section": None,
                        },
                        {
                            "type": "block",
                            "block": {
                                "id": "D1",
                                "link": f"{url}/items/2-which-tent/blocks/D1-which-tent",
                                "kind": "decision",
                                "confirmation": False,
                                "because": None,
                                "proposal": None,
                                "default": None,
                                "check": None,
                                "options": [
                                    {
                                        "label": "Dome",
                                        "text": "up in five minutes",
                                        "recommended": True,
                                    },
                                    {
                                        "label": "Tunnel",
                                        "text": None,
                                        "recommended": False,
                                    },
                                ],
                                "answer": "Tunnel",
                                "by": ada,
                                "at": "<time>",
                                "note": "More room.",
                                "via": "app",
                                "in_chat": None,
                                "done": None,
                                "claim": None,
                                "held": None,
                                "deferral": None,
                                "writer_asked": False,
                                "pilots_note": None,
                                "section": None,
                            },
                        },
                    ],
                    "summary": None,
                    "word_count": 24,
                    "read_minutes": 1,
                    "writing": False,
                    "awaiting_read": False,
                    "edited_at": None,
                    "attachments": [],
                    "clarifications": [],
                    "work": None,
                    "wait": None,
                    "debriefs": None,
                    "pilots_work": None,
                    "cancel": None,
                    "job": None,
                    "after_turn": None,
                    "pilots_note": None,
                    "send_alert": None,
                },
                {
                    "id": str(notice.id),
                    "seq": 3,
                    "link": f"{url}/items/3-storm",
                    "kind": "notice",
                    "form": "prose",
                    "title": "Storm",
                    "file_name": None,
                    "created_at": "<time>",
                    "step": None,
                    "urgent": True,
                    "for_user": {
                        "kind": "person",
                        "handle": "ben",
                        "name": "Ben Example",
                        "initials": "BE",
                        "avatar_slot": 2,
                    },
                    "done": None,
                    "folded": False,
                    "close_starts_work": False,
                    "concept": False,
                    "author": None,
                    "words": None,
                    "body": [
                        {"type": "prose", "markdown": "A storm comes.", "section": None}
                    ],
                    "summary": None,
                    "word_count": 3,
                    "read_minutes": 1,
                    "writing": False,
                    "awaiting_read": False,
                    "edited_at": None,
                    "attachments": [],
                    "clarifications": [],
                    "work": None,
                    "wait": None,
                    "debriefs": None,
                    "pilots_work": None,
                    "cancel": None,
                    "job": None,
                    "after_turn": None,
                    "pilots_note": None,
                    "send_alert": None,
                },
            ],
            "conversations": [],
            "ready_after": None,
            "unhung_attachments": [],
        }

    def test_its_conversations_stand_beside_its_items_never_among_them(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        service_user: User,
    ) -> None:
        camp = session.get_one(Project, _make(container, name="Camp"))
        caller = add_environment(session, "example-recipebox-1a2b3c", "RecipeBox-2")
        session.add(caller)
        session.flush()
        (opening,) = session.scalars(select(Item).where(Item.project_id == camp.id))
        run = open_conversation(
            session,
            camp,
            caller,
            caller_session="monday",
            opened_at=datetime(2020, 1, 1, tzinfo=UTC),
            state=SessionState.RUNNING,
            opener=service_user,
        )
        run.turn_started_at = datetime(2020, 1, 1, 0, 1, tzinfo=UTC)
        session.flush()
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp.id}/timeline").get_json()

        assert [item["id"] for item in body["items"]] == [str(opening.id)]
        assert body["conversations"] == [
            {
                "id": str(run.id),
                "before": str(opening.id),
                "opened_at": "2020-01-01T00:00:00Z",
                "title": "Hello.",
                "environment": {
                    "id": "example-recipebox-1a2b3c",
                    "name": "RecipeBox-2",
                },
                "session": "monday",
                "answering": True,
                "answering_since": "2020-01-01T00:01:00Z",
                "closed_at": None,
                "close_cause": None,
            }
        ]

    def test_a_work_items_entry_carries_its_session(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        camp = session.get_one(Project, _make(container, name="Camp"))
        run = _run(session, camp, environment)
        container.record_service().place_work(camp, run, "Build the camp")
        run.state_code = SessionState.RUNNING
        run.started_at = datetime.fromisoformat("2026-10-24T09:00:00+00:00")
        run.current_line = {
            "state": "working",
            "since": "2026-10-24T09:01:00+00:00",
            "step": {"tool": "Read", "input": {"file_path": "/work/Camp/plan.json"}},
        }
        session.flush()
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp.id}/timeline").get_json()

        _opening, work = body["items"]
        assert (
            _stamped(work, ("work", "started_at")),
            _stamped(work, ("work", "current_line", "since")),
        ) == (run.started_at, datetime.fromisoformat("2026-10-24T09:01:00+00:00"))
        assert work["work"] == {
            "state": "running",
            "current_line": {
                "state": "working",
                "since": "<time>",
                "step": {
                    "tool": "Read",
                    "input": {"file_path": "/work/Camp/plan.json"},
                },
                "agent": None,
                "task": None,
                "text": None,
            },
            "environment": {"id": environment.id, "name": "Example-1"},
            "started_at": "<time>",
            "error": None,
            "autopilot": False,
            "pilots_own": False,
            "setup": False,
            "held_reason": None,
            "held_running": None,
            "note": None,
            "waiting_on_documents": False,
            "stopped_at": None,
            "stopped_by": None,
            "stopped_cause": None,
            "nudge_owed": False,
            "limit_wait": None,
            "retried": None,
            "progress": [],
            "debriefed": False,
            "estimate": None,
        }

    def test_a_block_s_own_section_rides_with_its_text(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        camp = session.get_one(Project, _make(container, name="Camp"))
        container.document_service().bear_item(
            camp,
            "document",
            "Camp kit",
            _run(session, camp, environment),
            "# Camp kit\n\nWhat we bring.\n\n## Which tent?\n\n"
            "```question id=Q1\n```\n",
        )
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp.id}/timeline").get_json()

        parts = body["items"][1]["body"]
        assert [
            (part["type"], part.get("markdown"), part.get("section")) for part in parts
        ] == [
            ("prose", "What we bring.", None),
            ("prose", "## Which tent?", "Q1"),
            ("block", None, None),
        ]
        assert parts[2]["block"]["section"] == {"heading": "Which tent?"}

    def test_a_documents_summary_writing_and_attachments_ride_with_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        camp = _make(container, name="Camp", environment_id=environment.id)
        data = container.test_data_service()
        item = data.item(
            camp,
            "review",
            "Camp kit",
            "---\ntitle: Camp kit\nsummary: What we bring.\n---\n\nBoots.\n",
        )
        data.save(
            item.id,
            "---\ntitle: Camp kit\nsummary: What we bring.\n---\n\nBoots, a tent.\n",
        )
        (sketch,) = data.attach(
            item.id,
            [
                InventedFileSchema.model_validate(
                    {
                        "title": "Sketch",
                        "filename": "sketch.md",
                        "content_type": "text/markdown",
                        "content": base64.b64encode(b"# Sketch\n").decode(),
                    }
                )
            ],
        )
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{camp}/timeline").get_json()

        line = body["items"][1]
        assert _stamped(line, ("attachments", 0, "copied_at")) == sketch.copied_at
        assert {
            key: line[key]
            for key in (
                "summary",
                "word_count",
                "read_minutes",
                "writing",
                "edited_at",
                "attachments",
            )
        } == {
            "summary": "What we bring.",
            "word_count": 3,
            "read_minutes": 1,
            "writing": True,
            "edited_at": None,
            "attachments": [
                {
                    "id": str(sketch.id),
                    "link": (
                        f"{BASE_URL}/projects/{session.get_one(Project, camp).slug}"
                        "/attachments/1/sketch.md"
                    ),
                    "title": "Sketch",
                    "filename": "sketch.md",
                    "content_type": "text/markdown",
                    "size": 9,
                    "batch": 1,
                    "copied_at": "<time>",
                    "source": f"{environment.id}:/work/Invented/sketch.md",
                }
            ],
        }

    def test_a_finished_project_has_its_finish(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        bikes = _make(container, name="Bike log", state="finished")
        finished_at = session.scalars(
            select(ProjectTransition.at).where(
                ProjectTransition.project_id == bikes,
                ProjectTransition.kind_code == TransitionKind.FINISHED,
            )
        ).one()
        _sign_in(client)

        body = client.get(f"{PROJECTS}/{bikes}/timeline").get_json()

        assert datetime.fromisoformat(body["finished_at"]) == finished_at
        assert body["archive_question"] is None
        assert [item["kind"] for item in body["items"]] == ["opening"]

    def test_a_project_finished_by_finish_has_its_archive_question(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)
        client.post(f"{PROJECTS}/{camp}/transitions", json={"kind": "finished"})

        body = client.get(f"{PROJECTS}/{camp}/timeline").get_json()

        assert body["items"][-1]["kind"] == "archive_question"
        assert body["archive_question"] == body["items"][-1]["id"]

    def test_the_timeline_is_answered_as_read_and_never_validated_again(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)
        expected = container.timeline_service().timeline(camp).model_dump(mode="json")

        def validated_again(*_: object, **__: object) -> None:
            raise AssertionError("the timeline was validated again")

        monkeypatch.setattr(TimelineSchema, "model_validate", validated_again)
        monkeypatch.setattr(TimelineSchema, "model_validate_json", validated_again)
        response = client.get(f"{PROJECTS}/{camp}/timeline")

        assert response.status_code == 200
        assert response.get_json() == expected

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{PROJECTS}/{unknown}/timeline")

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(
        self, client: FlaskClient, unrouted_requests: UnroutedRequests
    ) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/camp/timeline").status_code == 404
        unrouted_requests.expect_no_id("camp")

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client, roles=())

        assert client.get(f"{PROJECTS}/{camp}/timeline").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(f"{PROJECTS}/{uuid.uuid4()}/timeline").status_code == 401


@pytest.mark.usefixtures("person")
class TestGetEstimates:
    def test_the_projects_estimate_and_its_running_work_items(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        """F156.8, F156.12, F156.13: what the page reads each minute is what
        its head and its timeline's work items carry, computed again, the
        running step's figures with it."""
        camp = _make(container, name="Camp", environment_id=environment.id)
        tents = _running(container, session, camp, environment, "Pitching the tents")
        fire = _running(container, session, camp, environment, "Laying the fire")
        water = _running(container, session, camp, environment, "Fetching water")
        timed(session, water.id, "code-writer", 20)
        turn_in_flight(session, tents)
        listed(session, tents.id, "code-writer", pending=3)
        listed(session, fire.id, "code-writer", running=30, marked=True)
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp}/estimates")

        assert response.status_code == 200
        body = response.get_json()
        # Its running step's seconds move from one read to the next.
        ran = body["estimate"].pop("ran_seconds")
        assert 30 * 60 <= ran < 31 * 60
        assert body["work_items"][1]["estimate"].pop("ran_seconds") == ran
        outrun = {
            "minutes": None,
            "longer_than_usual": "outrun",
            "marked": True,
            "kind": "code-writer",
            "step_figures": [
                {
                    "kind": "code-writer",
                    "label": "The step that runs",
                    "so_far_minutes": 30,
                    "normal_minutes": 20,
                    "slow_minutes": 20,
                    "longest_minutes": 20,
                    "timings": 10,
                }
            ],
            "run_figures": None,
        }
        assert body == {
            "estimate": {**outrun, "item_id": str(fire.id)},
            "work_items": [
                {
                    "id": str(tents.id),
                    "estimate": {
                        "minutes": 60,
                        "longer_than_usual": None,
                        "marked": False,
                        "kind": None,
                        "ran_seconds": 0,
                        "step_figures": [],
                        "run_figures": {
                            "so_far_minutes": 0,
                            "normal_minutes": 60,
                            "slow_minutes": 95,
                        },
                    },
                },
                {"id": str(fire.id), "estimate": outrun},
            ],
        }
        head = client.get(f"{PROJECTS}/{camp}").get_json()["estimate"]
        assert 30 * 60 <= head.pop("ran_seconds") < 31 * 60
        assert head == body["estimate"]
        works = {
            item["id"]: item["work"]["estimate"]
            for item in client.get(f"{PROJECTS}/{camp}/timeline").get_json()["items"]
            if item["work"] is not None
        }
        assert 30 * 60 <= works[str(fire.id)].pop("ran_seconds") < 31 * 60
        assert [works[each["id"]] for each in body["work_items"]] == [
            each["estimate"] for each in body["work_items"]
        ]

    def test_a_project_with_no_badge_to_show(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client)

        response = client.get(f"{PROJECTS}/{camp}/estimates")

        assert (response.status_code, response.get_json()) == (
            200,
            {"estimate": None, "work_items": []},
        )

    def test_an_unknown_project_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{PROJECTS}/{unknown}/estimates")

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {unknown} was not found"

    def test_an_id_that_is_no_uuid_is_not_found(
        self, client: FlaskClient, unrouted_requests: UnroutedRequests
    ) -> None:
        _sign_in(client)

        assert client.get(f"{PROJECTS}/camp/estimates").status_code == 404
        unrouted_requests.expect_no_id("camp")

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        camp = _make(container, name="Camp")
        _sign_in(client, roles=())

        assert client.get(f"{PROJECTS}/{camp}/estimates").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(f"{PROJECTS}/{uuid.uuid4()}/estimates")

        assert response.status_code == 401
