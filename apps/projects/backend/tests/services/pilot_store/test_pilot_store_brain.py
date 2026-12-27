"""`pilot-store`, the brain's tools (TD §4.5, F86): the gate that admits a chat's or a job's Session while its turn runs."""

import pytest
from sqlalchemy.orm import Session as DbSession

from app.exceptions import AuthenticationException, AuthorizationException
from app.models import Environment, Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer
from app.services.pilot_store_brain import Brain
from tests.services.pilot_store.support import TOKEN, _brain, _service


class TestPilotStoreServiceAdmit:
    @pytest.mark.parametrize("kind", ["chat", "job"])
    def test_a_chats_or_a_jobs_bearer_names_its_session_while_its_turn_runs(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: str,
    ) -> None:
        run = _brain(session, project, environment, kind)
        _brain(session, project, environment, kind, token="another-token")

        brain = _service(container).admit(f"Bearer {TOKEN}")

        assert brain == Brain(run.id, project.id, kind)

    @pytest.mark.parametrize(
        ("authorization", "message"),
        [
            (None, "Cannot call pilot-store because the request carries no bearer"),
            (
                f"bearer {TOKEN}",
                "Cannot call pilot-store because the request carries no bearer",
            ),
            (
                "Bearer an-unknown-token",
                "Cannot call pilot-store because no session has the request's bearer",
            ),
        ],
    )
    def test_no_bearer_or_one_no_session_has_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        authorization: str | None,
        message: str,
    ) -> None:
        _brain(session, project, environment)

        with pytest.raises(AuthenticationException) as refused:
            _service(container).admit(authorization)

        assert refused.value.message == message

    def test_a_work_items_bearer_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment, "work")

        with pytest.raises(AuthorizationException) as refused:
            _service(container).admit(f"Bearer {TOKEN}")

        assert refused.value.message == (
            f"Cannot call pilot-store because session {run.id} is a work session,"
            " not a chat's or a job's"
        )

    @pytest.mark.parametrize(
        "state",
        [
            SessionState.HELD,
            SessionState.STARTING,
            SessionState.IDLE,
            SessionState.STOPPED,
            SessionState.ENDED,
            SessionState.FAILED,
        ],
    )
    def test_a_session_whose_turn_does_not_run_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        state: SessionState,
    ) -> None:
        run = _brain(session, project, environment, state=state)

        with pytest.raises(AuthorizationException) as refused:
            _service(container).admit(f"Bearer {TOKEN}")

        assert refused.value.message == (
            f"Cannot call pilot-store because session {run.id} has no turn running"
        )
