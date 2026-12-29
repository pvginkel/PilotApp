"""Whose a task is: who started it alone can read, cancel or remove it."""

import threading
from typing import Any

from flask.testing import FlaskClient
from pydantic import BaseModel

from app.services.base_task import BaseTask, ProgressHandle
from tests.support.signing_core import SigningCore

TASKS = "/api/core/ui/tasks"


class Ran(BaseModel):
    """A `Held` task's answer."""


class Held(BaseTask):
    """A task that runs until `free` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.free = threading.Event()

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        assert self.free.wait(10)
        return Ran()


def _statuses(browser: FlaskClient, task: str) -> dict[str, int]:
    """What each call on the task answers there."""
    return {
        "status": browser.get(f"{TASKS}/{task}/status").status_code,
        "remove": browser.delete(f"{TASKS}/{task}").status_code,
        "cancel": browser.post(f"{TASKS}/{task}/cancel").status_code,
    }


class TestWhoseATaskIs:
    def test_to_anyone_but_who_started_it_there_is_none(
        self, signing_core: SigningCore
    ) -> None:
        tasks = signing_core.container.task_service()
        held = [Held(), Held()]
        adas = tasks.start_task(held[0], caller_subject="subject-ada").task_id
        nobodys = tasks.start_task(held[1]).task_id
        ada = signing_core.signed_in()
        bob = signing_core.signed_in(subject="subject-bob")

        nothing = {"status": 404, "remove": 404, "cancel": 404}
        assert _statuses(bob, adas) == nothing
        assert _statuses(ada, nobodys) == nothing
        # It isn't over yet, so there is nothing to remove.
        assert _statuses(ada, adas) == {"status": 200, "remove": 404, "cancel": 200}
        for task in held:
            task.free.set()
