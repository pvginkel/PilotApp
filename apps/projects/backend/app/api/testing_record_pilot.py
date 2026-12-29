"""Testing endpoints that make Pilot's acts the UI cannot make (TEST-6): a
work item placed and what its session registers, attaches, publishes and
gives, with Pilot's lines on its debrief; a pre-ruling pass's questions, its
clarification run, notes and alerts; the brain's acts through a project's
open chat; and the brain's waits, their firings, runs and close.

Its blueprint is nested in `testing_record_bp` in `register_blueprints()`, so
the record's `refuse_on_prd` refuses its every request on prd (D027).
"""

import uuid
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.schemas.pilot_store import (
    NotableRequestSchema,
    NotableSchema,
    RecordedSchema,
    StandingSchema,
)
from app.schemas.pilot_work import (
    ProgressSchema,
    ProgressStepSchema,
    RegisterDebriefRequestSchema,
    RegisteredDebriefSchema,
    SetProgressRequestSchema,
)
from app.schemas.testing_record import (
    InventedAlertCreateSchema,
    InventedChatAnswerCreateSchema,
    InventedChatCancelCreateSchema,
    InventedChatFinishCreateSchema,
    InventedChatStopCreateSchema,
    InventedClarificationCreateSchema,
    InventedClarificationSchema,
    InventedFiredSchema,
    InventedItemSchema,
    InventedNoteCreateSchema,
    InventedRegistrationCreateSchema,
    InventedWaitCloseSchema,
    InventedWaitCreateSchema,
    InventedWorkCreateSchema,
    InventedWorkerAttachmentCreateSchema,
    InventedWorkerAttachmentsSchema,
    InventedWriterQuestionsCreateSchema,
    InventedWriterQuestionsSchema,
)
from app.schemas.tracker_events import TrackerEventReplySchema
from app.services.container import ServiceContainer
from app.services.test_data_service import TestDataService
from app.services.tracker_event_service import TrackerEventService
from app.services.wait_service import WaitService
from app.utils.spectree_config import api

testing_record_pilot_bp = Blueprint("testing_record_pilot", __name__)


