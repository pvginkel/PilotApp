"""Pilot's work items, as they stand at the moment they are asked for."""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class WorkItemQuerySchema(BaseModel):
    """Which work item is asked for: by a link alone, or by its project and its
    number there."""

    link: str | None = Field(
        default=None,
        description=(
            "Its link, or its session log's, `/projects/<folder>/sessions/<id>`, each in"
            " full or as its path alone"
        ),
        examples=["https://pilot.example.com/projects/recipe-box/items/12-scale-it"],
    )
    project: str | None = Field(
        default=None,
        description=(
            "Its project, beside `number`: the project's id, its folder, the folder"
            " that it had as a draft, or a link to it or to anything of it"
        ),
        examples=["recipe-box"],
    )
    number: int | None = Field(
        default=None,
        ge=1,
        description="Its number in that project",
        examples=[12],
    )

    @model_validator(mode="after")
    def _by_one_of_the_two(self) -> Self:
        by_number = (self.project is not None, self.number is not None)
        if by_number != ((False, False) if self.link is not None else (True, True)):
            raise ValueError("Give a link alone, or a project and a number")
        return self


class WorkProjectSchema(BaseModel):
    """The project that a work item is of."""

    id: UUID = Field(description="The project's id")
    link: str = Field(
        description="The full link to its page",
        examples=["https://pilot.example.com/projects/recipe-box"],
    )
    name: str | None = Field(
        description="Its name, and none while a draft has no title",
        examples=["Recipe box"],
    )


class WorkEnvironmentSchema(BaseModel):
    """The environment that a work item runs in."""

    id: str = Field(
        description="The KubeCoder environment's id", examples=["example-env-1"]
    )
    name: str = Field(description="Its name", examples=["Example-1"])


class WorkWhySchema(BaseModel):
    """Why a work item stands as it does."""

    code: str = Field(
        description=(
            "While it is `queued`: `slot`, no place is free among the work items that"
            " may run at once; `queue`, another job of its project goes first; or"
            " `conversation`, another run on its conversation has to end."
            " While it is `held`: `week_halt` or `five_hour_halt`, the usage halt that"
            " Pilot holds work by; `paused`, its project is; `store_update`;"
            " `controller_unreachable`; `usage_limit`, a limit that cut its run off,"
            " with `until`; or `waiting_for_pilot`, nothing else keeps it, and Pilot has"
            " still to carry it on."
            " When it was `stopped`: `stopped_by_person` or `stopped_by_pilot`;"
            " `environment_stopped`, `environment_deleting`, `environment_gone` or"
            " `environment_error`, what became of its environment under it;"
            " `week_halt`, `five_hour_halt` or `usage_limit`, stopped by Pilot at a"
            " usage limit; `store_update`; or `interrupted_outside_pilot`, its turn was"
            " interrupted by nobody whom Pilot knows of."
            " When it `failed`: `error`."
            " Once it is `done`: how, as `turn_ended`; `cancelled`, it was closed for good"
            " or another job took its place; `finished`, with its project; or"
            " `withdrawn`, before it began"
        ),
        examples=["slot"],
    )
    running: int | None = Field(
        description="How many work items run, where `code` is `slot`", examples=[3]
    )
    by: str | None = Field(
        description=(
            "The handle of who stopped it or closed it, where somebody did; Pilot's is"
            " `agent`"
        ),
        examples=["ada"],
    )
    error: str | None = Field(
        description="What it failed on, in the words of its turn or of its start",
        examples=["The turn ended in an error"],
    )


class WorkUntilSchema(BaseModel):
    """The time that held work waits for."""

    at: datetime = Field(examples=["2026-12-24T10:00:00Z"])
    kind: str = Field(
        description=(
            "What is then: `reset`, the usage limit's, as the run named it, or `retry`,"
            " Pilot's next try, of a run that named none"
        ),
        examples=["reset"],
    )


class WorkStepSchema(BaseModel):
    """A step of a run, as the run gave it."""

    code: str = Field(examples=["P2"])
    label: str = Field(examples=["P2 · Scale the recipes"])
    state: str = Field(description="`pending`, `active` or `done`", examples=["active"])
    why: str | None = Field(
        description="The run's line on it, where it gave one",
        examples=["The second round of its review"],
    )


