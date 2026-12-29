"""Schemas for /api/projects/ui/projects: the project list's tabs, a project's head, by
its id or its address, the project an address names, and the changes of its
standing."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.reference import ProjectState, SessionState, TaskStatus
from app.schemas.chats import ChatMessageRequestSchema
from app.schemas.timeline_work import EstimateSchema


class ProjectStatus(StrEnum):
    """A project's status, its tab's one icon (F141.1; DB Project Status):
    derived on request, never stored, the list of its values the API's
    (decision 53)."""

    RUNNING = "running"
    WAITING_ON_YOU = "waiting_on_you"
    WAITING_ON_EVENT = "waiting_on_event"
    DONE = "done"
    IDLE = "idle"
    PAUSING = "pausing"
    PAUSED = "paused"


STATUS_DESCRIPTION = (
    "The project's status, one for every viewer (F141.1; DB 228): paused, or "
    "pausing while one of its sessions runs a turn; else running while a work "
    "item or a job runs, waiting_on_you while an open item waits on a member, "
    "waiting_on_event while a wait is open, done while every step of a plan is "
    "done, idle otherwise; null for a draft and a finished project"
)


ADDRESS_DESCRIPTION = (
    "The project's address, the name its pages' URLs take: its slug once Create "
    "project has given it one, else `draft-<number>`, the name of its folder"
)


class ProjectListQuerySchema(BaseModel):
    """Which of the two lists: the project list, or the archived projects."""

    archived: bool = Field(
        default=False,
        description="True for the archived projects; false for every other",
    )


class ProjectCreateRequestSchema(ChatMessageRequestSchema):
    """A new project's first message: a person's, from the plus (F46.1), or
    the brief of a call made as a service user, with what a call alone names
    (F150.9)."""

    title: str | None = Field(
        default=None,
        description=(
            "A call's alone: the draft's title, one line, which names the "
            "project until Pilot writes its own"
        ),
        examples=["Sort the inbox"],
    )
    for_: str | None = Field(
        default=None,
        alias="for",
        min_length=1,
        description=(
            "A call's alone: the handle of the person the project is started "
            "for, a member of it from its start"
        ),
        examples=["ada"],
    )
    autopilot: bool = Field(
        default=False,
        description="A call's alone: auto pilot on from the draft's start (F4)",
    )
    unattended: bool = Field(
        default=False,
        description=(
            "A call's alone: the project started unattended, Pilot creating, "
            "finishing and archiving it itself (F151); refused where it would "
            "have no member, `for` naming nobody and no person joining the "
            "projects started on their behalf"
        ),
    )

    @field_validator("title")
    @classmethod
    def _one_line(cls, title: str | None) -> str | None:
        if title is None:
            return None
        if not title.strip() or len(title.splitlines()) > 1:
            raise ValueError("a title is one line of words")
        return title.strip()


class ProjectLookupQuerySchema(BaseModel):
    """An address of a project, as a page's URL names it."""

    address: str = Field(
        min_length=1,
        description=(
            "The project's slug, a draft's `draft-<number>`, which goes on naming "
            "its project once Create project has given it its slug, the "
            "project's id, or a link of the stage's to it or to a thing of it, "
            "whose folder names it; an address that reads as an id is one"
        ),
        examples=["recipe-box", "draft-7"],
    )


class ProjectAddressSchema(BaseModel):
    """The project an address names, and the address it is at now: a
    `draft-<number>` or an id looked up is answered with the address its
    pages take."""

    id: uuid.UUID = Field(description="The project's id")
    address: str = Field(description=ADDRESS_DESCRIPTION, examples=["recipe-box"])


class PlanProgressSchema(BaseModel):
    """Where the plan stands, as the head's step and a tab's status line read it."""

    done: int = Field(description="The plan's steps done", examples=[2])
    total: int = Field(
        description="The plan's steps, removed ones not counted", examples=[5]
    )
    in_progress: list[str] = Field(
        description="The titles of the steps in progress, in the plan's order",
        examples=[["Build the recipe card page"]],
    )


