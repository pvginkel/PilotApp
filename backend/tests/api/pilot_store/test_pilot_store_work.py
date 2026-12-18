"""`pilot-store`'s routes (TD §4.5, F86): the REST calls Pilot's MCP server makes for the brain's tools that stop and finish work, ask a writer and add researches."""

from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Effect,
    Environment,
    Item,
    Project,
    ResearchAssignment,
    Work,
    WriterQuestion,
)
from app.models.reference import ProjectState, SessionState
from app.services.container import ServiceContainer
from tests.api.pilot_store.support import (
    FINISH,
    RESEARCHES,
    STOPS,
    WRITER_QUESTIONS,
    _bearer,
    _brain,
    _decision,
    _error,
    _registered,
    _work,
)


class TestStopWork:
    """`POST /tools/pilot-store/stops`: `stop_work(item, reason)`."""

    def test_a_stop_is_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)

        response = client.post(STOPS, json={"item": str(work.id)}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Stopped · Pitching the tent"}
        session.refresh(work)
        assert work.state_code == SessionState.STOPPED

    def test_with_a_reason_it_is_closed_for_good_and_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)
        reason = "Replaced by the pitching that takes the groundsheet in"

        response = client.post(
            STOPS, json={"item": str(work.id), "reason": reason}, headers=_bearer()
        )

        assert response.status_code == 200, response.get_json()
        assert response.get_json() == {"effect": "Closed · Pitching the tent"}
        session.refresh(work)
        assert work.state_code == SessionState.STOPPED
        item = session.get_one(Item, work.id, populate_existing=True)
        assert item.done_cause_code == "cancelled"
        assert session.get_one(Work, work.id, populate_existing=True).done_note == (
            reason
        )

    def test_a_close_the_record_refuses_is_409_with_the_reason(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)
        work.state_code = SessionState.ENDED
        # Committed, so that the refused call's rollback keeps it.
        session.commit()

        response = client.post(
            STOPS,
            json={"item": str(work.id), "reason": "Replaced"},
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot close Pitching the tent because its session has ended"
        )

    @pytest.mark.parametrize(
        "body",
        [{"item": "work"}, {"item": "{item}", "reason": ""}],
        ids=["not-an-items-id", "an-empty-reason"],
    )
    def test_a_body_that_is_not_an_item_and_a_reason_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        _brain(session, project, environment)
        work = _work(session, container, project)
        body = {**body, "item": body["item"].replace("{item}", str(work.id))}

        response = client.post(STOPS, json=body, headers=_bearer())

        assert response.status_code == 400
        session.refresh(work)
        assert work.state_code == SessionState.HELD

    def test_an_unknown_item_is_404_and_a_prose_item_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _decision(container, project, run)
        # Committed, so that the refused call's rollback keeps it.
        session.commit()
        unknown = "0f8a1c2e-5b7d-4e3a-9c61-2d4f8b0e7a15"

        missing = client.post(STOPS, json={"item": unknown}, headers=_bearer())
        prose = client.post(STOPS, json={"item": str(item.id)}, headers=_bearer())

        assert missing.status_code == 404
        assert prose.status_code == 409
        assert _error(prose) == "Cannot stop Which tent? because it is no work item"


