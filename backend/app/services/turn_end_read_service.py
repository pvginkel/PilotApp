"""The turn-end read (TD §4.4; F65.1, F89; ruling D1; design 2 §8): once the
turn that ends a work item's run commits, its `result` making the work item
done (decision 44), each document its Session registered is read through the
controller, a stopped environment's too, and published as written; else its
read failed.

The reads run on a loop of their own per Session, `read:<session id>`, after
that commit. Each file is read outside any transaction, and what it gave is
written in a transaction of its own, under the Project's row, the Session's and
the Document's, in the start's lock order, unless the document no longer
awaits its read: Finish closed it, or another process read it first. A file the
controller refuses — nothing at the path, outside `/work`, not a file, over
16 MiB — or a text with faults is a failed read: the document keeps no text and
takes its closes, and a `server` record in no Turn of the Session's log names
its path and why. A read it refuses for a reason of its own — `409 conflict`,
a link loop, a manifest it cannot read the layout from, or the path changed
during the call, which settles; its share unreadable (`503
environment-unreadable`); or any other answer, a `401`, a `422` or a `500`
among them — is made again for `REFUSAL_WAIT_SECONDS` from its first refusal,
the run's reads side by side (`RefusalWaits`), and is then a failed read with
the controller's last answer. A read the controller does not answer raises,
and the loop runs again after its backoff, waiting the outage out, with no
wait started.

Once no document the run registered awaits its read, the job after the
worker's turn is placed (design 3 D2; `JobService`): in the transaction that
settles the last, or, for a run that registered none, in the turn end's, which
holds the project's row before the Session's. The job commits with the write
that owed it, so a restart between two reads leaves it to the reconcile's.

A run that stops or fails reads nothing: its documents await their reads until
its Resume's run ends, or until its work item is closed for good (DB 349). The
close is the end of that run, so its documents are read then, once its stopped
turn has ended, as at a turn's end, and no job follows them: the run did not
end its turn (DB 348). At STARTUP the job's reconcile runs the reads of every
Session that owes one, from the rows.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session, aliased

from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.engine.documents import awaiting_read, awaits_read, listed
from app.engine.record import CANCELLED, TURN_ENDED, ended_its_turn
from app.engine.views import ViewService
from app.models import Document, Item, Project
from app.models import Session as AgentSession
from app.models.reference import RecordKind
from app.services.controller_client import (
    ControllerClient,
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.handing import hand_over, sides
from app.services.refusal_waits import (
    REFUSAL_RETRY_SECONDS,
    REFUSAL_WAIT_SECONDS,
    RefusalWaits,
)
from app.services.session_record_service import SessionRecordService
from app.services.session_stream_service import SessionStreamService
from app.services.start_gate import WORK_KIND
from app.services.supervisor import LoopHandle, Supervisor
from app.utils.after_commit import after_commit

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

READ_JOB = "read"

READ_FAILED = "read-failed"
"""The `type` of the `server` record of a turn-end read that failed, with the
document's `item`, its `path` and the `reason`."""

_FILE_REFUSALS = (
    ControllerProblemType.NOT_FOUND,
    ControllerProblemType.PATH_OUTSIDE_WORK,
    ControllerProblemType.NOT_A_FILE,
    ControllerProblemType.FILE_TOO_LARGE,
)
"""The controller's refusals of a read that name what is wrong with the file
or its path: a failed read. Every other is for a reason of its own, made again
until its wait passes; reads take no `409` from a bring-up."""


@dataclass(frozen=True)
class _Owed:
    """A registered document owed its turn-end read, and where its file is."""

    document_id: uuid.UUID
    environment_id: str
    path: str


@dataclass(frozen=True)
class _Refused:
    """The controller's refusal of a file, in its words."""

    reason: str
    own: bool
    """For a reason of the controller's own: made again until its wait
    passes."""


@dataclass(frozen=True)
class _ReadStart:
    # `after_commit()` runs a callback equal to one it holds once.
    reads: "TurnEndReadService"
    session_id: uuid.UUID

    def __call__(self) -> None:
        self.reads._start(self.session_id)