class BadgeSchema(BaseModel):
    """A tab's badge: the items waiting on the signed-in person (F1.4)."""

    count: int = Field(
        description=(
            "The project's open items waiting on the signed-in person: prose items "
            "but the opening, a notice only when it is urgent, a work item stopped "
            "or failed to start, never a wait; not those for another person"
        ),
        examples=[2],
    )
    urgent: bool = Field(description="Whether one of them is urgent")
    folded: int = Field(
        description=(
            "How many of them are folded on the timeline: while it counts one "
            "and that one is folded, the badge is a ring"
        ),
        examples=[0],
    )


class ProjectTabSchema(BaseModel):
    """What a project's tab in the list shows."""

    id: uuid.UUID = Field(description="The project's id")
    address: str = Field(description=ADDRESS_DESCRIPTION, examples=["recipe-box"])
    name: str | None = Field(
        description="The draft's title; null while the draft has none",
        examples=["Recipe box"],
    )
    ticket: str | None = Field(
        description="The ticket id, from the plan; null when it has none",
        examples=["RB-12"],
    )
    state: ProjectState = Field(description="The project's state")
    finished_at: datetime | None = Field(
        description="When the project finished; null unless its state is finished"
    )
    status: ProjectStatus | None = Field(description=STATUS_DESCRIPTION)
    member: bool = Field(
        description="Whether the signed-in person is a member of the project"
    )
    progress: PlanProgressSchema
    badge: BadgeSchema


class ProjectListResponseSchema(BaseModel):
    """The projects of one list, in the order they were created."""

    projects: list[ProjectTabSchema]


class MemberSchema(BaseModel):
    """A member, as an avatar draws them (F106, F132)."""

    handle: str = Field(description="The member's handle", examples=["ada"])
    name: str = Field(
        description="The full name, the avatar's tooltip", examples=["Ada Example"]
    )
    initials: str = Field(description="The avatar's initials", examples=["AE"])
    avatar_slot: int = Field(
        description="The avatar's palette slot, from 1", examples=[1]
    )


class PlanNoteSchema(BaseModel):
    """An open note the agent keeps on a step or on the plan."""

    id: str = Field(
        description="The note's id in `plan.json`", examples=["card-layout"]
    )
    link: str = Field(
        description="The note's full link, the one its link icon copies (F185.1)",
        examples=[
            "https://pilot.example.com/projects/recipe-box/plan/notes/card-layout-cards-are-one-column"
        ],
    )
    summary: str = Field(examples=["Cards are one column"])
    content: str = Field(
        examples=["Ben chose one column, the ingredients above the method."]
    )


class PlanTaskSchema(BaseModel):
    """A step of the plan, with its open notes."""

    id: str = Field(description="The step's id in `plan.json`", examples=["build"])
    link: str = Field(
        description="The step's full link, the one its link icon copies (F185.1)",
        examples=[
            "https://pilot.example.com/projects/recipe-box/plan/build-build-the-recipe-card-page"
        ],
    )
    title: str = Field(examples=["Build the recipe card page"])
    status: TaskStatus = Field(description="The step's status")
    notes: list[PlanNoteSchema] = Field(description="The step's open notes")


class EtaSchema(BaseModel):
    """The badge of the time a running work item still takes, as the app
    words it, which the projects surface hands back (F150.23): none of its
    figures."""

    line: str = Field(
        description=(
            "The badge in words: the time left as a screen reader names it; "
            "longer than usual, the alert's sentence with no figure in it, "
            "after the time left where the badge keeps it (F156.7, F156.14)"
        ),
        examples=["25 min left"],
    )
    kind: str | None = Field(
        description=(
            "The kind of the running step, as its run published it, the first "
            "on the list of several; null where no step runs or it has none"
        ),
        examples=["code-writer"],
    )