class WorkTimeLeftSchema(BaseModel):
    """The time that running work still takes, estimated from its steps."""

    minutes: int | None = Field(
        description=(
            "The minutes left, rounded: by fives to 55, 60, and then whole hours. None"
            " where there is no telling, which `longer_than_usual` says"
        ),
        examples=[25],
    )
    longer_than_usual: str | None = Field(
        description=(
            "Whether a running step takes longer than usual, and none where it doesn't:"
            " `outrun`, it runs longer than any it is measured by, or `marked`, its run"
            " marks it as in trouble"
        ),
        examples=["outrun"],
    )
    marked: bool = Field(
        description=(
            "Whether its run marks a running step as in trouble, one that is `outrun`"
            " too"
        )
    )
    kind: str | None = Field(
        description="The kind of the step that runs, as its run gave it",
        examples=["code-writer"],
    )


class WorkSchema(BaseModel):
    """A work item as it stands now, but for its documents."""

    id: UUID = Field(description="The work item's id")
    link: str = Field(
        description="The full link to it",
        examples=["https://pilot.example.com/projects/recipe-box/items/12-scale-it"],
    )
    number: int = Field(description="Its number in its project", examples=[12])
    title: str = Field(examples=["Scale the recipes"])
    project: WorkProjectSchema
    environment: WorkEnvironmentSchema | None = Field(
        description="Where it runs, and none until its start has found a place"
    )
    pilots_own: bool = Field(
        description="Whether it is a job of Pilot's own, and no worker's run"
    )
    state: str = Field(
        description=(
            "`queued`, its start waits for its turn; `held`, something else keeps its"
            " start, or it stopped halfway, at a usage limit or a pause, and Pilot has"
            " still to carry it on; `running`; `waiting_on_person`, its run is over and a"
            " document of it is a person's to answer or to close; `stopped`; `failed`;"
            " or `done`"
        ),
        examples=["running"],
    )
    since: datetime = Field(
        description="Since when it is in that state", examples=["2026-12-24T09:30:00Z"]
    )
    why: WorkWhySchema | None = Field(
        description=(
            "Why. Work that is `held`, `stopped` or `failed` always has one. None while"
            " it runs, while it waits on a person, which its documents say more of, and"
            " while it is `queued` with nothing before it any more"
        )
    )
    until: WorkUntilSchema | None = Field(
        description=(
            "Until when it is held, where it waits by the clock: `why` is then"
            " `usage_limit`. A usage halt of Pilot's own has no time"
        )
    )
    carried_on: bool = Field(
        description=(
            "Whether Pilot carries it on by itself after its turn was cut off, so that"
            " nobody has to: also where it was stopped at a usage limit or failed there"
        )
    )
    steps: list[WorkStepSchema] = Field(
        description="What its run goes through, in order, and empty where it says none"
    )
    time_left: WorkTimeLeftSchema | None = Field(
        description="None where it doesn't run, or its steps give no estimate"
    )


class WorkAskSchema(BaseModel):
    """An open ask of a document."""

    id: str = Field(
        description="The ask's id: its document's, a slash and its own in there",
        examples=["7c0c4c1e-6d5b-4f0e-9a51-7f1c4b9a2d10/D1"],
    )
    link: str = Field(
        description="The full link to it",
        examples=[
            "https://pilot.example.com/projects/recipe-box/items/13-units/blocks/D1-units"
        ],
    )
    kind: str = Field(
        description="`decision`, `question` or `action`", examples=["decision"]
    )
    title: str = Field(examples=["Which units?"])
    holder: str = Field(
        description=(
            "Who has it: `pilot`; `person`, the one that `person` names; or `member`,"
            " any member of the project"
        ),
        examples=["person"],
    )
    person: str | None = Field(
        description="The handle of the person who has it, where `holder` is `person`",
        examples=["ada"],
    )
    since: datetime | None = Field(
        description="Since when a person has it, and none while Pilot has it",
        examples=["2026-12-24T09:30:00Z"],
    )


class WorkDocumentSchema(BaseModel):
    """An open document that a run handed in."""

    id: UUID = Field(description="The document's id")
    link: str = Field(
        description="The full link to it, by which its text can be read",
        examples=["https://pilot.example.com/projects/recipe-box/items/13-units"],
    )
    title: str = Field(examples=["Which units?"])
    person: str | None = Field(
        description="The handle of the person it is for, and none where any member is",
        examples=["ada"],
    )
    pilots: bool = Field(
        description="Whether Pilot has it now, and no person has to do anything with it"
    )
    asks: list[WorkAskSchema] = Field(
        description=(
            "What is still to answer in it, in its order. It can be empty, and the"
            " document stays open until somebody closes it"
        )
    )


class WorkItemSchema(WorkSchema):
    """A work item as it stands now."""

    documents: list[WorkDocumentSchema] = Field(
        description=(
            "The open documents that it handed in, in the order it did. The last run on a"
            " conversation has those of the runs before it too"
        )
    )
