"""The helpers the write-back's tests share."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import quote

from sqlalchemy.orm import Session as DbSession
from werkzeug.wrappers import Request, Response

from app import models
from app.engine.bus import EngineBus
from app.models import Document, Environment, Item, Project, User
from app.models.reference import RecordKind, SessionState
from app.services.container import ServiceContainer
from app.services.fake_controller_records import FakeControllerProblem
from app.services.session_record_service import read_records
from app.services.supervisor import LoopHandle
from app.services.write_back_service import (
    WRITE_BACK_JOB,
    WRITE_BACK_REFUSED,
    WriteBackService,
)
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.support.environments import environment_rows
from tests.support.fake_controller import ServedFakeController
from tests.support.supervisor import RoundsHandle, Supervise

ENV = "env-a"


PATH = "/work/Example/docs/refinement.md"


OTHER = "/work/Example/docs/survey.md"


DECISION = """# Two sites for the camp

The lake or the hill.

```decision id=D1
options:
  - The lake
  - The hill
recommend: The lake
```
"""


REVIEW = "# The survey\n\nNine of ten want the lake.\n"


WRITE_BACK_LOGGER = "app.services.write_back_service"


WAIT = 0.2


"""The tests' wait on a write the controller refuses for a reason of its
own."""


RETRY = 0.01


OWN = FakeControllerProblem(500, "something", "its own")


def _service(
    container: ServiceContainer,
    supervise: Supervise,
    engine_bus: EngineBus | None = None,
    *,
    wait: float = WAIT,
) -> tuple[WriteBackService, LifecycleCoordinator]:
    """The write-backs, hearing `engine_bus`: a bus of their own unless one
    is given, so that the session app's bus keeps no subscriber of a test's;
    a write the controller refuses for a reason of its own made again for
    `wait`."""
    supervisor, coordinator = supervise(container)
    write_backs = WriteBackService(
        container=container,
        supervisor=supervisor,
        session_streams=container.session_stream_service(),
        engine_bus=EngineBus() if engine_bus is None else engine_bus,
        refusal_wait_seconds=wait,
        refusal_retry_seconds=RETRY,
    )
    return write_backs, coordinator


def _run(
    db: DbSession, container: ServiceContainer, project: Project
) -> models.Session:
    """A work item's Session in the environment, its run ended, its
    environment's row with it."""
    if db.get(Environment, ENV) is None:
        db.add_all(environment_rows(ENV, "Env-A", last_state="running"))
    run = models.Session(
        project_id=project.id,
        environment_id=ENV,
        kind_code="work",
        cwd="/work/Example",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
    )
    db.add(run)
    db.flush()
    container.record_service().place_work(
        project, run, "Refining the camp", repo="example/Example"
    )
    container.record_service().work_done(run.id, datetime.now(UTC))
    return run


def _registered(
    db: DbSession,
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    text: str = DECISION,
    path: str = PATH,
) -> Item:
    """A document the run registered, read at its end as written."""
    documents = container.document_service()
    item = documents.register(project, run, path).item
    documents.publish_read(db.get_one(Document, item.id), text, run.id)
    return item


def _kept_open(
    db: DbSession, container: ServiceContainer, project: Project, run: models.Session
) -> Item:
    """Another document the run registered, left open: no continuation takes
    the answers of the run's documents, and their Undo stays (review 1)."""
    return _registered(db, container, project, run, REVIEW, OTHER)


def _answer(
    db: DbSession, container: ServiceContainer, item: Item, person: User, answer: str
) -> None:
    """The person's answer to the decision, which closes it."""
    container.record_service().answer(
        db.get_one(Document, item.id), "D1", person, answer
    )


def _write_back(
    write_backs: WriteBackService,
    run_id: uuid.UUID,
    between: Callable[[int], None] | None = None,
) -> None:
    """The write-back's run, as its loop calls it; `between` called with the
    count of its waits so far before each wait between two rounds."""
    name = f"{WRITE_BACK_JOB}:{run_id}"
    handle = LoopHandle(name) if between is None else RoundsHandle(name, between)
    write_backs.write_back((run_id,), handle)


def _document(db: DbSession, item: Item) -> Document:
    return db.get_one(Document, item.id, populate_existing=True)


def _servers(db: DbSession, run_id: uuid.UUID) -> list[tuple[int | None, object]]:
    """The Session's `server` records: each one's Turn and payload."""
    return [
        (stored.turn, stored.record.payload)
        for stored in read_records(db, run_id, kind=RecordKind.SERVER, limit=100)
    ]


def _writes(fake: ServedFakeController) -> list[str]:
    return [
        call for call in fake.calls if call.startswith(f"PUT /environments/{ENV}/file")
    ]


def _write_of(path: str) -> str:
    return f"PUT /environments/{ENV}/file?path={quote(path, safe='')}"


def _refused(item: Item, path: str, reason: str) -> dict[str, str]:
    return {
        "type": WRITE_BACK_REFUSED,
        "item": str(item.id),
        "path": path,
        "reason": reason,
    }


class _Stopped(Exception):
    """A test's end of a run between two of its rounds."""


class _WriteWatched(ServedFakeController):
    """The fake, calling `on_write` with the path before it answers a write,
    and answering `refusal` instead while it is set."""

    def __init__(self, keepalive_seconds: float) -> None:
        super().__init__(keepalive_seconds)
        self.on_write: Callable[[str], None] | None = None
        self.refusal: FakeControllerProblem | None = None

    def _write_file(self, request: Request, env_id: str) -> Response:
        if self.on_write is not None:
            self.on_write(request.args["path"])
        if self.refusal is not None:
            raise self.refusal
        return super()._write_file(request, env_id)