class HeadWorkSchema(BaseModel):
    """A work item on a project's head: one whose session runs, starts or
    waits at the gate, or one stopped or failed that waits on a person."""

    id: uuid.UUID = Field(description="The work item's id, its session's")
    seq: int = Field(
        description="The work item's number on the project's timeline", examples=[12]
    )
    title: str | None = Field(
        description="The work item's title", examples=["Renaming the badge"]
    )
    environment: str | None = Field(
        description=(
            "The name of the environment its session runs in; null while the "
            "session has none, its start waiting at the gate"
        ),
        examples=["Recipe box 2"],
    )
    state: SessionState = Field(
        description=(
            "Its session's state, as its timeline item's `work.state` reads it: "
            "`held`, `starting` or `running` in `running_work`, `stopped` or "
            "`failed` in `stopped_work`"
        ),
        examples=["running"],
    )
    pilots_own: bool = Field(
        description=(
            "Whether it is Pilot's own work, a background job in the store, as "
            "its timeline item's `work.pilots_own` reads it (F59.1); false for a "
            "worker's run"
        )
    )
    in_progress: list[str] = Field(
        description=(
            "The labels of its run's steps in progress, in its list's order, as "
            "its progress button names them (F145.2)"
        ),
        examples=[["Build the card page"]],
    )
    steps_done: int = Field(
        description=(
            "The steps of its run's list that are done, of `steps_total` "
            "(F145.1); 0 while it has published none, and for a job"
        ),
        examples=[2],
    )
    steps_total: int = Field(
        description=(
            "The steps on its run's list, its timeline item's `work.progress`, "
            "in all; 0 while it has published none, and for a job, whose run "
            "publishes none"
        ),
        examples=[5],
    )
    eta: EtaSchema | None = Field(
        description=(
            "Its badge of the time it still takes; null where it shows none, as "
            "for one that does not run (F156.8)"
        )
    )


class ProjectEstimateSchema(EstimateSchema):
    """The badge a project's head shows, of the time its running work still
    takes (F156.8): one of its running work items', the first of those a
    running step has outrun, else the workflow-marked one with the most time
    left, else the one with the most time left."""

    item_id: uuid.UUID = Field(
        description=(
            "The work item it is of, one of `running_work`, which the alert's "
            "sentence names"
        )
    )


class FinishedWithSchema(BaseModel):
    """The settings a finished project ran with, as at its finish, its latest
    (F150.7): the Finish switches auto pilot off, and a person's the
    unattended flag, so the head's own read off once it is finished."""

    autopilot: bool = Field(description="Whether auto pilot was on at its finish")
    unattended: bool = Field(description="Whether it was unattended at its finish")


class ProjectHeadSchema(BaseModel):
    """What a project's head, its popovers and its menu read."""

    id: uuid.UUID = Field(description="The project's id")
    address: str = Field(description=ADDRESS_DESCRIPTION, examples=["recipe-box"])
    name: str | None = Field(
        description="The draft's title; null while the draft has none",
        examples=["Recipe box"],
    )
    ticket: str | None = Field(
        description="The ticket id, from the plan; null when it has none",
        examples=["RB-12"],
    )
    repo: str | None = Field(
        description="The repository, from the plan; null when it has none",
        examples=["pvginkel/RecipeBox"],
    )
    state: ProjectState = Field(description="The project's state")
    archived: bool = Field(description="Whether the project is archived")
    autopilot: bool = Field(
        description=(
            "Whether auto pilot is on now; a finished project's is off, "
            "`finished_with` saying whether it was on at its finish"
        )
    )
    unattended: bool = Field(
        description=(
            "Whether the project is unattended now: Pilot creates, finishes and "
            "archives it itself, set by the call that started it alone (F151.1); "
            "`finished_with` says whether a finished project was at its finish"
        )
    )
    finished_with: FinishedWithSchema | None = Field(
        description=(
            "The settings the project ran with as at its finish, its latest; "
            "null unless it is finished (F150.7)"
        )
    )
    status: ProjectStatus | None = Field(description=STATUS_DESCRIPTION)
    member: bool = Field(
        description="Whether the signed-in person is a member of the project"
    )
    members: list[MemberSchema] = Field(
        description="The members, in the order they joined"
    )
    creator: MemberSchema | None = Field(
        description=(
            "The person who created the project, from the plus, as an avatar "
            "draws them, whether or not they are still a member; null where a "
            "service user created it: a call's draft and an adopted project"
        )
    )
    progress: PlanProgressSchema
    tasks: list[PlanTaskSchema] = Field(description="The plan's steps, in order")
    notes: list[PlanNoteSchema] = Field(description="The plan's own open notes")
    running_work: list[HeadWorkSchema] = Field(
        description=(
            "The work items whose session runs, starts or waits at the gate, in "
            "timeline order: those whose sessions Finish and Archive stop (F5.1)"
        )
    )
    stopped_work: list[HeadWorkSchema] = Field(
        description=(
            "The open work items whose session stopped or failed and that wait "
            "on a person, in timeline order: a job of Pilot's until it is "
            "retried, and none while its nudge is owed, a usage halt's hard "
            "stop carrying it on (F94.5). One leaves the list once resumed, "
            "retried or closed; it reads the same to every caller, and "
            "`open_items` counts each"
        )
    )
    estimate: ProjectEstimateSchema | None = Field(
        description=(
            "The time its running work still takes, its head's badge, as it "
            "read when this was built; null while none of `running_work` "
            "shows a badge (F156.6, F156.8)"
        )
    )
    open_items: int = Field(
        description=(
            "The project's open items, the opening and `running_work` not counted: "
            "those Finish closes unanswered"
        ),
        examples=[3],
    )
    autopilot_may_take: int = Field(
        description=(
            "The open confirmations the switch would answer: unanswered "
            "confirmation blocks of open items whose reason does not ask under "
            "auto pilot (`because.asks_under_autopilot` false). Turning auto "
            "pilot on with any asks first whether to answer them (F4.2)"
        ),
        examples=[2],
    )
    create_refusal: str | None = Field(
        description=(
            "Why Create project cannot be pressed now (F48.1): Pilot writing in "
            "the definition chat, nothing drafted, or a draft with no valid slug; "
            "for an archived project or one past its draft, its standing. Null "
            "when it can be pressed; an ask the draft leaves open is no reason"
        ),
        examples=["Pilot is writing"],
    )
    url: str = Field(
        description="The project's page in the app",
        examples=["https://pilot.example.com/projects/recipe-box"],
    )


