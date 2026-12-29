"""The projects as the signed-in person reads them, the project list, the
archived projects, the project an address names, a project's head, its
timeline, the time its running work still takes (F156.8), the index of its
items (F150.8), its draft, its handbook and its journal (F1, F2, F3, F8,
F37.4, F129.4, F169.4, D012); a
draft made with its first message (F46.1), or by a call with its brief
(F150.9), and their answers to its asks in
place (F47.4); and what they change of a project's standing: its transitions,
Create project and its pause among them, and their membership (F4.1, F5, F6,
F48, F127, F128, F141.2)."""

import uuid
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, request
from spectree import Response as SpectreeResponse

from app.api.caller import caller
from app.engine.paths import folder
from app.engine.permalinks import note_path, task_path
from app.exceptions import ValidationException
from app.models import PlanNote, User
from app.models.reference import DocumentRole, TransitionKind, UserKind
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.items import ActionDoneRequestSchema, AnswerRequestSchema
from app.schemas.projects import (
    BadgeSchema,
    EtaSchema,
    FinishedWithSchema,
    HeadWorkSchema,
    MemberSchema,
    PlanNoteSchema,
    PlanProgressSchema,
    PlanTaskSchema,
    ProjectAddressSchema,
    ProjectCreateRequestSchema,
    ProjectEstimateSchema,
    ProjectEstimatesSchema,
    ProjectHeadSchema,
    ProjectListQuerySchema,
    ProjectListResponseSchema,
    ProjectLookupQuerySchema,
    ProjectTabSchema,
    TransitionRequestSchema,
    WorkItemEstimateSchema,
)
from app.schemas.timeline import (
    IndexedItemSchema,
    ItemIndexQuerySchema,
    ItemIndexSchema,
    ProjectDocumentSchema,
    TimelineSchema,
)
from app.schemas.timeline_work import EstimateSchema
from app.services.brief_service import Call
from app.services.caller_environment_service import (
    CALLER_ENVIRONMENT_HEADER,
    CallerEnvironmentService,
)
from app.services.chat_service import ChatService
from app.services.container import ServiceContainer
from app.services.draft_service import DraftService
from app.services.people_service import PeopleService, initials
from app.services.project_service import (
    HeadWork,
    PlanProgress,
    ProjectHead,
    ProjectService,
)
from app.services.step_estimate import WorkEstimate
from app.services.timeline_service import TimelineService
from app.services.tree_read_service import TreeReadService
from app.utils.spectree_config import api

# The screen's, and another program's: a route that both call is on both.
projects_bp = Blueprint("projects", __name__, url_prefix="/projects")
external_projects_bp = Blueprint("projects", __name__, url_prefix="/projects")


def _progress(progress: PlanProgress) -> PlanProgressSchema:
    return PlanProgressSchema(
        done=progress.done,
        total=progress.total,
        in_progress=list(progress.in_progress),
    )


def _note(note: PlanNote, base: str) -> PlanNoteSchema:
    """A note, its link under its project's link `base`."""
    return PlanNoteSchema(
        id=note.note_id,
        link=f"{base}/{note_path(note.note_id, note.summary)}",
        summary=note.summary,
        content=note.content,
    )


def _member(person: User) -> MemberSchema:
    # Members and the head's creator are people, Pilot never one (F127), and a
    # person's row has a slot (`ck_users_person`).
    assert person.avatar_slot is not None
    return MemberSchema(
        handle=person.handle,
        name=person.name,
        initials=initials(person.name),
        avatar_slot=person.avatar_slot,
    )


def _estimate(estimate: WorkEstimate) -> EstimateSchema:
    return EstimateSchema.model_validate(estimate, from_attributes=True)


def _project_estimate(estimate: WorkEstimate | None) -> ProjectEstimateSchema | None:
    if estimate is None:
        return None
    return ProjectEstimateSchema(
        item_id=estimate.work_id, **_estimate(estimate).model_dump()
    )