@testing_record_pilot_bp.route("/projects/<uuid:project_id>/work", methods=["POST"])
@api.validate(
    json=InventedWorkCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedItemSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
    ),
)
@inject
def create_work(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Place a work item on the project's timeline, by repository or in an
    environment by name, and start its session as every work item's starts:
    once the request commits, the start of one placed by repository creates
    an environment of Pilot's own from it on the stage's own controller, and
    the start of one placed by name starts the environment named when it is
    stopped, and makes, takes, names and resets none (F86.9). It is named for
    the claimed actions `claims` gives and for the blocks `researches` gives,
    whose facts it checks, as a pass's `add_item` names them (F21.6, F52.3).

    Returns:
        201: The work item's id, its Work's and its Session's
        400: The body is invalid, naming both a repository and an environment
            or neither among them, or the stage is prd
        404: No project has the id, its plan has no task of the step, a
            claimed or researched block's item is not of the project, its
            document has no such block, or the controller has no environment
            of the id it is placed in
        409: A claim that is not an open action of a registered document of
            the project or of an item of Pilot's own of it, a research of a
            block that is answered or not in an open registered document of
            it, no controller is configured, the environment it is placed in
            is the store's, or the project is finished or archived: the
            reason
        502: The controller did not answer the read of the environment it is
            placed in, or failed otherwise
    """
    data = InventedWorkCreateSchema.model_validate(request.get_json())
    work = test_data_service.work(
        project_id,
        data.repo,
        environment=data.environment,
        title=data.title,
        brief=data.brief,
        cwd=data.cwd,
        step=data.step,
        claims=data.claims,
        researches=data.researches,
    )
    return InventedItemSchema(id=work.id).model_dump(mode="json"), 201


@testing_record_pilot_bp.route("/items/<uuid:item_id>/registrations", methods=["POST"])
@api.validate(
    json=InventedRegistrationCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=InventedItemSchema,
        HTTP_201=InventedItemSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
    ),
)
@inject
def create_registration(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Register the document the work item's session wrote at `path` in its
    environment, as its worker's `register_document` does (F85.1, ruling D1):
    the file read through the stage's controller and parsed now, its text
    read once the turn that ends its run commits, published or its read
    failed; a minted one the effect of the call `tool_use_id` names, while
    the session's turn is in flight (F41).

    Returns:
        200: The document its run registered from the path already
        201: The document, minted
        400: The body is invalid, or the stage is prd
        404: No work item has the id
        409: Its session has no environment yet, or the file cannot be
            registered, nothing minted: the reason
        502: The controller did not answer, or refused for a reason of its own
    """
    data = InventedRegistrationCreateSchema.model_validate(request.get_json())
    registration = test_data_service.register_document(
        item_id, data.path, data.tool_use_id
    )
    return InventedItemSchema(id=registration.item.id).model_dump(mode="json"), (
        201 if registration.minted else 200
    )


@testing_record_pilot_bp.route(
    "/items/<uuid:item_id>/worker-attachments", methods=["POST"]
)
@api.validate(
    json=InventedWorkerAttachmentCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedWorkerAttachmentsSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
    ),
)
@inject
def create_worker_attachment(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Attach the file or the folder the work item's session wrote at `path`
    in its environment, as its worker's `attach_file` does (F85.2): copied
    through the stage's controller now, one batch, hung on the item `to`
    names, else on the work item; the effect of the call `tool_use_id` names,
    while the session's turn is in flight (F41).

    Returns:
        201: The attachments' ids, one per file
        400: The body is invalid, or the stage is prd
        404: No work item has the id, or `to` names no item of its project
        409: Its session has no environment yet, or a file cannot be copied,
            nothing attached: the reason
        502: The controller did not answer, or refused for a reason of its own
    """
    data = InventedWorkerAttachmentCreateSchema.model_validate(request.get_json())
    attachments = test_data_service.attach_as_worker(
        item_id, data.path, data.to, data.tool_use_id
    )
    return InventedWorkerAttachmentsSchema(
        ids=[attachment.id for attachment in attachments]
    ).model_dump(mode="json"), 201


@testing_record_pilot_bp.route("/items/<uuid:item_id>/progress", methods=["POST"])
@api.validate(
    json=SetProgressRequestSchema,
    resp=SpectreeResponse(
        HTTP_200=ProgressSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_progress(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Replace the work item's list of steps, as its worker's `set_progress`
    does (F85.3, F145.1, F156.1): in the call's order, each step's kind, mark,
    conversations and duration taken as that tool takes them, its status moved
    on every browser through the live event, while the session's turn is in
    flight.

    Returns:
        200: The list as it stands
        400: The body is not a list of at most 100 steps, each a code of 1 to
            64 characters, a label of 1 to 120, an optional state, an optional
            why of 1 to 120, an optional kind of 1 to 64, an optional duration
            in whole seconds from 0, an optional mark and at most 100
            conversations, each an id of 1 to 64 characters named once, or the
            stage is prd
        403: Its session has no turn running
        404: No work item has the id
        409: Its session has no environment yet, a code is repeated, or a step
            the call leaves not done has a duration, nothing changed: the
            reason
    """
    data = SetProgressRequestSchema.model_validate(request.get_json())
    steps = test_data_service.set_progress(item_id, data.steps)
    return ProgressSchema(
        steps=[
            ProgressStepSchema(
                code=step.code, label=step.label, state=step.state_code, why=step.why
            )
            for step in steps
        ]
    ).model_dump(mode="json"), 200


@testing_record_pilot_bp.route("/items/<uuid:item_id>/debrief", methods=["POST"])
@api.validate(
    json=RegisterDebriefRequestSchema,
    resp=SpectreeResponse(
        HTTP_201=RegisteredDebriefSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_debrief(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Store the work item's debrief, the stage session's own words and its
    entries in the call's order, with the subject it names, whether it
    completes it and the loop's figures, once, as its worker's
    `register_debrief` does (F85.5; DB 323 to 325, 608, 635), while the
    session's turn is in flight; its done line carries the Debrief once the
    turn ends (DB 329).

    Returns:
        201: The debrief stored: the number of its entries
        400: The body is not a debrief of 1 to 16,000 characters and 1 to 500
            entries, each a section of 1 to 120 characters, a round of 1 or
            more, a role of 1 to 64, a duration of 0 seconds or more, at most
            one of words of 1 to 4,000 and passed, and an optional why of 1 to
            120, with an optional subject of 1 to 120 characters, completes
            false only beside a subject, and optional figures of 1 to 8,000
            characters, or the stage is prd
        403: Its session has no turn running
        404: No work item has the id
        409: Its session has no environment yet, or the work item has its
            debrief already, nothing changed: the reason
    """
    data = RegisterDebriefRequestSchema.model_validate(request.get_json())
    entries = test_data_service.register_debrief(
        item_id,
        data.debrief,
        data.entries,
        subject=data.subject,
        completes=data.completes,
        figures=data.figures,
    )
    return RegisteredDebriefSchema(entries=len(entries)).model_dump(mode="json"), 201


@testing_record_pilot_bp.route("/items/<uuid:item_id>/notable", methods=["POST"])
@api.validate(
    json=NotableRequestSchema,
    resp=SpectreeResponse(
        HTTP_200=NotableSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def write_notable(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Write Pilot's lines on the work item's debrief as `write_notable`
    writes them for the pass after its turn (F52.4; DB 636), with no pass:
    lines that stand there are replaced, and the debrief's notice that
    carries the work item shows them.

    Returns:
        200: What the call did to the lines standing on the debrief
        400: The body is not lines of 1 to 16,000 characters, or the stage
            is prd
        404: No work item has the id
        409: The work item gave no debrief, nothing changed: the reason
    """
    data = NotableRequestSchema.model_validate(request.get_json())
    outcome = test_data_service.write_notable(item_id, data.text)
    return NotableSchema(outcome=outcome).model_dump(mode="json")


@testing_record_pilot_bp.route(
    "/items/<uuid:item_id>/writer-questions", methods=["POST"]
)
@api.validate(
    json=InventedWriterQuestionsCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedWriterQuestionsSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_writer_questions(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Ask the writer of the registered document about its blocks, by their
    local ids, as the pre-ruling pass's `ask_writer` asks (F86.8): in the one
    turn of a job's session of its project placed for the pass and ended
    once they are asked, nothing started; the document's line says so.

    Returns:
        201: The document's blocks its writer is asked about
        400: The body is invalid, or the stage is prd
        404: No item has the id, or its document has no such block
        409: The item is no registered document or is done, or a block is
            answered or was asked about already: the reason
    """
    data = InventedWriterQuestionsCreateSchema.model_validate(request.get_json())
    blocks = test_data_service.ask_writer(item_id, data.questions)
    return InventedWriterQuestionsSchema(blocks=blocks).model_dump(mode="json"), 201


@testing_record_pilot_bp.route("/items/<uuid:item_id>/notes", methods=["POST"])
@api.validate(
    json=InventedNoteCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=StandingSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_note(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Put Pilot's note on a block of the open prose item, by its local id,
    or without one on the item as a whole, as the pre-ruling pass's `note`
    writes it (F86.10): in the one turn of a job's session of its project
    placed for the pass and ended once it is written, nothing started. A body
    that gives none of the four takes the standing note off.

    Returns:
        200: What the call did to the note standing in its place
        400: The body is invalid, or the stage is prd
        404: No item has the id, or its document has no such block
        409: As `note` refuses the call: the reason
    """
    data = InventedNoteCreateSchema.model_validate(request.get_json())
    outcome = test_data_service.note(
        item_id,
        data.block,
        text=data.text,
        suggested_answer=data.suggested_answer,
        suggested_note=data.suggested_note,
        offer=data.offer,
    )
    return StandingSchema(outcome=outcome).model_dump(mode="json")


@testing_record_pilot_bp.route("/items/<uuid:item_id>/alerts", methods=["POST"])
@api.validate(
    json=InventedAlertCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=StandingSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_alert(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Put Pilot's alert on the open prose item that a block of another open
    item comes before its Send, as the pre-ruling pass's `alert` writes it
    (F86.11), in a pass's turn as `notes` writes a note. A body that gives
    neither takes the standing alert off.

    Returns:
        200: What the call did to the alert standing on the item
        400: The body is invalid, or the stage is prd
        404: No item has the id, or the awaited block is not of its project
        409: As `alert` refuses the call: the reason
    """
    data = InventedAlertCreateSchema.model_validate(request.get_json())
    outcome = test_data_service.alert(item_id, text=data.text, awaits=data.awaits)
    return StandingSchema(outcome=outcome).model_dump(mode="json")


@testing_record_pilot_bp.route("/items/<uuid:item_id>/clarification", methods=["POST"])
@api.validate(
    json=InventedClarificationCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedClarificationSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_clarification(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Place the clarification run of the pass that asked about the
    registered document's blocks (`writer-questions`) on the conversation of
    the run that registered the document (F52.2): with a reply, its turn
    ended with it, nothing started, the document's clarification showing it;
    with none, started through the gate as the pass's end starts it, its
    turn's end recording the reply.

    Returns:
        201: The clarification run's work item
        400: The body is invalid, or the stage is prd
        404: No item has the id
        409: Its writer was asked nothing, or the pass that asked has its
            clarification run already, or with no reply the project is
            finished or archived: the reason
    """
    data = InventedClarificationCreateSchema.model_validate(request.get_json())
    run = test_data_service.clarify(item_id, data.reply)
    return InventedClarificationSchema(id=run.id).model_dump(mode="json"), 201


@testing_record_pilot_bp.route(
    "/projects/<uuid:project_id>/chat/answers", methods=["POST"]
)
@api.validate(
    json=InventedChatAnswerCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=RecordedSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_chat_answer(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Record a person's answer to a block through the project's open chat,
    as its brain's `answer` records it (F42.1, F86.2): the effect of the call
    `tool_use_id` names in the chat's turn in flight, the place *In the chat*
    goes to (F42.3).

    Returns:
        201: The call's effect line
        400: The body is not a block's id, an answer, a handle, and an
            optional note, task and call id, or the stage is prd
        404: No project has the id, the block is not of it, or no person has
            the handle
        409: The project has no chat open, its chat has no turn in flight, or
            the record refuses the answer: the reason
    """
    data = InventedChatAnswerCreateSchema.model_validate(request.get_json())
    line = test_data_service.answer_in_chat(
        project_id,
        data.block,
        data.value,
        data.for_,
        note=data.note,
        to=data.to,
        tool_use_id=data.tool_use_id,
    )
    return RecordedSchema(effect=f"{line.verb} · {line.label}").model_dump(
        mode="json"
    ), 201


@testing_record_pilot_bp.route(
    "/projects/<uuid:project_id>/chat/cancellations", methods=["POST"]
)
@api.validate(
    json=InventedChatCancelCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=RecordedSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_chat_cancellation(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Call off an ask Pilot added through the project's open chat, on a
    person's word, as its brain's `cancel_ask` calls it off (DB 297): the
    effect of the call `tool_use_id` names in the chat's turn in flight.

    Returns:
        201: The call's effect line
        400: The body is not an item's id, a handle and an optional call id,
            or the stage is prd
        404: No project has the id, the item is not of it, or no person has
            the handle
        409: The project has no chat open, its chat has no turn in flight, or
            the record refuses the cancel: the reason
    """
    data = InventedChatCancelCreateSchema.model_validate(request.get_json())
    line = test_data_service.cancel_in_chat(
        project_id, data.item, data.for_, tool_use_id=data.tool_use_id
    )
    return RecordedSchema(effect=f"{line.verb} · {line.label}").model_dump(
        mode="json"
    ), 201


@testing_record_pilot_bp.route(
    "/projects/<uuid:project_id>/chat/stops", methods=["POST"]
)
@api.validate(
    json=InventedChatStopCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=RecordedSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_chat_stop(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Stop a work item through the project's open chat, as its brain's
    `stop_work` stops it (F86.4), and with a reason close it for good (DB
    345): the effect of the call `tool_use_id` names in the chat's turn in
    flight.

    Returns:
        201: The call's effect line
        400: The body is not an item's id and an optional reason and call
            id, or the stage is prd
        404: No project has the id, or the item is not of it
        409: The project has no chat open, its chat has no turn in flight, or
            the stop or the close is refused: the reason
    """
    data = InventedChatStopCreateSchema.model_validate(request.get_json())
    line = test_data_service.stop_in_chat(
        project_id, data.item, reason=data.reason, tool_use_id=data.tool_use_id
    )
    return RecordedSchema(effect=f"{line.verb} · {line.label}").model_dump(
        mode="json"
    ), 201


@testing_record_pilot_bp.route(
    "/projects/<uuid:project_id>/chat/finish", methods=["POST"]
)
@api.validate(
    json=InventedChatFinishCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=RecordedSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_chat_finish(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Finish the project through its open chat, as its brain's `finish`
    finishes it (F86.5), with `archive` Finish and archive: the effect of the
    call `tool_use_id` names in the chat's turn in flight, whose author the
    archive is recorded under.

    Returns:
        201: The call's effect line
        400: The body is not an optional archive flag and call id, or the
            stage is prd
        404: No project has the id
        409: The project has no chat open, its chat has no turn in flight, or
            the project's standing does not allow Finish: the reason
    """
    data = InventedChatFinishCreateSchema.model_validate(request.get_json())
    line = test_data_service.finish_in_chat(
        project_id, archive=data.archive, tool_use_id=data.tool_use_id
    )
    return RecordedSchema(effect=f"{line.verb} · {line.label}").model_dump(
        mode="json"
    ), 201


@testing_record_pilot_bp.route("/projects/<uuid:project_id>/waits", methods=["POST"])
@api.validate(
    json=InventedWaitCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedItemSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_wait(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Add a wait to the project's timeline, by the project's session, as the
    brain's `add_item` adds one (F86.1): a card wait on its cards and states,
    a timed wait due at its time; placed at `placed_at`, as a wait added then
    reads, so that a timed wait is due, or past due, at once.

    Returns:
        201: The wait's id
        400: The body is invalid, a field of the other kind given, or the
            stage is prd
        404: No project has the id
        409: The project has no session, `placed_at` is ahead, or the add
            refuses the wait: the reason
    """
    data = InventedWaitCreateSchema.model_validate(request.get_json())
    item = test_data_service.wait(project_id, data)
    return InventedItemSchema(id=item.id).model_dump(mode="json"), 201


@testing_record_pilot_bp.route("/tracker-events/<tracker>", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=TrackerEventReplySchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def create_tracker_event(
    tracker: str,
    tracker_event_service: TrackerEventService = Provide[
        ServiceContainer.tracker_event_service
    ],
) -> Any:
    """Deliver a card's change of state as `POST /api/projects/tracker-events/<tracker>`
    takes it, past its token and its count of deliveries received: its body
    the tracker's own, `youtrack`'s the Webhook Triggers app's
    `issueUpdated`; the card waits it matches fire (F136.2).

    Returns:
        200: How many waits fired, none for a delivery the endpoint drops
        400: The tracker's adapter cannot read the body, or the stage is prd
        404: No tracker has the name
    """
    fired = tracker_event_service.take(tracker, request.get_data())
    return TrackerEventReplySchema(fired=fired).model_dump()


@testing_record_pilot_bp.route("/waits/due", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=InventedFiredSchema, HTTP_400=ApiErrorResponseSchema
    ),
)
@inject
def create_due_firings(
    wait_service: WaitService = Provide[ServiceContainer.wait_service],
) -> Any:
    """Run the waits' timer's tick now: every open timed wait whose due time
    has passed fires `due`, once (F27.2).

    Returns:
        200: How many waits fired
        400: The stage is prd
    """
    return InventedFiredSchema(fired=wait_service.fire_due()).model_dump()


@testing_record_pilot_bp.route("/waits/<uuid:item_id>/run", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_201=InventedItemSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_wait_run(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Place the wait's run now, as the batcher places it once the quiet
    window from its oldest pending firing has passed (F136.4): it starts
    through the gate once the request commits and takes the firings pending
    at its brief.

    Returns:
        201: The run's work item's id
        400: The stage is prd
        404: No wait has the id
        409: No run of it is due, or no controller or no store environment is
            configured: the reason
    """
    work = test_data_service.wait_run(item_id)
    return InventedItemSchema(id=work.id).model_dump(mode="json"), 201


@testing_record_pilot_bp.route("/waits/<uuid:item_id>/close", methods=["POST"])
@api.validate(
    json=InventedWaitCloseSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_wait_close(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> tuple[str, int]:
    """Close the open wait with its note as Pilot's `mark` does (F27.4), by
    the wait's latest run briefed, else by the project's session: done
    `marked`, consumed on the spot, the note its done line's.

    Returns:
        204: The wait is done
        400: The note is missing, or the stage is prd
        404: No wait has the id
        409: The wait has no run briefed and its project no session, the
            project is archived, or the wait is done
    """
    data = InventedWaitCloseSchema.model_validate(request.get_json())
    test_data_service.close_wait(item_id, data.note)
    return "", 204