class TurnEndReadService:
    """Reads the documents a work item's run registered, once its run ends."""

    def __init__(
        self,
        container: "ServiceContainer",
        supervisor: Supervisor,
        session_streams: SessionStreamService,
        refusal_wait_seconds: float = REFUSAL_WAIT_SECONDS,
        refusal_retry_seconds: float = REFUSAL_RETRY_SECONDS,
    ) -> None:
        """Register the `read` job, whose loops are one per Session, and whose
        reconcile runs the reads every Session owes.

        Args:
            container: Gives each read's transaction its database session, and
                the client
            supervisor: Runs the reads, and runs one again whose call raised
            session_streams: Woken by a failed read's `server` record
            refusal_wait_seconds: How long a read the controller refuses for
                a reason of its own is made again from its first refusal
            refusal_retry_seconds: The wait between two rounds of those reads
        """
        self._container = container
        self._supervisor = supervisor
        self._streams = session_streams
        self._refusal_wait = refusal_wait_seconds
        self._refusal_retry = refusal_retry_seconds
        supervisor.register_job(
            READ_JOB, needs_controller=True, reconcile=self._reconcile
        )

    def run_ended(self, db: Session, session: AgentSession) -> None:
        """The worker's Session's work item done at its turn's end, in the
        caller's transaction, which holds its project's row exclusively, read
        as the lock found it: the documents it registered are read once that
        commits; a run that registered none has the job after its turn placed
        now."""
        if _owed(db, session.id):
            after_commit(_ReadStart(self, session.id))
            return
        self._container.job_service().worker_turn_ended(
            db.get_one(Project, session.project_id), session.id
        )

    def run_closed(self, db: Session, session: AgentSession) -> None:
        """The Session's work item closed for good, or its turn ended since,
        in the caller's transaction, which holds the Session: where it is a
        worker's run so closed whose stopped turn has ended, the documents it
        registered are read once that commits (DB 349). No job follows them
        (`_settled`)."""
        if session.kind_code == WORK_KIND and _owed(db, session.id):
            after_commit(_ReadStart(self, session.id))

    def read(self, session_id: uuid.UUID, handle: LoopHandle) -> None:
        """The read loop's run: each document the Session registered that is
        owed its read, in the order registered, read and published, or its
        read failed, a round at a time: a read the controller refuses for a
        reason of its own is made again in the next round until its wait
        passes (`RefusalWaits`). Returns once none is owed, and when the loop
        is told to stop.

        Raises:
            ControllerUnreachable: The controller did not answer a read
        """
        waits = RefusalWaits(self._refusal_wait, self._refusal_retry)
        while True:
            with scoped_session(self._container) as db:
                owed = _owed(db, session_id)
            waits.round(document.document_id for document in owed)
            waiting = False
            for document in owed:
                if handle.stopping:
                    return
                content = self._read_file(document)
                if (
                    isinstance(content, _Refused)
                    and content.own
                    and not self._waited_out(session_id, document, content, waits)
                ):
                    waiting = True
                    continue
                with scoped_session(self._container) as db:
                    self._take(db, session_id, document, content)
            if not waiting or handle.wait(waits.pause()):
                return

    def _reconcile(self, db: Session) -> None:
        """At STARTUP: run the reads of every Session that owes one (§8)."""
        owing = db.scalars(
            select(Item.created_by_session_id)
            .join(Document, Document.id == Item.id)
            .where(_owed_read())
            .distinct()
            .order_by(Item.created_by_session_id)
        )
        for session_id in owing:
            # A registered document is its Session's.
            assert session_id is not None
            logger.info("Resuming the turn-end reads of session %s", session_id)
            self._start(session_id)

    def _start(self, session_id: uuid.UUID) -> None:
        self._supervisor.start_loop(
            READ_JOB, partial(self.read, session_id), key=str(session_id)
        )

    def _read_file(self, owed: _Owed) -> bytes | _Refused:
        """The file's bytes, or the controller's refusal of it.

        Raises:
            ControllerUnreachable: The controller did not answer
        """
        try:
            return self._client().read_file(owed.environment_id, owed.path).data
        except ExternalServiceException as error:
            if isinstance(error, ControllerUnreachable):
                raise
            own = not (
                isinstance(error, ControllerProblem)
                and error.problem_type in _FILE_REFUSALS
            )
            return _Refused(error.cause, own)

    def _waited_out(
        self,
        session_id: uuid.UUID,
        owed: _Owed,
        refused: _Refused,
        waits: RefusalWaits,
    ) -> bool:
        """A refusal of the controller's own counted toward the read's wait:
        whether it has passed."""
        started = owed.document_id in waits
        if waits.passed(owed.document_id):
            return True
        if not started:
            logger.info(
                "Read of document %s of session %s refused, made again for %g s: %s",
                owed.path,
                session_id,
                self._refusal_wait,
                refused.reason,
            )
        return False

    def _take(
        self,
        db: Session,
        session_id: uuid.UUID,
        owed: _Owed,
        content: bytes | _Refused,
    ) -> None:
        """What the read gave, written under the Project's row, the Session's
        and the Document's, unless the document no longer awaits its read;
        with the run's last, the job after its turn placed. The Blocks that
        are Pilot's are read before the write and compared after it
        (`hand_over`): a run's earlier-read documents, Pilot's while this one
        awaited its read, are the person's after the last where no job
        follows it."""
        documents = self._container.document_service()
        document = db.get_one(Document, owed.document_id)
        project, item = documents.owner(document)
        # A registered document is a Prose Item's.
        assert item is not None
        project = db.scalars(
            select(Project)
            .where(Project.id == project.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        records = SessionRecordService(
            db,
            self._streams,
            ViewService(
                db, self._container.engine_bus(), self._container.closed_chats()
            ),
        )
        records.lock_session(session_id)
        documents.lock(document)
        if not awaits_read(item, document):
            logger.info(
                "Document %s of session %s no longer awaits its read",
                owed.path,
                session_id,
            )
            return
        handing = sides(db, project.id)
        if isinstance(content, _Refused):
            reason = content.reason
        else:
            version = self._container.ingest_service().worker_version(project, content)
            if not version.faults:
                documents.publish_read(document, version.text, session_id)
                logger.info(
                    "Read document %s of session %s: published",
                    owed.path,
                    session_id,
                )
                self._settled(db, project, session_id)
                hand_over(db, handing, datetime.now(UTC))
                return
            reason = f"its text holds faults: {listed(version.faults)}"
        documents.fail_read(document)
        records.append(
            session_id,
            RecordKind.SERVER,
            payload={
                "type": READ_FAILED,
                "item": str(document.id),
                "path": owed.path,
                "reason": reason,
            },
        )
        logger.info(
            "Read document %s of session %s: failed, %s", owed.path, session_id, reason
        )
        self._settled(db, project, session_id)
        hand_over(db, handing, datetime.now(UTC))

    def _settled(self, db: Session, project: Project, session_id: uuid.UUID) -> None:
        """Under the project's row, a document of the Session's run read: once
        none awaits its read, the job after its turn placed (D2), its run
        closed for good since while it waited on its documents among them (DB
        651), and none after a run closed for good while open (DB 348)."""
        if _owed(db, session_id):
            return
        if ended_its_turn(
            db.get_one(Item, session_id), db.get_one(AgentSession, session_id)
        ):
            self._container.job_service().worker_turn_ended(project, session_id)

    def _client(self) -> ControllerClient:
        client: ControllerClient = self._container.controller_client()
        return client


def _owed_read() -> ColumnElement[bool]:
    """A registered document owed its turn-end read, on a query of Documents
    joined to their Items: awaiting it, the run that registered it ended, its
    work item done at its turn's end (decision 44), or closed for good with
    its Session's latest Turn ended (DB 349)."""
    work = aliased(Item)
    run = aliased(AgentSession)
    return and_(
        awaiting_read(),
        select(work.id)
        .join(run, run.id == work.id)
        .where(
            work.id == Item.created_by_session_id,
            or_(
                work.done_cause_code == TURN_ENDED,
                and_(
                    work.done_cause_code == CANCELLED,
                    run.turn_ended_at.is_not(None),
                ),
            ),
        )
        .exists(),
    )


def _owed(db: Session, session_id: uuid.UUID) -> list[_Owed]:
    """The documents the Session registered that are owed their read, with
    where their files are, in the order registered."""
    rows = db.execute(
        select(Document.id, Document.source_environment_id, Document.source_path)
        .join(Item, Item.id == Document.id)
        .where(Item.created_by_session_id == session_id, _owed_read())
        .order_by(Item.seq)
    ).all()
    owed: list[_Owed] = []
    for document_id, environment_id, path in rows:
        # A registered document's source is its environment and its path.
        assert environment_id is not None and path is not None
        owed.append(_Owed(document_id, environment_id, path))
    return owed
