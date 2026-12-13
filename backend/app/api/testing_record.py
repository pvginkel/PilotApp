"""Testing endpoints that make the record's states the UI cannot make
(TEST-6): people who never signed in, a service user's row as
`create-service-user` makes it (DB 338), environments, the store the record
names among them, projects in every
standing, with members, a plan, their opening and open items, an agent's
later save of that plan, which removes a step and strikes a note, every project
the list shows archived at once by its flag alone and brought back so, the items a
project's session adds, an agent's saves of them and of the project's draft,
handbook and journal, the files it attaches, a draft's on no item, Pilot's Done, and
the end of its turn; a read of what a member was shown, which the
notification's reconcile writes off the request; and a work item placed by
repository, started in an
environment of Pilot's own the stage's own controller creates, or placed by
name in an environment of that controller's, named for the
claimed actions it does, and the
documents and the material its session registers and attaches there, each with
its effect, the list of steps it publishes and the debrief it gives, with
Pilot's lines on that debrief; a pre-ruling pass's questions to a registered document's writer,
and its clarification run, with the writer's reply or to run; Pilot's
notes on a prose item's blocks or on the item as a whole, and its alert for
what an item's Send starts, each as the pass writes it; a person's
answer the brain records through the project's open chat, with
its effect; the store's update, made or its lift asked, as `update-store`
does (F144.5); and the brain's waits, a card's transition delivered as the
tracker-events endpoint takes it, past its token, which the dev stage has
none of (R8), the waits' timer's tick, a wait's run placed as the batcher
places it, and its close by Pilot's `mark`; and an invented scenario, its
conversations as a collector publishes them (F122.6), and a walk's end as a
collector tells it (F152.14); and a chat of Chat's closed as its timeout
closes it, which the stage's checks cannot wait out (F180.2).
Nothing in the UI places a work item, which the brain adds (F66).

They answer on every STAGE but prd, whatever FLASK_ENV says, so that the dev
stage's deployed check makes its record through them (D027). They sit on
the API blueprint, behind its sign-in and the `editor` role.
"""

import uuid
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.config import Settings
from app.engine.ingest import Ingested
from app.engine.paths import folder
from app.exceptions import RouteNotAvailableException
from app.models.reference import DocumentRole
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
    InventedAdoptedProjectSchema,
    InventedAlertCreateSchema,
    InventedArchivedSchema,
    InventedAttachmentsCreateSchema,
    InventedAttachmentsSchema,
    InventedChatAnswerCreateSchema,
    InventedChatCancelCreateSchema,
    InventedChatFinishCreateSchema,
    InventedChatStopCreateSchema,
    InventedClarificationCreateSchema,
    InventedClarificationSchema,
    InventedEnvironmentSchema,
    InventedFaultSchema,
    InventedFiredSchema,
    InventedItemCreateSchema,
    InventedItemSchema,
    InventedNoteCreateSchema,
    InventedPersonCreateSchema,
    InventedPersonSchema,
    InventedPlanSaveSchema,
    InventedProjectCreateSchema,
    InventedProjectSchema,
    InventedRegistrationCreateSchema,
    InventedSaveCreateSchema,
    InventedSaveSchema,
    InventedScenarioCreateSchema,
    InventedScenarioSchema,
    InventedSightingsQuerySchema,
    InventedSightingsSchema,
    InventedStoreUpdateCreateSchema,
    InventedStoreUpdateSchema,
    InventedTranscriptSchema,
    InventedWaitCloseSchema,
    InventedWaitCreateSchema,
    InventedWalkSchema,
    InventedWorkCreateSchema,
    InventedWorkerAttachmentCreateSchema,
    InventedWorkerAttachmentsSchema,
    InventedWriterQuestionsCreateSchema,
    InventedWriterQuestionsSchema,
    ServiceUserSchema,
)
from app.schemas.tracker_events import TrackerEventReplySchema
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService
from app.services.project_service import project_name
from app.services.scenario_service import SCENARIOS, ScenarioService
from app.services.standalone_chat_service import StandaloneChatService
from app.services.store_update_service import StoreUpdateService
from app.services.test_data_service import TestDataService
from app.services.tracker_event_service import TrackerEventService
from app.services.wait_service import WaitService
from app.services.walk_service import WalkService
from app.utils.flask_error_handlers import build_error_response
from app.utils.spectree_config import api

testing_record_bp = Blueprint("testing_record", __name__, url_prefix="/testing")


