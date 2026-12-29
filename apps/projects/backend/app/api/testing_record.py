"""Testing endpoints that make the record's states the UI cannot make
(TEST-6): people who never signed in, a service user's row as
`create-service-user` makes it (DB 338), and a read of whom the app has of
Core's Users; environments, the store the record names among them, projects in every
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
from app.schemas.testing_record import (
    CopiedPeopleSchema,
    InventedAdoptedProjectSchema,
    InventedArchivedSchema,
    InventedAttachmentsCreateSchema,
    InventedAttachmentsSchema,
    InventedEnvironmentSchema,
    InventedFaultSchema,
    InventedItemCreateSchema,
    InventedItemSchema,
    InventedPersonCreateSchema,
    InventedPersonSchema,
    InventedPlanSaveSchema,
    InventedProjectCreateSchema,
    InventedProjectSchema,
    InventedSaveCreateSchema,
    InventedSaveSchema,
    InventedScenarioCreateSchema,
    InventedScenarioSchema,
    InventedSightingsQuerySchema,
    InventedSightingsSchema,
    InventedStoreUpdateCreateSchema,
    InventedStoreUpdateSchema,
    InventedTranscriptSchema,
    InventedWalkSchema,
    ServiceUserSchema,
)
from app.services.container import ServiceContainer
from app.services.people_service import PeopleService
from app.services.project_draft import project_name
from app.services.scenario_service import SCENARIOS, ScenarioService
from app.services.standalone_chat_service import StandaloneChatService
from app.services.store_update_service import StoreUpdateService
from app.services.test_data_service import TestDataService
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


@testing_record_bp.route("/people", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=CopiedPeopleSchema,
        HTTP_400=ApiErrorResponseSchema,
    )
)
@inject
def read_people(
    test_data_service: TestDataService = Provide[ServiceContainer.test_data_service],
) -> Any:
    """Read whom this app has of Core's Users. One who is made at Core and never
    calls here comes by Core's event alone, so whoever made them waits on this
    before naming them in the record.

    Returns:
        200: Their handles, and the last event of Core's that was handled
        400: The stage is prd
    """
    return test_data_service.copied_people().model_dump()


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
    moment now, the weeks' four quota weeks the last that are over, and what
    Pilot holds of those it ran, each on the project given for the
    scenario's: its Session and Turns, and its work item, job or chat
    (F122.6). The conversation the scenario names a group for is adopted by
    the group's adopted project, made where the record has none (F152.8). A
    second load on the same projects replaces the first, the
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
    transcripts = scenario_service.load(SCENARIOS[data.scenario](), data.projects)
    adopting = scenario_service.adopting(transcripts)
    return InventedScenarioSchema(
        transcripts=[
            InventedTranscriptSchema(
                id=transcript.id,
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
