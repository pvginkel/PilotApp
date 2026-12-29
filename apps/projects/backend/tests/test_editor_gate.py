"""Pilot's one role: every call, reads included, requires the `editor` role.

The read and the write are the task endpoints on a task that runs until it is
cancelled, so a request the gate lets through answers 200 and one it refuses
answers 403 with the task untouched. A task answers only the subject that
started it, so the task runs under the caller's subject: what decides the
outcome is the caller's role, not the task's owner.
"""

import logging
from collections.abc import Generator
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from pydantic import BaseModel
from werkzeug.test import TestResponse

from app.schemas.task_schema import TaskStatus
from app.services.base_task import BaseTask, ProgressHandle
from tests.support.core import RunningCore
from tests.support.sign_in import sign_in

SUBJECT = "someone"


class _Result(BaseModel):
    cancelled: bool


class _RunsUntilCancelled(BaseTask):
    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        self._cancelled.wait(timeout=30)
        return _Result(cancelled=self.is_cancelled)


def _running_task(app: Flask) -> Generator[str]:
    task = _RunsUntilCancelled()
    started = app.container.task_service().start_task(task, caller_subject=SUBJECT)
    try:
        yield started.task_id
    finally:
        # The app fixture's shutdown waits for running tasks.
        task.cancel()


@pytest.fixture
def task_id(app: Flask) -> Generator[str]:
    yield from _running_task(app)


@pytest.fixture
def oidc_task_id(oidc_app: Flask) -> Generator[str]:
    yield from _running_task(oidc_app)


def _read(client: FlaskClient, task_id: str, **kwargs: Any) -> TestResponse:
    return client.get(f"/api/projects/ui/tasks/{task_id}/status", **kwargs)


def _write(client: FlaskClient, task_id: str, **kwargs: Any) -> TestResponse:
    return client.post(f"/api/projects/ui/tasks/{task_id}/cancel", **kwargs)


def _task_status(app: Flask, task_id: str) -> TaskStatus:
    task_info = app.container.task_service().get_task_status(task_id)
    assert task_info is not None
    return task_info.status


class TestThePagesCookie:
    """A person's sign-in, whose token the browser sends as a cookie."""

    @pytest.mark.parametrize("roles", [[], ["admin"], ["reader"]])
    def test_a_person_without_editor_is_refused(
        self, app: Flask, client: FlaskClient, task_id: str, roles: list[str]
    ) -> None:
        sign_in(client, SUBJECT, roles=roles)

        assert _read(client, task_id).status_code == 403
        assert _write(client, task_id).status_code == 403
        assert _task_status(app, task_id) != TaskStatus.CANCELLED

    def test_a_person_with_editor_is_served(
        self, app: Flask, client: FlaskClient, task_id: str
    ) -> None:
        sign_in(client, SUBJECT, roles=["editor"])

        read = _read(client, task_id)
        assert read.status_code == 200
        assert read.get_json()["task_id"] == task_id

        assert _write(client, task_id).status_code == 200
        assert _task_status(app, task_id) == TaskStatus.CANCELLED


class TestABearer:
    """The token of a call with an Authorization header."""

    @staticmethod
    def _bearer(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    @pytest.mark.parametrize("roles", [[], ["admin"], ["reader"]])
    def test_token_without_editor_is_refused(
        self,
        oidc_app: Flask,
        oidc_client: FlaskClient,
        oidc_task_id: str,
        core: RunningCore,
        roles: list[str],
    ) -> None:
        headers = self._bearer(core.token(SUBJECT, roles))

        assert _read(oidc_client, oidc_task_id, headers=headers).status_code == 403
        assert _write(oidc_client, oidc_task_id, headers=headers).status_code == 403
        assert _task_status(oidc_app, oidc_task_id) != TaskStatus.CANCELLED

    def test_token_with_the_editor_role_is_served(
        self,
        oidc_app: Flask,
        oidc_client: FlaskClient,
        oidc_task_id: str,
        core: RunningCore,
    ) -> None:
        headers = self._bearer(core.token(SUBJECT))

        assert _read(oidc_client, oidc_task_id, headers=headers).status_code == 200
        assert _write(oidc_client, oidc_task_id, headers=headers).status_code == 200
        assert _task_status(oidc_app, oidc_task_id) == TaskStatus.CANCELLED

    def test_a_signed_in_request_logs_the_subject_and_never_the_email(
        self,
        oidc_client: FlaskClient,
        oidc_task_id: str,
        core: RunningCore,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        email = "ada.logged@example.com"
        token = core.token(SUBJECT, email=email)

        with caplog.at_level(logging.INFO):
            assert (
                _read(
                    oidc_client, oidc_task_id, headers=self._bearer(token)
                ).status_code
                == 200
            )

        messages = [record.getMessage() for record in caplog.records]
        for expected in (
            "Token validated successfully for subject=",
            "Request authenticated: subject=",
        ):
            assert any(
                expected in message and f"subject={SUBJECT}" in message
                for message in messages
            ), expected
        assert not [message for message in messages if email in message]

    def test_no_token_is_unauthenticated(
        self, oidc_client: FlaskClient, oidc_task_id: str
    ) -> None:
        assert _read(oidc_client, oidc_task_id).status_code == 401


def test_with_sign_in_off_every_call_is_served(
    app: Flask, client: FlaskClient, task_id: str
) -> None:
    """The dev stack runs so: nothing is gated."""
    assert _read(client, task_id).status_code == 200
    assert _write(client, task_id).status_code == 200