class TestFinish:
    """`POST /tools/pilot-store/finish`: `finish()`."""

    def test_the_finish_is_200_with_its_effect_line(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        run = _brain(session, project, environment)

        response = client.post(FINISH, json={}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Finished · Camp"}
        session.refresh(project)
        session.refresh(run)
        assert project.state_code == ProjectState.FINISHED
        assert run.state_code == SessionState.STOPPED

    def test_with_archive_the_project_is_archived_with_the_finish(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        _brain(session, project, environment)

        response = client.post(FINISH, json={"archive": True}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Finished and archived · Camp"}
        session.refresh(project)
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, True)
        assert (
            session.scalars(
                select(Item).where(Item.kind_code == "archive_question")
            ).all()
            == []
        )

    def test_archive_false_is_a_plain_finish(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        project.name = "Camp"
        _brain(session, project, environment)

        response = client.post(FINISH, json={"archive": False}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"effect": "Finished · Camp"}
        session.refresh(project)
        assert (project.state_code, project.archived) == (ProjectState.FINISHED, False)

    @pytest.mark.parametrize(
        "body", [{"archive": "perhaps"}, {"archive": True, "keep": True}]
    )
    def test_a_body_that_is_not_the_requests_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        project.state_code = ProjectState.OPEN
        project.slug = "camp"
        _brain(session, project, environment)
        session.commit()

        response = client.post(FINISH, json=body, headers=_bearer())

        assert response.status_code == 400
        session.refresh(project)
        assert project.state_code == ProjectState.OPEN

    def test_a_draft_is_409(
        self,
        client: FlaskClient,
        session: DbSession,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment)
        # Committed, so that the refused call's rollback keeps it.
        session.commit()

        response = client.post(FINISH, json={}, headers=_bearer())

        assert response.status_code == 409
        assert _error(response) == (
            "Cannot finish the untitled project because it is a draft"
        )
        assert session.scalars(select(Effect)).all() == []


class TestAskWriter:
    """`POST /tools/pilot-store/writer-questions`: `ask_writer(block,
    question)`, the block's id naming its document (R8)."""

    def test_a_question_is_201_with_the_blocks_asked(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        response = client.post(
            WRITER_QUESTIONS,
            json={"block": f"{item.id}/Q2", "question": "Which lake?"},
            headers=_bearer(),
        )

        assert response.status_code == 201
        assert response.get_json() == {"blocks": ["Q2"]}
        [question] = session.scalars(select(WriterQuestion))
        assert question.question == "Which lake?"

    @pytest.mark.parametrize(
        "body",
        [
            {"block": "Q2", "question": "Which lake?"},
            {"block": "{item}/Q2", "question": ""},
            {"question": "Which lake?"},
            {"document": "{item}", "block": "{item}/Q2", "question": "Which lake?"},
        ],
        ids=["a-local-id", "an-empty-question", "no-block", "a-document"],
    )
    def test_a_body_that_is_not_a_block_and_a_question_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)

        response = client.post(
            WRITER_QUESTIONS,
            json={key: value.format(item=item.id) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_a_chats_question_is_403(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "chat")
        item = _registered(session, container, project, environment)

        response = client.post(
            WRITER_QUESTIONS,
            json={"block": f"{item.id}/Q2", "question": "Which lake?"},
            headers=_bearer(),
        )

        assert response.status_code == 403

    def test_a_block_the_document_lacks_is_404_and_one_asked_again_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        item = _registered(session, container, project, environment)
        # Committed, so that a refused call's rollback keeps it.
        session.commit()

        def ask(local_id: str) -> Any:
            return client.post(
                WRITER_QUESTIONS,
                json={"block": f"{item.id}/{local_id}", "question": "Which?"},
                headers=_bearer(),
            )

        assert ask("Q9").status_code == 404
        assert ask("Q1").status_code == 201
        again = ask("Q1")
        assert again.status_code == 409
        assert _error(again).endswith(
            "because its writer was asked about block Q1 already"
        )


class TestAddResearches:
    """`POST /tools/pilot-store/researches`: `add_researches(item, blocks)`, a
    worker's run already going named for blocks (F65.5; DB 292, 293)."""

    def test_a_run_going_is_named_201_with_every_block_it_is_named_for(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _work(session, container, project)

        response = client.post(
            RESEARCHES,
            json={"item": str(run.id), "blocks": [f"{document.id}/Q1"]},
            headers=_bearer(),
        )

        assert response.status_code == 201
        assert response.get_json() == {"blocks": [f"{document.id}/Q1"]}
        [assignment] = session.scalars(select(ResearchAssignment)).all()
        assert assignment.work_id == run.id

    @pytest.mark.parametrize(
        "body",
        [
            {"item": "{run}", "blocks": []},
            {"item": "{run}", "blocks": ["Q1"]},
            {"blocks": ["{item}/Q1"]},
            {"item": "{run}", "blocks": ["{item}/Q1"], "reason": "Waits on it"},
        ],
        ids=["no-block", "a-local-id", "no-item", "a-stray-key"],
    )
    def test_a_body_that_is_not_an_item_and_its_blocks_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, Any],
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _work(session, container, project)

        def filled(value: Any) -> Any:
            if isinstance(value, list):
                return [filled(each) for each in value]
            return value.format(run=run.id, item=document.id)

        response = client.post(
            RESEARCHES,
            json={key: filled(value) for key, value in body.items()},
            headers=_bearer(),
        )

        assert response.status_code == 400

    def test_a_block_the_document_lacks_is_404_and_a_stopped_run_409(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        _brain(session, project, environment, "job")
        document = _registered(session, container, project, environment)
        run = _work(session, container, project)
        # Committed, so that a refused call's rollback keeps it.
        session.commit()

        def name(local_id: str) -> Any:
            return client.post(
                RESEARCHES,
                json={"item": str(run.id), "blocks": [f"{document.id}/{local_id}"]},
                headers=_bearer(),
            )

        assert name("Q9").status_code == 404
        run.state_code = SessionState.STOPPED
        session.commit()
        stopped = name("Q1")
        assert stopped.status_code == 409
        assert _error(stopped) == (
            "Cannot name blocks to Pitching the tent because it is not going on:"
            " its session is stopped"
        )
        assert session.scalars(select(ResearchAssignment)).all() == []
