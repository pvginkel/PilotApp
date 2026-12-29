"""/api/projects/ui/items: the live event each of the signed-in person's acts sends
(F80.2), a person's request of a wait (F27.3), and Stop and take over (F28.9)."""

import json
import uuid
from collections.abc import Iterator
from queue import Empty
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.models import Item, Project, User, WaitFiring
from app.models.reference import FiringCause, ProjectState, SessionState
from app.services.container import ServiceContainer
from app.services.project_event_service import ProjectEventService
from app.services.sse_connection_manager import SSEConnection
from app.utils.after_commit import clear_after_commit_callbacks
from app.utils.sender import SENDER_HEADER
from tests.api.items.support import (
    ACTION,
    DECISION,
    ITEMS,
    NOTICE,
    RECOMMENDED,
    _bear,
    _done,
    _entry,
    _error,
    _sign_in,
)
from tests.support.working_on import Camp


@pytest.fixture
def second_browser(
    container: ServiceContainer, person: User
) -> Iterator[SSEConnection]:
    """ada's connection in another browser, with the live event's service on
    the app's bus."""
    clear_after_commit_callbacks()
    bus = container.engine_bus()
    manager = container.sse_connection_manager()
    service = ProjectEventService(container, bus, manager)
    connection = manager.on_connect("ada-other-browser", person.subject)
    yield connection
    manager.on_disconnect(connection)
    bus.unsubscribe(service.deliver)
    clear_after_commit_callbacks()


def _heard(connection: SSEConnection) -> list[dict[str, Any]]:
    queued = []
    while True:
        try:
            frame = connection.next_frame(timeout=0)
        except Empty:
            return queued
        assert frame is not None
        queued.append(json.loads(frame.removeprefix("data: ")))