def _eta(estimate: WorkEstimate | None) -> EtaSchema | None:
    if estimate is None:
        return None
    return EtaSchema(line=estimate.line, kind=estimate.kind)


def _head_work(work: HeadWork) -> HeadWorkSchema:
    return HeadWorkSchema(
        id=work.id,
        seq=work.seq,
        title=work.title,
        environment=work.environment,
        state=work.state,
        pilots_own=work.pilots_own,
        in_progress=list(work.in_progress),
        steps_done=work.steps_done,
        steps_total=work.steps_total,
        eta=_eta(work.estimate),
    )


def _head(head: ProjectHead) -> dict[str, Any]:
    project = head.project
    return ProjectHeadSchema(
        id=project.id,
        address=folder(project),
        name=project.name,
        ticket=project.ticket,
        repo=project.repo,
        state=project.state_code,
        archived=project.archived,
        autopilot=project.autopilot,
        unattended=project.unattended,
        finished_with=(
            None
            if head.finished_with is None
            else FinishedWithSchema.model_validate(
                head.finished_with, from_attributes=True
            )
        ),
        status=head.status,
        member=head.member,
        members=[_member(person) for person in head.members],
        creator=None if head.creator is None else _member(head.creator),
        progress=_progress(head.progress),
        tasks=[
            PlanTaskSchema(
                id=step.task.task_id,
                link=f"{head.url}/{task_path(step.task.task_id, step.task.title)}",
                title=step.task.title,
                status=step.task.status_code,
                notes=[_note(note, head.url) for note in step.notes],
            )
            for step in head.steps
        ],
        notes=[_note(note, head.url) for note in head.notes],
        running_work=[_head_work(work) for work in head.running_work],
        stopped_work=[_head_work(work) for work in head.stopped_work],
        estimate=_project_estimate(head.estimate),
        open_items=head.open_items,
        autopilot_may_take=head.autopilot_may_take,
        create_refusal=head.create_refusal,
        url=head.url,
    ).model_dump(mode="json")