class TransitionRequestSchema(BaseModel):
    """A change of a project's standing the signed-in person makes."""

    kind: Literal[
        "opened",
        "finished",
        "reopened",
        "archived",
        "brought_back",
        "autopilot_on",
        "autopilot_off",
        "paused",
        "resumed",
        "unattended_off",
    ] = Field(
        description=(
            "Which change: Create project, Finish, Reopen, Archive, Bring back, "
            "auto pilot switched on or off, the project paused or resumed, or "
            "the project taken over, its unattended flag switched off. "
            "It must follow from the project's standing: Create project from a "
            "draft its head's `create_refusal` does not refuse, Finish from "
            "open, Reopen from finished, Archive from unarchived, Bring back "
            "from archived, auto pilot on from off on an open project, off from "
            "on, the pause from not paused on an open project, the resume from "
            "paused, the take-over from `unattended`; an archived project takes "
            "Bring back alone"
        ),
        examples=["finished"],
    )
    answer_confirmations: bool = Field(
        default=False,
        description=(
            "The switch's dialog's Yes, with `autopilot_on` alone: every open "
            "confirmation the switch would answer, the head's "
            "`autopilot_may_take`, answered Yes by the caller through "
            "`autopilot` as auto pilot turns on (F4.2)"
        ),
    )

    @model_validator(mode="after")
    def _yes_with_autopilot_on(self) -> "TransitionRequestSchema":
        if self.answer_confirmations and self.kind != "autopilot_on":
            raise ValueError("`answer_confirmations` goes with `autopilot_on` alone")
        return self


class WorkItemEstimateSchema(BaseModel):
    """A running work item's badge."""

    id: uuid.UUID = Field(description="The work item's id")
    estimate: EstimateSchema = Field(description="What its badge shows")


class ProjectEstimatesSchema(BaseModel):
    """The time a project's running work still takes, as it reads now: what a
    page that shows a badge reads again each minute (F156.8)."""

    estimate: ProjectEstimateSchema | None = Field(
        description=(
            "The project's head's badge, a head's `estimate`; null while none "
            "of its running work items shows one"
        )
    )
    work_items: list[WorkItemEstimateSchema] = Field(
        description=(
            "Each open work item whose session runs and whose badge shows, in "
            "timeline order, with its timeline item's `work.estimate` as it "
            "reads now; a work item not listed shows no badge"
        )
    )