@pytest.mark.usefixtures("person")
class TestTheLiveEvent:
    @pytest.mark.parametrize(
        ("kind", "text", "path", "body"),
        [
            ("decision", DECISION, "blocks/D1/answer", {"answer": "Dome"}),
            ("action", ACTION, "blocks/A1/done", {"note": "Stored"}),
            ("document", RECOMMENDED, "done", None),
            ("notice", NOTICE, "read", None),
            ("review", NOTICE, "reviewed", None),
        ],
    )
    def test_a_write_is_heard_once_in_another_browser(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        second_browser: SSEConnection,
        kind: str,
        text: str,
        path: str,
        body: dict[str, str] | None,
    ) -> None:
        item = _bear(container, camp, run, kind, text)
        _sign_in(client)
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(f"{ITEMS}/{item.id}/{path}", json=body)

        assert response.status_code == 204
        assert _heard(second_browser) == [
            {"type": "project_changed", "payload": {"project_id": str(camp.id)}}
        ]

    @pytest.mark.parametrize(
        ("kind", "text", "path", "body"),
        [
            ("decision", DECISION, "blocks/D1/answer", {"answer": "Dome"}),
            ("notice", NOTICE, "read", None),
        ],
    )
    def test_a_write_names_the_page_that_sent_it(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        second_browser: SSEConnection,
        kind: str,
        text: str,
        path: str,
        body: dict[str, str] | None,
    ) -> None:
        item = _bear(container, camp, run, kind, text)
        _sign_in(client)
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(
            f"{ITEMS}/{item.id}/{path}", json=body, headers={SENDER_HEADER: "page1"}
        )

        assert response.status_code == 204
        assert _heard(second_browser) == [
            {
                "type": "project_changed",
                "payload": {"project_id": str(camp.id), "sender": "page1"},
            }
        ]

    def test_undo_is_heard_in_another_browser(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        second_browser: SSEConnection,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        client.post(f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"})
        _heard(second_browser)

        client.post(f"{ITEMS}/{item.id}/undo")

        assert _heard(second_browser) == [
            {"type": "project_changed", "payload": {"project_id": str(camp.id)}}
        ]

    def test_a_refused_write_is_heard_nowhere(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        second_browser: SSEConnection,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(f"{ITEMS}/{item.id}/undo")

        assert response.status_code == 409
        assert _heard(second_browser) == []

    def test_finish_is_heard_in_another_browser(
        self,
        client: FlaskClient,
        camp: Project,
        second_browser: SSEConnection,
    ) -> None:
        _sign_in(client)
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(
            f"/api/projects/ui/projects/{camp.id}/transitions",
            json={"kind": "finished"},
        )

        assert response.status_code == 201
        assert _heard(second_browser) == [
            {"type": "project_changed", "payload": {"project_id": str(camp.id)}}
        ]


def _wait(
    container: ServiceContainer, session: Session, camp: Project, run: models.Session
) -> Item:
    """An open card wait of `camp`'s, opened."""
    camp.state_code = ProjectState.OPEN
    camp.slug = "camp"
    session.flush()
    return container.wait_service().add_card_wait(
        camp, run, "SR-4 is done", ["SR-4"], ["Done"], None
    )


def _requests(
    session: Session, wait: Item
) -> list[tuple[FiringCause, uuid.UUID | None]]:
    return [
        (firing.cause_code, firing.requested_by_user_id)
        for firing in session.scalars(
            select(WaitFiring).where(WaitFiring.wait_id == wait.id)
        )
    ]


@pytest.mark.usefixtures("person")
class TestRequest:
    """A person's request of a wait, its head's button (F27.3)."""

    def test_the_request_fires_the_wait(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        person: User,
    ) -> None:
        wait = _wait(container, session, camp, run)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{wait.id}/request")

        assert response.status_code == 204
        assert response.data == b""
        assert _requests(session, wait) == [(FiringCause.REQUESTED, person.id)]

    def test_a_wait_that_takes_no_request_now_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        wait = _wait(container, session, camp, run)
        _sign_in(client)
        client.post(f"{ITEMS}/{wait.id}/request")

        response = client.post(f"{ITEMS}/{wait.id}/request")

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot request a firing of item {wait.id} because Pilot is checking"
        )
        assert len(_requests(session, wait)) == 1

    def test_an_item_that_is_no_wait_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/request")

        assert response.status_code == 409
        assert _error(response).endswith("a notice item takes no request")

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        unknown = uuid.uuid4()
        _sign_in(client)

        response = client.post(f"{ITEMS}/{unknown}/request")

        assert response.status_code == 404
        assert _error(response) == f"Item {unknown} was not found"

    def test_a_caller_without_a_handle_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        wait = _wait(container, session, camp, run)
        _sign_in(client, subject="subject-newcomer")

        response = client.post(f"{ITEMS}/{wait.id}/request")

        assert response.status_code == 409
        assert _error(response).endswith("you have not chosen your handle yet")
        assert _requests(session, wait) == []

    def test_without_editor_it_is_refused(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        wait = _wait(container, session, camp, run)
        _sign_in(client, roles=())

        assert client.post(f"{ITEMS}/{wait.id}/request").status_code == 403


PITCH = """# Where do we pitch?

```question id=Q1
```

```decision id=D1
options:
  - Lake
  - Hill
```
"""


@pytest.fixture
def working(container: ServiceContainer, session: Session, person: User) -> Camp:
    """A project's record of Pilot's work, ada a member."""
    return Camp(container, session)


def _under_its_pass(working: Camp) -> tuple[Item, models.Session]:
    """A document a worker registered, read, and its pass running."""
    run = working.worker()
    pitch = working.registered(run, PITCH)
    working.ended(run)
    return pitch, working.job_after(run)


class TestTakeOver:
    def test_it_stops_the_pass_and_the_document_is_the_callers(
        self,
        client: FlaskClient,
        working: Camp,
        person: User,
        second_browser: SSEConnection,
    ) -> None:
        pitch, job = _under_its_pass(working)
        _sign_in(client)
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(f"{ITEMS}/{pitch.id}/take-over")

        assert response.status_code == 204
        assert response.data == b""
        working.session.refresh(job)
        assert (job.state_code, job.stopped_by_user_id) == (
            SessionState.STOPPED,
            person.id,
        )
        assert _entry(client, working.project, pitch)["pilots_work"] is None
        assert {
            "type": "project_changed",
            "payload": {"project_id": str(working.project.id)},
        } in _heard(second_browser)

    def test_a_document_pilot_is_not_working_on_is_refused_with_why(
        self, client: FlaskClient, working: Camp
    ) -> None:
        pitch, job = _under_its_pass(working)
        working.ended(job)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{pitch.id}/take-over")

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot stop and take over item {pitch.id} because Pilot is not"
            " working on it"
        )

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.post(f"{ITEMS}/{uuid.uuid4()}/take-over")

        assert response.status_code == 404

    def test_without_the_editor_role_it_is_forbidden(
        self, client: FlaskClient, working: Camp
    ) -> None:
        pitch, job = _under_its_pass(working)
        _sign_in(client, roles=())

        assert client.post(f"{ITEMS}/{pitch.id}/take-over").status_code == 403
        assert job.state_code == SessionState.RUNNING

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.post(f"{ITEMS}/{uuid.uuid4()}/request").status_code == 401
        response = oidc_client.post(f"{ITEMS}/{uuid.uuid4()}/take-over")

        assert response.status_code == 401


CUT_OVER = """# The cut-over

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-02T09:00:00Z
```
"""


def _run_waits(working: Camp) -> tuple[Item, Item]:
    """A claimed action whose work item asked the person a question, its
    turn and the job after it ended: the held document and the question."""
    writer = working.worker()
    cut_over = working.registered(writer, CUT_OVER)
    working.ended(writer)
    working.ended(working.job_after(writer))
    doing = working.worker(conversation="conversation-2")
    working.claim(cut_over, "A1", doing)
    question = working.registered(doing, PITCH)
    working.ended(doing)
    working.ended(working.job_after(doing))
    return cut_over, question


class TestCancel:
    def test_it_ends_the_run_and_the_action_is_the_callers(
        self,
        client: FlaskClient,
        working: Camp,
        person: User,
        second_browser: SSEConnection,
    ) -> None:
        cut_over, question = _run_waits(working)
        _sign_in(client)
        assert _entry(client, working.project, question)["cancel"] is not None
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(f"{ITEMS}/{question.id}/cancel")

        assert response.status_code == 204
        assert response.data == b""
        working.session.refresh(question)
        assert _done(question) == ("cancelled", person.id)
        entry = _entry(client, working.project, cut_over)
        assert entry["pilots_work"] is None
        (block,) = [part["block"] for part in entry["body"] if part["type"] == "block"]
        assert block["claim"]["undone"] is True
        assert {
            "type": "project_changed",
            "payload": {"project_id": str(working.project.id)},
        } in _heard(second_browser)

    def test_a_document_whose_run_holds_nothing_is_refused_with_why(
        self, client: FlaskClient, working: Camp
    ) -> None:
        pitch, job = _under_its_pass(working)
        working.ended(job)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{pitch.id}/cancel")

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot cancel item {pitch.id} because its run holds no block of"
            " another document"
        )

    def test_an_unknown_item_is_not_found(self, client: FlaskClient) -> None:
        _sign_in(client)

        response = client.post(f"{ITEMS}/{uuid.uuid4()}/cancel")

        assert response.status_code == 404

    def test_without_the_editor_role_it_is_forbidden(
        self, client: FlaskClient, working: Camp
    ) -> None:
        _, question = _run_waits(working)
        _sign_in(client, roles=())

        assert client.post(f"{ITEMS}/{question.id}/cancel").status_code == 403
        assert question.done_at is None

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(f"{ITEMS}/{uuid.uuid4()}/cancel")

        assert response.status_code == 401


class TestWhilePilotWorks:
    def test_an_answer_on_a_document_under_its_pass_is_refused_with_why(
        self, client: FlaskClient, working: Camp
    ) -> None:
        pitch, _ = _under_its_pass(working)
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{pitch.id}/blocks/D1/answer", json={"answer": "Lake"}
        )

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot answer block D1 of item {pitch.id} because Pilot is working"
            " on the item"
        )

    def test_an_answer_on_a_held_block_is_refused_with_why(
        self, client: FlaskClient, working: Camp
    ) -> None:
        pitch, job = _under_its_pass(working)
        working.ended(job)
        working.research(pitch, "Q1", working.worker(conversation="conversation-2"))
        _sign_in(client)

        response = client.post(
            f"{ITEMS}/{pitch.id}/blocks/Q1/answer", json={"answer": "The lake"}
        )

        assert response.status_code == 409
        assert _error(response).endswith("because Pilot is working on block Q1")


