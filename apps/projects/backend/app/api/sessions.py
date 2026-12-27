"""A Session's records by REST, and its live frames on the browser's SSE
connection (design 2 §11.1; F40.3's stream); its Turns, what each was sent,
which its session log shows (F69); a work item's Stop and Resume
(F67), a stopped one's Close, which closes it for good (DB 345), and Retry on
a job of Pilot's own that failed or stopped.

Access is the API's `editor` gate, and a Session's records, Turns and stream
are read by those its use admits (`SessionUse.admit_reader`). The stream
routes subscribe only the caller's own connection (SSE-6).
"""

import uuid
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse
from sqlalchemy.orm import Session

from app.api.caller import caller
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.session_schema import (
    SessionRecordPageSchema,
    SessionRecordsQuerySchema,
    SessionStreamViewSchema,
    SessionTurnSchema,
    SessionTurnsSchema,
)
from app.schemas.timeline_work import WorkSchema
from app.services.container import ServiceContainer
from app.services.job_service import JobService
from app.services.people_service import PeopleService
from app.services.session_record_service import SessionRecordService, to_record_schema
from app.services.session_start_service import SessionStartService
from app.services.session_stream_service import SessionStreamService
from app.services.timeline_service import TimelineService
from app.utils.auth import get_auth_context
from app.utils.spectree_config import api

sessions_bp = Blueprint("sessions", __name__, url_prefix="/sessions")


def _caller_subject() -> str | None:
    auth_context = get_auth_context()
    return None if auth_context is None else auth_context.subject