@testing_record_bp.before_request
@inject
def refuse_on_prd(config: Settings = Provide[ServiceContainer.config]) -> Any:
    """Refuse every request on prd; an unset STAGE outside testing and
    development resolves to prd (`default_stage`)."""
    if config.stage != "prd":
        return None
    exception = RouteNotAvailableException(
        "The record's testing endpoints are not available on prd"
    )
    return build_error_response(
        exception.message,
        {"message": "The record's testing endpoints require a STAGE other than prd"},
        code=exception.error_code,
        status_code=400,
    )


@testing_record_bp.route("/people", methods=["POST"])
@api.validate(
    json=InventedPersonCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedPersonSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_person(
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Put a person on the record as the handle step does, under a subject
    no one signs in with.

    Returns:
        201: The person, with the avatar slot they took
        400: The handle is not lower-case letters, digits and hyphens
        409: The handle is Pilot's or another person's
    """
    data = InventedPersonCreateSchema.model_validate(request.get_json())
    person = test_data_service.person(data.handle, data.name)
    # A person's row has a slot (`ck_users_person`).
    assert person.avatar_slot is not None
    return InventedPersonSchema(
        handle=person.handle, name=person.name, avatar_slot=person.avatar_slot
    ).model_dump(), 201


@testing_record_bp.route("/service-users", methods=["POST"])
@api.validate(
    json=ServiceUserSchema,
    resp=SpectreeResponse(
        HTTP_201=ServiceUserSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_service_user(
    people_service: PeopleService = Provide[ServiceContainer.people_service],
) -> Any:
    """Make a service user's row as `create-service-user` does (DB 338), on a
    stage where no one runs the command.

    Returns:
        201: The service user
        400: The handle is not lower-case letters, digits and hyphens, the
            name or the subject is blank, or the stage is prd
        409: The handle is Pilot's or a User's, or the subject is a User's
    """
    data = ServiceUserSchema.model_validate(request.get_json())
    made = people_service.make_service_user(data.handle, data.name, data.subject)
    # A service user's row has a subject (`ck_users_service`).
    assert made.subject is not None
    return ServiceUserSchema(
        handle=made.handle, name=made.name, subject=made.subject
    ).model_dump(), 201


@testing_record_bp.route("/environments", methods=["POST"])
@api.validate(
    json=InventedEnvironmentSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedEnvironmentSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_environment(
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Put an environment Pilot has touched on the record, the store the
    record names with `store`.

    Returns:
        201: The environment
        400: The id or the name is missing
        409: An environment has the id, or `store` and the record names a
            store already
    """
    data = InventedEnvironmentSchema.model_validate(request.get_json())
    environment = test_data_service.environment(data.id, data.name, store=data.store)
    return InventedEnvironmentSchema(
        id=environment.id, name=environment.name, store=data.store
    ).model_dump(), 201


@testing_record_bp.route("/projects", methods=["POST"])
@api.validate(
    json=InventedProjectCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedProjectSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_project(
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Make a project in the standing given, made now by its first member.

    Returns:
        201: The project's id and its folder in the store's tree
        400: A finished project with auto pilot on, a member named twice,
            open items without an environment, or a plan with a fault
        404: A member is no person, or no environment has the id
        409: The name makes a draft text with a fault
    """
    data = InventedProjectCreateSchema.model_validate(request.get_json())
    project = test_data_service.project(data)
    response = InventedProjectSchema(id=project.id, folder=folder(project))
    return response.model_dump(mode="json"), 201


@testing_record_bp.route("/projects/<uuid:project_id>/plan/saves", methods=["POST"])
@api.validate(
    json=InventedPlanSaveSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def create_plan_save(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Take an agent's save of the project's `plan.json` as the store's sync
    does: a step left out of it is removed, a note left out struck.

    Returns:
        204: The plan saved
        400: The save has a fault, which changes nothing
        404: No project has the id
    """
    data = InventedPlanSaveSchema.model_validate(request.get_json())
    test_data_service.save_plan(project_id, data)
    return "", 204


@testing_record_bp.route("/projects/archive", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=InventedArchivedSchema, HTTP_400=ApiErrorResponseSchema
    ),
)
@inject
def archive_listed(
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Archive every project the list shows, in one statement: the flag alone,
    no transition written and none of Archive's effects run (F128.1), so that
    `/projects/bring-back` of the ids answered leaves each as it was.

    Returns:
        200: The ids of the projects archived
        400: The stage is prd
    """
    archived = test_data_service.archive_listed()
    return InventedArchivedSchema(projects=archived).model_dump(mode="json")


@testing_record_bp.route("/projects/bring-back", methods=["POST"])
@api.validate(
    json=InventedArchivedSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def bring_back(
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> tuple[str, int]:
    """Bring back the projects `/projects/archive` archived, by their flag
    alone: no transition written and none of Bring back's effects run.

    Returns:
        204: The projects are listed
        400: The body is not a list of project ids, or the stage is prd
        404: An id names no project
    """
    data = InventedArchivedSchema.model_validate(request.get_json())
    test_data_service.bring_back(data.projects)
    return "", 204


@testing_record_bp.route("/projects/<uuid:project_id>/items", methods=["POST"])
@api.validate(
    json=InventedItemCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedItemSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_item(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Add a prose item to the project's timeline, by the project's session,
    or by a job of Pilot's own, as Pilot adds one: its kind, urgency, person,
    step and blocks, Pilot's answers and deferrals among them, are what its
    text says.

    Returns:
        201: The item's id
        400: The kind is no prose kind Pilot adds, or the title is empty
        404: No project has the id
        409: The project has no session and the item is not Pilot's, or the
            text holds a fault
    """
    data = InventedItemCreateSchema.model_validate(request.get_json())
    item = test_data_service.item(
        project_id, data.kind, data.title, data.text, by_pilot=data.by_pilot
    )
    return InventedItemSchema(id=item.id).model_dump(mode="json"), 201


@testing_record_bp.route("/projects/<uuid:project_id>/sightings", methods=["GET"])
@api.validate(
    query=InventedSightingsQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=InventedSightingsSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def read_sightings(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """What the person's open membership of the project was alerted of (DB
    Item Sighting): written by the reconcile's push their browser took, off
    the request, after the commit that made the item wait, so that a spec
    waits on it before acting on it.

    Returns:
        200: The items' ids
        400: No handle is given, or the stage is prd
        404: No person has the handle, or they are no member of the project
    """
    query = InventedSightingsQuerySchema.model_validate(request.args.to_dict())
    return InventedSightingsSchema(
        item_ids=test_data_service.sightings(project_id, query.handle)
    ).model_dump(mode="json")


@testing_record_bp.route("/projects/<uuid:project_id>/work", methods=["POST"])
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


@testing_record_bp.route("/projects/<uuid:project_id>/turn-ends", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_turn_end(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> tuple[str, int]:
    """End the turn of the project's session as the relay does for its
    documents: Pilot's writing flag cleared on each it was saving, told to the
    browsers, and a `turn` Version cut of each whose text moved.

    Returns:
        204: The turn has ended
        400: The stage is prd
        404: No project has the id
        409: The project has no session
    """
    test_data_service.end_turn(project_id)
    return "", 204


@testing_record_bp.route("/items/<uuid:item_id>/saves", methods=["POST"])
@api.validate(
    json=InventedSaveCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=InventedSaveSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_save(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Ingest an agent's save of the item's file, by the project's session, as
    the store's sync does: held on a fault, the item then shown as it was last
    published (F78), else merged and published.

    Returns:
        200: Whether the save is held, and its faults
        400: The text is missing
        404: No item has the id, or its project is archived
        409: The project has no session
    """
    data = InventedSaveCreateSchema.model_validate(request.get_json())
    return _saved(test_data_service.save(item_id, data.text)), 200


@testing_record_bp.route("/projects/<uuid:project_id>/draft/saves", methods=["POST"])
@api.validate(
    json=InventedSaveCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=InventedSaveSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_draft_save(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Ingest an agent's save of the project's draft, `project.md`, by the
    project's session, as the store's sync does: held on a fault, else merged
    and published.

    Returns:
        200: Whether the save is held, and its faults
        400: The text is missing
        404: No project has the id, or it is archived
        409: The project has no session
    """
    data = InventedSaveCreateSchema.model_validate(request.get_json())
    return _saved(
        test_data_service.save_project_document(
            project_id, DocumentRole.DRAFT, data.text
        )
    ), 200


@testing_record_bp.route("/projects/<uuid:project_id>/handbook/saves", methods=["POST"])
@api.validate(
    json=InventedSaveCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=InventedSaveSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_handbook_save(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Ingest an agent's save of the project's handbook, `handbook.md`, by
    the project's session, as the store's sync does: held on a fault, else
    merged and published.

    Returns:
        200: Whether the save is held, and its faults
        400: The text is missing
        404: No project has the id, it is a draft, which has no handbook, or
            it is archived
        409: The project has no session
    """
    data = InventedSaveCreateSchema.model_validate(request.get_json())
    return _saved(
        test_data_service.save_project_document(
            project_id, DocumentRole.HANDBOOK, data.text
        )
    ), 200


@testing_record_bp.route("/projects/<uuid:project_id>/journal/saves", methods=["POST"])
@api.validate(
    json=InventedSaveCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=InventedSaveSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_journal_save(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Ingest an agent's save of the project's journal, `journal.md`, by the
    project's session, as the store's sync does: held on a fault, else merged
    and published.

    Returns:
        200: Whether the save is held, and its faults
        400: The text is missing
        404: No project has the id, it is a draft, which has no journal, or
            it is archived
        409: The project has no session
    """
    data = InventedSaveCreateSchema.model_validate(request.get_json())
    return _saved(
        test_data_service.save_project_document(
            project_id, DocumentRole.JOURNAL, data.text
        )
    ), 200


@testing_record_bp.route("/items/<uuid:item_id>/done", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_done(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> tuple[str, int]:
    """Mark a document Done as Pilot, by the project's session, as its `mark`
    does a document it settled or deferred whole: the text as it stands
    fixed in a `done` Version, the item done by Pilot.

    Returns:
        204: The document is done
        400: The stage is prd
        404: No item has the id
        409: The project has no session, the item is no document or is done,
            or a block of it is unanswered
    """
    test_data_service.mark_done(item_id)
    return "", 204


@testing_record_bp.route("/items/<uuid:item_id>/attachments", methods=["POST"])
@api.validate(
    json=InventedAttachmentsCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedAttachmentsSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_attachments(
    item_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Hang files on the item as the project's session attaches them in one
    call (F36.1, F37.1): copied from its environment, kept through the store,
    one batch, the project's next, after the item's attachments.

    Returns:
        201: The batch and the attachments' ids
        400: No file, a filename that is not one path segment or is named
            twice, or content that is not base64 or is over 16 MiB
        404: No item has the id
        409: The project has no session
    """
    data = InventedAttachmentsCreateSchema.model_validate(request.get_json())
    attachments = test_data_service.attach(item_id, data.files)
    return InventedAttachmentsSchema(
        batch=attachments[0].batch, ids=[attachment.id for attachment in attachments]
    ).model_dump(mode="json"), 201


@testing_record_bp.route("/projects/<uuid:project_id>/attachments", methods=["POST"])
@api.validate(
    json=InventedAttachmentsCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedAttachmentsSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_draft_attachments(
    project_id: uuid.UUID,
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Copy files into a draft as its definition chat's `attach_file` copies
    them with no `to` (F36.6): copied from its session's environment, kept
    through the store, one batch, the project's next, hung on nothing.

    Returns:
        201: The batch and the attachments' ids
        400: No file, a filename that is not one path segment or is named
            twice, or content that is not base64 or is over 16 MiB
        404: No project has the id
        409: The project is no draft, or has no session
    """
    data = InventedAttachmentsCreateSchema.model_validate(request.get_json())
    attachments = test_data_service.attach_to_draft(project_id, data.files)
    return InventedAttachmentsSchema(
        batch=attachments[0].batch, ids=[attachment.id for attachment in attachments]
    ).model_dump(mode="json"), 201


@testing_record_bp.route("/items/<uuid:item_id>/registrations", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/worker-attachments", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/progress", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/debrief", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/notable", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/writer-questions", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/notes", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/alerts", methods=["POST"])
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


@testing_record_bp.route("/items/<uuid:item_id>/clarification", methods=["POST"])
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


@testing_record_bp.route("/projects/<uuid:project_id>/chat/answers", methods=["POST"])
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


@testing_record_bp.route(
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


@testing_record_bp.route("/projects/<uuid:project_id>/chat/stops", methods=["POST"])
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


@testing_record_bp.route("/projects/<uuid:project_id>/chat/finish", methods=["POST"])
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


@testing_record_bp.route("/store-update", methods=["POST"])
@api.validate(
    json=InventedStoreUpdateCreateSchema,
    resp=SpectreeResponse(
        HTTP_200=InventedStoreUpdateSchema,
        HTTP_201=InventedStoreUpdateSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_store_update(
    store_update_service: StoreUpdateService = Provide[
        ServiceContainer.store_update_service
    ],
) -> Any:
    """Make a store's update, its hold on the store's work standing from the
    request's commit, or ask the unlifted one's lift, as `update-store` and
    its `--lift` do (F144.5): the row written and nothing else, the server
    taking it up at its timer's next tick (DB 279).

    Returns:
        201: The update made
        200: The unlifted update, its lift asked
        400: The body is invalid, or the stage is prd
        409: An update is under way, to make one, or none is, to lift: the
            reason
    """
    data = InventedStoreUpdateCreateSchema.model_validate(request.get_json())
    if data.lift:
        update = store_update_service.request_lift()
        return InventedStoreUpdateSchema.model_validate(update).model_dump(
            mode="json"
        ), 200
    update = store_update_service.make()
    return InventedStoreUpdateSchema.model_validate(update).model_dump(mode="json"), 201


@testing_record_bp.route("/standalone-chats/<uuid:chat_id>/close", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
    ),
)
@inject
def close_standalone_chat(
    chat_id: uuid.UUID,
    chat_service: StandaloneChatService = Provide[
        ServiceContainer.standalone_chat_service
    ],
) -> tuple[str, int]:
    """Close the chat's open run now, as the close timer closes it once
    `CHAT_CLOSE_TIMEOUT` has passed since its last turn: its controller
    session ended and its close's record written, the chat stopped and
    keeping everything it holds, its next message resuming it (F180.2).

    Returns:
        204: The chat is stopped
        400: The stage is prd
        404: No chat has the id
        409: The chat is stopped already, or a turn of it is in flight
        502: The controller did not answer, or failed, the session's end
    """
    chat_service.close(chat_id)
    return "", 204


@testing_record_bp.route("/projects/<uuid:project_id>/waits", methods=["POST"])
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


@testing_record_bp.route("/tracker-events/<tracker>", methods=["POST"])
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
    """Deliver a card's change of state as `POST /api/tracker-events/<tracker>`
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


@testing_record_bp.route("/waits/due", methods=["POST"])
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


@testing_record_bp.route("/waits/<uuid:item_id>/run", methods=["POST"])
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


@testing_record_bp.route("/waits/<uuid:item_id>/close", methods=["POST"])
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


@testing_record_bp.route("/scenarios", methods=["POST"])
@api.validate(
    json=InventedScenarioCreateSchema,
    resp=SpectreeResponse(
        HTTP_201=InventedScenarioSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_scenario(
    scenario_service: ScenarioService = Provide[ServiceContainer.scenario_service],
) -> Any:
    """Load an invented scenario: its conversations, each published whole
    through the service a collector's publication writes through, its last
    moment now, and what Pilot holds of those it ran, each on the project
    given for the scenario's: its Session and Turns, and its work item, job
    or chat (F122.6). The conversation the scenario names a group for is
    adopted by the group's adopted project, made where the record has none
    (F152.8). A second load on the same projects replaces the first, the
    record holding the scenario there once, as it was loaded last; a load on
    other projects is a scenario of its own beside it.

    Returns:
        201: The scenario's transcripts, each with the project that adopted it
        400: The projects given are not the scenario's that Pilot ran a
            session on, or the stage is prd
        404: No project has an id given, or no person the handle a Turn's
            author is
        409: The stage has no service user to make the group's adopted project
    """
    data = InventedScenarioCreateSchema.model_validate(request.get_json())
    transcripts = scenario_service.load(SCENARIOS[data.scenario], data.projects)
    adopting = scenario_service.adopting(transcripts)
    return InventedScenarioSchema(
        transcripts=[
            InventedTranscriptSchema(
                session_id=transcript.session_id,
                agent_id=transcript.agent_id,
                adopted_by=(
                    None
                    if transcript.adopted_project_id is None
                    else InventedAdoptedProjectSchema(
                        id=transcript.adopted_project_id,
                        name=project_name(adopting[transcript.adopted_project_id]),
                    )
                ),
            )
            for transcript in transcripts
        ]
    ).model_dump(mode="json"), 201


@testing_record_bp.route("/walks", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(HTTP_201=InventedWalkSchema, HTTP_400=ApiErrorResponseSchema),
)
@inject
def create_walk(
    walk_service: WalkService = Provide[ServiceContainer.walk_service],
) -> Any:
    """End a walk as a collector tells its end, through the same service
    (F152.14): the walk is stamped now, and where a transcript was published
    since the walk before ended, a loaded scenario's among them, every
    person's connections are sent `collection_changed` once the walk has
    committed. The call has no body.

    Returns:
        201: The walk's end, and whether its event is sent
        400: The stage is prd
    """
    ended = walk_service.end()
    return InventedWalkSchema(
        ended_at=ended.ended_at, announced=ended.announced
    ).model_dump(mode="json"), 201


def _saved(ingested: Ingested) -> dict[str, Any]:
    return InventedSaveSchema(
        held=ingested.held,
        faults=[
            InventedFaultSchema(line=fault.line, message=fault.message)
            for fault in ingested.faults
        ],
    ).model_dump()