@pytest.mark.usefixtures("person")
class TestFold:
    """`POST /api/projects/ui/items/<id>/fold` and `/unfold` (F12.3; DB 316 to 321)."""

    def test_a_fold_shows_on_the_timeline_and_tells_every_page(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
        second_browser: SSEConnection,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        assert _entry(client, camp, item)["folded"] is False
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(f"{ITEMS}/{item.id}/fold")

        assert response.status_code == 204
        assert response.data == b""
        entry = _entry(client, camp, item)
        assert (entry["folded"], entry["done"]) == (True, None)
        assert _heard(second_browser) == [
            {"type": "project_changed", "payload": {"project_id": str(camp.id)}}
        ]

    def test_an_unfold_shows_on_the_timeline_and_tells_every_page(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        second_browser: SSEConnection,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        client.post(f"{ITEMS}/{item.id}/fold")
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(f"{ITEMS}/{item.id}/unfold")

        assert response.status_code == 204
        assert response.data == b""
        assert _entry(client, camp, item)["folded"] is False
        assert _heard(second_browser) == [
            {"type": "project_changed", "payload": {"project_id": str(camp.id)}}
        ]

    @pytest.mark.parametrize("act", ["fold", "unfold"])
    def test_one_that_stands_already_is_taken_and_tells_no_page(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        second_browser: SSEConnection,
        act: str,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        if act == "fold":
            client.post(f"{ITEMS}/{item.id}/fold")
        clear_after_commit_callbacks()
        _heard(second_browser)

        response = client.post(f"{ITEMS}/{item.id}/{act}")

        assert response.status_code == 204
        assert _entry(client, camp, item)["folded"] is (act == "fold")
        assert _heard(second_browser) == []

    def test_a_caller_without_a_handle_folds(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        _sign_in(client, subject="subject-newcomer")

        assert client.post(f"{ITEMS}/{item.id}/fold").status_code == 204
        assert client.post(f"{ITEMS}/{item.id}/unfold").status_code == 204

    def test_its_close_clears_it_and_its_undo_brings_it_back_unfolded(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "decision", DECISION)
        _sign_in(client)
        client.post(f"{ITEMS}/{item.id}/fold")

        client.post(f"{ITEMS}/{item.id}/blocks/D1/answer", json={"answer": "Dome"})
        closed = _entry(client, camp, item)
        client.post(f"{ITEMS}/{item.id}/undo")

        assert (closed["folded"], closed["done"]["cause"]) == (False, "answered")
        entry = _entry(client, camp, item)
        assert (entry["folded"], entry["done"]) == (False, None)

    @pytest.mark.parametrize("act", ["fold", "unfold"])
    def test_a_done_item_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        person: User,
        camp: Project,
        run: models.Session,
        act: str,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        container.record_service().read(item, person)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/{act}")

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot {act} item {item.id} because the item is done"
        )

    @pytest.mark.parametrize("act", ["fold", "unfold"])
    def test_an_item_pilot_is_working_on_conflicts(
        self, client: FlaskClient, working: Camp, act: str
    ) -> None:
        pitch, _ = _under_its_pass(working)
        _sign_in(client)

        response = client.post(f"{ITEMS}/{pitch.id}/{act}")

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot {act} item {pitch.id} because Pilot is working on the item"
        )
        working.session.refresh(pitch)
        assert pitch.folded is False

    def test_a_folded_item_pilot_comes_to_work_on_keeps_its_fold(
        self, client: FlaskClient, working: Camp
    ) -> None:
        run = working.worker()
        pitch = working.registered(run, PITCH)
        working.ended(run)
        _sign_in(client)
        assert client.post(f"{ITEMS}/{pitch.id}/fold").status_code == 204

        job = working.job_after(run)
        pilots = _entry(client, working.project, pitch)
        working.ended(job)

        assert pilots["pilots_work"] is not None
        assert pilots["folded"] is True
        entry = _entry(client, working.project, pitch)
        assert (entry["pilots_work"], entry["folded"]) == (None, True)

    def test_an_archived_projects_item_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        camp: Project,
        run: models.Session,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        camp.archived = True
        session.flush()
        _sign_in(client)

        response = client.post(f"{ITEMS}/{item.id}/fold")

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot fold item {item.id} because its project is archived"
        )

    def test_the_opening_conflicts(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        person: User,
        camp: Project,
    ) -> None:
        opening = container.document_service().bear_opening(
            camp, "Camp", person, "Let's camp.\n"
        )
        _sign_in(client)

        response = client.post(f"{ITEMS}/{opening.id}/fold")

        assert response.status_code == 409
        assert _error(response) == (
            f"Cannot fold item {opening.id} because the opening does not fold"
        )

    @pytest.mark.parametrize("act", ["fold", "unfold"])
    def test_an_unknown_item_is_not_found(self, client: FlaskClient, act: str) -> None:
        _sign_in(client)

        assert client.post(f"{ITEMS}/{uuid.uuid4()}/{act}").status_code == 404

    @pytest.mark.parametrize("act", ["fold", "unfold"])
    def test_without_the_editor_role_it_is_forbidden(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        camp: Project,
        run: models.Session,
        act: str,
    ) -> None:
        item = _bear(container, camp, run, "notice", NOTICE)
        _sign_in(client, roles=())

        assert client.post(f"{ITEMS}/{item.id}/{act}").status_code == 403
        assert item.folded is False

    @pytest.mark.parametrize("act", ["fold", "unfold"])
    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient, act: str
    ) -> None:
        response = oidc_client.post(f"{ITEMS}/{uuid.uuid4()}/{act}")

        assert response.status_code == 401