@sessions_bp.route("/<uuid:session_id>/records", methods=["GET"])
@api.validate(
    query=SessionRecordsQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=SessionRecordPageSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def get_session_records(
    session_id: uuid.UUID,
    record_service: SessionRecordService = Provide[
        ServiceContainer.session_record_service
    ],
) -> Any:
    """A page of the Session's records after a record number, in order."""
    query = SessionRecordsQuerySchema.model_validate(request.args.to_dict())
    record_service.require_reader(session_id, _caller_subject())
    page = record_service.read_page(session_id, after=query.after, limit=query.limit)
    return SessionRecordPageSchema(
        records=[to_record_schema(stored) for stored in page.records],
        ended=page.ended,
    )


@sessions_bp.route("/<uuid:session_id>/turns", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=SessionTurnsSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def get_session_turns(
    session_id: uuid.UUID,
    record_service: SessionRecordService = Provide[
        ServiceContainer.session_record_service
    ],
) -> Any:
    """The Session's Turns in order, each with what was sent and its author."""
    record_service.require_reader(session_id, _caller_subject())
    return SessionTurnsSchema(
        turns=[
            SessionTurnSchema.model_validate(sent, from_attributes=True)
            for sent in record_service.read_turns(session_id)
        ]
    )


@sessions_bp.route("/<uuid:session_id>/stream", methods=["POST"])
@api.validate(
    json=SessionStreamViewSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def subscribe_session_stream(
    session_id: uuid.UUID,
    record_service: SessionRecordService = Provide[
        ServiceContainer.session_record_service
    ],
    stream_service: SessionStreamService = Provide[
        ServiceContainer.session_stream_service
    ],
) -> tuple[str, int]:
    """Open a view of the Session's live frames on the caller's SSE connection.

    Returns:
        204: The connection receives the frames written from now on
        409: This process holds no connection under `request_id`
        403: The connection is another user's
    """
    body = SessionStreamViewSchema.model_validate(request.get_json())
    record_service.require_reader(session_id, _caller_subject())
    stream_service.subscribe(session_id, body.request_id, body.view, _caller_subject())
    return "", 204


@sessions_bp.route("/<uuid:session_id>/stream", methods=["DELETE"])
@api.validate(
    json=SessionStreamViewSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def unsubscribe_session_stream(
    session_id: uuid.UUID,
    record_service: SessionRecordService = Provide[
        ServiceContainer.session_record_service
    ],
    stream_service: SessionStreamService = Provide[
        ServiceContainer.session_stream_service
    ],
) -> tuple[str, int]:
    """Close a view; the connection's other views of the Session stay.
    Idempotent.

    Returns:
        204: The view is gone
        403: The connection is another user's
    """
    body = SessionStreamViewSchema.model_validate(request.get_json())
    record_service.require_reader(session_id, _caller_subject())
    stream_service.unsubscribe(
        session_id, body.request_id, body.view, _caller_subject()
    )
    return "", 204


@sessions_bp.route("/<uuid:session_id>/stop", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=WorkSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    )
)
@inject
def stop_session(
    session_id: uuid.UUID,
    record_service: SessionRecordService = Provide[
        ServiceContainer.session_record_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    session_starts: SessionStartService = Provide[
        ServiceContainer.session_start_service
    ],
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
    db: Session = Provide[ServiceContainer.db_session],
) -> Any:
    """Stop the work item's session where it is, as the signed-in person: a
    turn in flight is interrupted, the conversation kept, and a start held or
    under way ends, nothing of it sent afterwards; an idle one owed its nudge
    is owed it no more. The interrupt runs once the request commits; a
    controller that does not answer lets the turn run out.

    Returns:
        200: The work item's status, stopped
        401: No one is signed in
        403: The caller lacks the editor role
        404: No session has the id
        409: The caller has not chosen a handle; the session is no work
            item's, is Pilot's own, or is neither running, starting, held nor
            idle with its nudge owed
    """
    record_service.require_session(session_id)
    person = people_service.require_person(caller(), f"stop work item {session_id}")
    session_starts.stop(db, session_id, person)
    return timeline_service.work(session_id).model_dump(mode="json")


@sessions_bp.route("/<uuid:session_id>/resume", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=WorkSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    )
)
@inject
def resume_session(
    session_id: uuid.UUID,
    session_starts: SessionStartService = Provide[
        ServiceContainer.session_start_service
    ],
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
    db: Session = Provide[ServiceContainer.db_session],
) -> Any:
    """Resume the stopped or failed work item: a turn of the server's own
    carries it on, "continue", or its last turn's message while it has no
    conversation, through the gate. It is held while the gate is closed;
    else its send runs once the request commits, its environment started
    again when it is not running. It stays one item.

    Returns:
        200: The work item's status, starting, or held at the gate
        401: No one is signed in
        403: The caller lacks the editor role
        404: No session has the id
        409: No controller is configured; the session is no work item's, is
            Pilot's own, is neither stopped nor failed, or has its stopped
            turn still ending; its item is done, one closed for good among
            them; or its project is finished or archived
    """
    session_starts.resume(db, session_id)
    return timeline_service.work(session_id).model_dump(mode="json")


@sessions_bp.route("/<uuid:session_id>/close", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=WorkSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    )
)
@inject
def close_session(
    session_id: uuid.UUID,
    record_service: SessionRecordService = Provide[
        ServiceContainer.session_record_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    session_starts: SessionStartService = Provide[
        ServiceContainer.session_start_service
    ],
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
    db: Session = Provide[ServiceContainer.db_session],
) -> Any:
    """Close the work item for good, as the signed-in person: one stopped or
    failed, or one whose turn ended that waits on its documents, the latest
    run of its conversation while a document of that conversation is open.
    Its item is done, cancelled by them, at the close, with no Undo, and it
    takes no Resume again. Its session stays as it stands and holds its
    environment no more. Nothing continues its conversation, and its run
    holds no block once the job after its turn, if one is to come or in
    flight, has ended. The documents its run put to a person stay open;
    those a stopped or failed one registered are read once the request
    commits, and are then theirs, and those one whose turn ended registered
    were read at that end.

    Returns:
        200: The work item's status, as it stands
        401: No one is signed in
        403: The caller lacks the editor role
        404: No session has the id
        409: The caller has not chosen a handle; the session is no work
            item's or is Pilot's own; its item is done and does not wait on
            its documents: closed for good, done otherwise than at its turn's
            end, its conversation gone on, or no document of it open; its
            project is archived; or its item is open and it is neither
            stopped nor failed: it runs, starts or is held, its turn has
            ended, or its session has ended
    """
    record_service.require_session(session_id)
    person = people_service.require_person(caller(), f"close work item {session_id}")
    session_starts.close(db, session_id, person)
    return timeline_service.work(session_id).model_dump(mode="json")


@sessions_bp.route("/<uuid:session_id>/retry", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=WorkSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    )
)
@inject
def retry_session(
    session_id: uuid.UUID,
    record_service: SessionRecordService = Provide[
        ServiceContainer.session_record_service
    ],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    job_service: JobService = Provide[ServiceContainer.job_service],
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
) -> Any:
    """Retry the failed or stopped job of Pilot's own, as the signed-in
    person: a fresh job for the same trigger, in a fresh conversation, at the
    project's next place, behind the project's jobs already waiting, its brief
    composed from the record as it stands when it starts. The job retried is
    done at the retry, cancelled by them, with no Undo, and stays on the
    timeline with its session log, marked retried by the new one.

    Returns:
        200: The retried job's status, naming the new job
        401: No one is signed in
        403: The caller lacks the editor role
        404: No session has the id
        409: The caller has not chosen a handle; the session is no work
            item's, is a worker's run, was retried already, is done or was
            withdrawn by an Undo, is neither failed nor stopped, has its
            stopped turn still ending, or follows an item open again; its
            project is finished or archived; or no controller or no store
            environment is configured
    """
    record_service.require_session(session_id)
    person = people_service.require_person(caller(), f"retry work item {session_id}")
    job_service.retry(session_id, person)
    return timeline_service.work(session_id).model_dump(mode="json")