@projects_bp.route("", methods=["GET"])
@external_projects_bp.route("", methods=["GET"])
@api.validate(
    query=ProjectListQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ProjectListResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
    ),
)
@inject
def list_projects(
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Read the project list's tabs, or with `archived` the archived projects',
    each with its status and its badge for the caller.

    Returns:
        200: The projects, in the order they were created
        400: `archived` is not a boolean
        401: No one is signed in
        403: The caller lacks the editor role
    """
    query = ProjectListQuerySchema.model_validate(request.args.to_dict())
    return ProjectListResponseSchema(
        projects=[
            ProjectTabSchema(
                id=tab.project.id,
                address=folder(tab.project),
                name=tab.project.name,
                ticket=tab.project.ticket,
                state=tab.project.state_code,
                finished_at=tab.finished_at,
                status=tab.status,
                member=tab.member,
                progress=_progress(tab.progress),
                badge=BadgeSchema(
                    count=tab.badge.count,
                    urgent=tab.badge.urgent,
                    folded=tab.badge.folded,
                ),
            )
            for tab in project_service.tabs(caller(), query.archived)
        ]
    ).model_dump(mode="json")


@projects_bp.route("", methods=["POST"])
@external_projects_bp.route("", methods=["POST"])
@api.validate(
    json=ProjectCreateRequestSchema,
    resp=SpectreeResponse(
        HTTP_201=ProjectHeadSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def create_project(
    project_service: ProjectService = Provide[ServiceContainer.project_service],
    chat_service: ChatService = Provide[ServiceContainer.chat_service],
    people_service: PeopleService = Provide[ServiceContainer.people_service],
    caller_environment_service: CallerEnvironmentService = Provide[
        ServiceContainer.caller_environment_service
    ],
) -> Any:
    """Start a new project with the signed-in person's first message to it
    (F46.1): a draft, its creator its one member and its draft, `project.md`,
    empty, and its definition chat started with the words, as a message to a
    draft with no chat starts it. A message refused leaves no draft.

    Called as a service user, it is a call's draft (F150.9): the service user
    its creator and no member, its members the person `for` names and every
    person who joins the projects started on their behalf, `title` its name
    until Pilot writes its own, and the words the call's brief, the service
    user's message, under a brief that names the environment the call came
    from, the request's `X-Pilot-Environment`, and `for`. `autopilot` turns
    auto pilot on at the draft's birth and `unattended` starts it unattended
    (F4, F151; DB 340).

    Returns:
        201: The draft's head
        400: The message has no words; the title is no one line of words; or
            a person names a title or `for`, or turns `autopilot` or
            `unattended` on
        401: No one is signed in
        403: The caller lacks the editor role
        404: A call's `for` is no person's handle
        409: The caller has not chosen a handle; Pilot is updating its store;
            no controller or store environment is configured; or a call
            unattended would have no member
    """
    body = ProjectCreateRequestSchema.model_validate(request.get_json())
    auth = caller()
    author = people_service.find(auth)
    if author is not None and author.kind_code is UserKind.SERVICE:
        environment = request.headers.get(CALLER_ENVIRONMENT_HEADER)
        call = Call(
            environment=(
                caller_environment_service.name(environment) if environment else None
            ),
            for_handle=body.for_,
        )
        project = project_service.create_by_call(
            author,
            body.title,
            body.for_,
            autopilot=body.autopilot,
            unattended=body.unattended,
        )
    else:
        author = people_service.require_person(auth, "start a new project")
        if (
            body.title is not None
            or body.for_ is not None
            or body.autopilot
            or body.unattended
        ):
            raise ValidationException(
                "Cannot start a new project with a title, for a person, with auto"
                " pilot or unattended because a call alone names them"
            )
        call = None
        project = project_service.create(auth)
    chat_service.send(project.id, author, body.words, call)
    return _head(project_service.head(auth, project.id)), 201


@projects_bp.route("/lookup", methods=["GET"])
@api.validate(
    query=ProjectLookupQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ProjectAddressSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def lookup_project(
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Find the project an address names, a page's URL: its slug, a draft's
    `draft-<number>`, still its project's after Create project, its id, or
    a link of the stage's, by its folder; answered with the address its
    pages take now.

    Returns:
        200: The project's id and its address
        400: No address is given
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project is at the address
    """
    query = ProjectLookupQuerySchema.model_validate(request.args.to_dict())
    project = project_service.at_address(query.address)
    return ProjectAddressSchema(id=project.id, address=folder(project)).model_dump(
        mode="json"
    )


@external_projects_bp.route("/head", methods=["GET"])
@api.validate(
    query=ProjectLookupQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ProjectHeadSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def get_project_at_address(
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Read the head of the project an address names: its slug, a draft's
    `draft-<number>`, still its project's after Create project, its id, or
    a link of the stage's, by its folder.

    Returns:
        200: The project's head
        400: No address is given
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project is at the address
    """
    query = ProjectLookupQuerySchema.model_validate(request.args.to_dict())
    project = project_service.at_address(query.address)
    return _head(project_service.head(caller(), project.id))


@external_projects_bp.route("/items", methods=["GET"])
@api.validate(
    query=ItemIndexQuerySchema,
    resp=SpectreeResponse(
        HTTP_200=ItemIndexSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    ),
)
@inject
def list_items_at_address(
    project_service: ProjectService = Provide[ServiceContainer.project_service],
    tree_read_service: TreeReadService = Provide[ServiceContainer.tree_read_service],
) -> Any:
    """Read the index of the items of the project an address names, as its
    `timeline.json` holds it, each row with the item's fold, its read and
    Pilot's work on it as the timeline reads them now: the open items, or
    with `open` false every one, and with `kind` those of that kind alone.
    No screen reads it: the timeline's own route carries each item's body
    and no path.

    Returns:
        200: The items, in `seq` order
        400: No address is given, or `open` or `kind` is none of its values
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project is at the address
    """
    query = ItemIndexQuerySchema.model_validate(request.args.to_dict())
    project = project_service.at_address(query.address)
    return ItemIndexSchema(
        items=[
            IndexedItemSchema.model_validate(item, from_attributes=True)
            for item in tree_read_service.items(project, query.open, query.kind)
        ]
    ).model_dump(mode="json")


@projects_bp.route("/<uuid:project_id>", methods=["GET"])
@external_projects_bp.route("/<uuid:project_id>", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectHeadSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    )
)
@inject
def get_project(
    project_id: uuid.UUID,
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Read a project's head: its standing and status, its members and its
    plan.

    Returns:
        200: The project's head
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id
    """
    return _head(project_service.head(caller(), project_id))


@projects_bp.route("/<uuid:project_id>/timeline", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=TimelineSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    )
)
@inject
def get_timeline(
    project_id: uuid.UUID,
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
) -> Any:
    """Read a project's timeline whole: every item in order, as its line and
    its open form show it.

    Returns:
        200: The timeline
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id
    """
    return timeline_service.timeline(project_id)


@projects_bp.route("/<uuid:project_id>/estimates", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectEstimatesSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    )
)
@inject
def get_estimates(
    project_id: uuid.UUID,
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Read the time a project's running work still takes, as it reads now:
    its head's badge and its running work items', computed by the server at
    each read, which a page that shows a badge makes each minute (F156.8,
    F156.12).

    Returns:
        200: The project's estimate and its running work items'
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id
    """
    estimates = project_service.estimates(project_id)
    return ProjectEstimatesSchema(
        estimate=_project_estimate(estimates.project),
        work_items=[
            WorkItemEstimateSchema(id=estimate.work_id, estimate=_estimate(estimate))
            for estimate in estimates.work_items
        ],
    ).model_dump(mode="json")


@projects_bp.route("/<uuid:project_id>/draft", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectDocumentSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    )
)
@inject
def get_draft(
    project_id: uuid.UUID,
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
) -> Any:
    """Read the project document, `project.md`, read only: the draft as Pilot
    keeps it after Create project (F37.4).

    Returns:
        200: The draft as last published
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id
    """
    return timeline_service.project_document(project_id, DocumentRole.DRAFT).model_dump(
        mode="json"
    )


@projects_bp.route(
    "/<uuid:project_id>/draft/blocks/<block_id>/answer", methods=["POST"]
)
@api.validate(
    json=AnswerRequestSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def answer_draft_block(
    project_id: uuid.UUID,
    block_id: str,
    draft_service: DraftService = Provide[ServiceContainer.draft_service],
) -> tuple[str, int]:
    """Answer a block of the draft in place, as the signed-in person, now,
    through the app: written into `project.md` (F47.4).

    Returns:
        204: The answer is recorded
        400: The body is not an answer
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id, or its draft has no block of the id
        409: The caller has not chosen a handle, the project is no draft or is
            archived, or the block takes no such answer
    """
    body = AnswerRequestSchema.model_validate(request.get_json())
    draft_service.answer(caller(), project_id, block_id, body.answer, body.note)
    return "", 204


@projects_bp.route("/<uuid:project_id>/draft/blocks/<block_id>/done", methods=["POST"])
@api.validate(
    json=ActionDoneRequestSchema,
    resp=SpectreeResponse(
        HTTP_204=None,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def mark_draft_action_done(
    project_id: uuid.UUID,
    block_id: str,
    draft_service: DraftService = Provide[ServiceContainer.draft_service],
) -> tuple[str, int]:
    """Mark an action of the draft without options Done in place, as the
    signed-in person, now, with the paste-back as its note (F47.4).

    Returns:
        204: The Done is recorded
        400: The body is not a Done
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id, or its draft has no block of the id
        409: The caller has not chosen a handle, the project is no draft or is
            archived, or the block is no action without options
    """
    body = ActionDoneRequestSchema.model_validate(request.get_json())
    draft_service.done_action(caller(), project_id, block_id, body.note)
    return "", 204


@projects_bp.route("/<uuid:project_id>/handbook", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectDocumentSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    )
)
@inject
def get_handbook(
    project_id: uuid.UUID,
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
) -> Any:
    """Read the project's handbook, `handbook.md`, read only (F129.4); born
    empty at Create project (F129.2).

    Returns:
        200: The handbook as last published
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id, or it is a draft, which has no handbook
    """
    return timeline_service.project_document(
        project_id, DocumentRole.HANDBOOK
    ).model_dump(mode="json")


@projects_bp.route("/<uuid:project_id>/journal", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectDocumentSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
    )
)
@inject
def get_journal(
    project_id: uuid.UUID,
    timeline_service: TimelineService = Provide[ServiceContainer.timeline_service],
) -> Any:
    """Read the project's journal, `journal.md`, Pilot's account of how the
    project's workflow runs go, read only (F169.4); born empty at Create
    project (F169.1).

    Returns:
        200: The journal as last published
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id, or it has no journal: a draft has none,
            and an adopted project none
    """
    return timeline_service.project_document(
        project_id, DocumentRole.JOURNAL
    ).model_dump(mode="json")


@projects_bp.route("/<uuid:project_id>/transitions", methods=["POST"])
@api.validate(
    json=TransitionRequestSchema,
    resp=SpectreeResponse(
        HTTP_201=ProjectHeadSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    ),
)
@inject
def add_transition(
    project_id: uuid.UUID,
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Change the project's standing, as the signed-in person, now.

    Create project opens a draft: its slug the draft's, its handbook born
    empty, its opening first on the timeline with the draft's copy and the
    material Pilot attached, its definition chat closed, its folder moved
    once committed. Finish also turns auto pilot off, resumes a paused project, stops the
    project's sessions and closes its open items unanswered; Archive stops
    the sessions too, and nothing of the project starts after either. Reopen
    leaves auto pilot off. A resume lets the project's held starts go on.
    Auto pilot turned on with `answer_confirmations` answers Yes, as the
    caller's through `autopilot`, every open confirmation it would have
    taken, each answer doing what a person's does. The take-over switches
    the unattended flag off and changes nothing else; Create project,
    Finish and Reopen of an unattended project switch it off with them, so
    that Create pauses the project as any and Finish puts the archive
    question.

    Returns:
        201: The project's head, with its new standing
        400: The kind is not one a person makes, or `answer_confirmations`
            goes with a kind other than `autopilot_on`
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id
        409: The caller has not chosen a handle, or the project's standing
            does not allow the change, or Create project's draft does not,
            or an answer's job finds no controller configured
    """
    change = TransitionRequestSchema.model_validate(request.get_json())
    auth = caller()
    project_service.transition(
        auth,
        project_id,
        TransitionKind(change.kind),
        autopilot_yes=change.answer_confirmations,
    )
    return _head(project_service.head(auth, project_id)), 201


@projects_bp.route("/<uuid:project_id>/membership", methods=["POST"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_201=ProjectHeadSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    )
)
@inject
def join_project(
    project_id: uuid.UUID,
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Join the project as the signed-in person.

    Returns:
        201: The project's head, the caller a member
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id
        409: The caller has not chosen a handle or is a member, or the
            project is archived
    """
    auth = caller()
    project_service.join(auth, project_id)
    return _head(project_service.head(auth, project_id)), 201


@projects_bp.route("/<uuid:project_id>/membership", methods=["DELETE"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=ProjectHeadSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
    )
)
@inject
def leave_project(
    project_id: uuid.UUID,
    project_service: ProjectService = Provide[ServiceContainer.project_service],
) -> Any:
    """Leave the project as the signed-in person.

    Returns:
        200: The project's head, the caller no member
        401: No one is signed in
        403: The caller lacks the editor role
        404: No project has the id
        409: The caller has not chosen a handle or is no member, or the
            project is archived
    """
    auth = caller()
    project_service.leave(auth, project_id)
    return _head(project_service.head(auth, project_id))
