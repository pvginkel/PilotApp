"""The tool that says how a work item stands now, and what other answers say of one in the
same words."""

import uuid
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pilot_projects_client.work import WorkSchema, WorkWhySchema
from pydantic import BaseModel, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.shared import Sparing, in_utc

SINCE = "Since when it is in that state, in UTC"


class Eta(BaseModel):
    """The time a work item still takes, as its badge in Pilot's app shows it."""

    line: str = Field(
        description=(
            "The badge in words: the time left, or that the step runs longer"
            " than such work usually takes, or that its run marks it as in"
            " trouble, after the time left where the badge keeps it"
        )
    )
    kind: str | None = Field(
        description=(
            "The kind of the running step, as its run published it, the first of"
            " several; none where it has none"
        )
    )


def eta_of(work: WorkSchema) -> Eta | None:
    """The time that work still takes, in the words of its badge."""
    left = work.time_left
    if left is None:
        return None
    said = []
    if left.minutes is not None:
        hours, minutes = divmod(left.minutes, 60)
        said.append(f"{hours} h left" if hours else f"{minutes} min left")
    if left.longer_than_usual is not None:
        said.append(
            "Its run marks this step as in trouble: it may be stuck."
            if left.marked
            else "It runs longer than such work usually takes: it may be stuck."
        )
    return Eta(line=". ".join(said), kind=left.kind)


class Why(Sparing):
    """Why a work item stands as it does; a field with nothing to say is left out."""

    code: str = Field(
        description=(
            "While it is `queued`: `slot`, as many work items run as may at once;"
            " `queue`, another job of its project goes first; or `conversation`,"
            " another run on its conversation has to end first. While it is"
            " `held`: `paused`, its project is; `week_halt` or `five_hour_halt`,"
            " Pilot's own halt near a usage limit; `usage_limit`, a limit that"
            " cut its run off; `store_update`, an update of Pilot;"
            " `controller_unreachable`, KubeCoder does not answer; or"
            " `waiting_for_pilot`, nothing else keeps it. Once it is `stopped`:"
            " `stopped_by_person`; `stopped_by_pilot`;"
            " `interrupted_outside_pilot`, by nobody Pilot knows of; what became"
            " of its environment, `environment_stopped`, `environment_deleting`,"
            " `environment_gone` or `environment_error`; or `week_halt`,"
            " `five_hour_halt`, `usage_limit` or `store_update`. Once it"
            " `failed`: `error`. Once it is `done`: `turn_ended`, its run is"
            " over; `cancelled`, it was closed for good or another job took its"
            " place; `finished`, with its project; or `withdrawn`, before it"
            " began"
        )
    )
    running: int | None = Field(
        default=None, description="How many work items run, beside `slot`"
    )
    by: str | None = Field(
        default=None,
        description=(
            "The handle of who stopped or closed it, where somebody did;"
            " Pilot's is `agent`"
        ),
    )
    error: str | None = Field(
        default=None, description="What it failed on, in its run's own words"
    )


def why_of(why: WorkWhySchema | None) -> Why | None:
    if why is None:
        return None
    return Why(code=why.code, running=why.running, by=why.by, error=why.error)


class WorkProject(BaseModel):
    """The project a work item is of."""

    id: uuid.UUID = Field(description="Its id, which the other tools take as `project`")
    name: str | None = Field(description="Its name; none while a draft has no title")


class HeldUntil(BaseModel):
    """The time that held work waits for."""

    at: str = Field(description="When, in UTC")
    kind: str = Field(
        description=(
            "What is then: `reset`, the usage limit's, as its run named it, or"
            " `retry`, Pilot's next try, where its run named none"
        )
    )


class WorkStep(Sparing):
    """A step of a work item's run, as the run published it."""

    label: str = Field(description="Its words")
    state: str = Field(description="`pending`, `active` or `done`")
    why: str | None = Field(
        default=None, description="The run's line on it; left out where it gave none"
    )


class OpenAsk(Sparing):
    """An ask of a document that is still to answer."""

    kind: str = Field(description="`decision`, `question` or `action`")
    title: str = Field(description="Its title")
    url: str = Field(description="Its place in the document, in Pilot's app")
    holder: str = Field(
        description=(
            "Who has it: `person`, the one `person` names; `member`, any member"
            " of the project; or `pilot`"
        )
    )
    person: str | None = Field(
        default=None, description="The handle of the person who has it"
    )
    since: str | None = Field(
        default=None,
        description="When it came to them, in UTC; left out while Pilot has it",
    )


class OpenDocument(Sparing):
    """An open document that a work item's run handed in."""

    title: str = Field(description="Its title")
    url: str = Field(
        description="Its page in Pilot's app, by which `read_file` reads its text"
    )
    person: str | None = Field(
        default=None,
        description=(
            "The handle of the person it is for; left out where any member is"
        ),
    )
    with_pilot: bool = Field(
        default=False,
        description=(
            "True while Pilot has it, and no person has to do anything with it;"
            " left out otherwise"
        ),
    )
    asks: list[OpenAsk] = Field(
        description=(
            "What is still to answer in it, in its order; empty where nothing is"
            " and it only waits to be closed"
        )
    )


class WorkItem(Sparing):
    """A work item as it stands now; a field with nothing to say is left out."""

    seq: int = Field(description="Its number among the project's items")
    title: str = Field(description="Its title")
    project: WorkProject
    environment: str | None = Field(
        default=None,
        description=(
            "The name of the environment it runs in; left out while it has none"
        ),
    )
    state: Literal[
        "queued",
        "held",
        "running",
        "waiting_on_person",
        "stopped",
        "failed",
        "done",
    ] = Field(
        description=(
            "`queued`, its start waits for its turn; `held`, something else keeps"
            " its start, or its run was cut off halfway and Pilot has still to"
            " carry it on; `running`; `waiting_on_person`, its run is over and a"
            " document of it is a person's to answer or to close; `stopped`;"
            " `failed`; or `done`"
        )
    )
    since: str = Field(description=SINCE)
    why: Why | None = Field(
        default=None,
        description=(
            "Why; always there for one that is held, was stopped or failed, and"
            " left out for one that runs or waits on a person"
        ),
    )
    until: HeldUntil | None = Field(
        default=None,
        description=(
            "Until when it is held, where it waits by the clock, `usage_limit`"
            " its reason; left out otherwise"
        ),
    )
    carried_on: bool = Field(
        default=False,
        description=(
            "True where its run was cut off and Pilot carries it on by itself, so"
            " that nobody has to; left out otherwise"
        ),
    )
    steps: list[WorkStep] = Field(
        description=(
            "What its run goes through, in order, as it published them; empty"
            " where it published none"
        )
    )
    eta: Eta | None = Field(
        default=None,
        description=(
            "The time it still takes, as its badge in Pilot's app shows it; left"
            " out where the app shows none, as no tool estimates"
        ),
    )
    documents: list[OpenDocument] = Field(
        description="The open documents its run handed in, in the order it did"
    )
    url: str = Field(description="Its page in Pilot's app")


def register_work(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def get_work_item(
        ctx: ToolCall,
        link: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "Its link, given alone: the `open` that `find_work` and"
                    " `analyze_work` hand back for it, which is a path, or a link"
                    " of Pilot's to it, `https://<stage>/projects/<folder>/items/…`."
                    " Either is taken in full or as its path. Omit to name it by"
                    " `project` and `number`."
                ),
            ),
        ] = None,
        project: Annotated[
            str | None,
            Field(
                min_length=1,
                description=(
                    "Its project, given with `number`: the project's id, its folder"
                    " or a link to it or to any thing of it, as every other tool"
                    " takes a project"
                ),
            ),
        ] = None,
        number: Annotated[
            int | None,
            Field(
                ge=1,
                description=(
                    "Its number among the project's items, given with `project`:"
                    " the `seq` that `get_project` gives work and `list_items` an"
                    " item whose `kind` is `work`"
                ),
            ),
        ] = None,
    ) -> WorkItem:
        """Read how one work item of a project Pilot manages stands now, by its
        `link` alone, or by its `project` and its `number` there. Use it to
        learn whether work still runs, what keeps it and what it waits for;
        what the work cost and why it was slow is `analyze_work`'s. A field
        with nothing to say is left out, and every time is in UTC.

        `state` is `queued` while its start waits for its turn, `held` while
        something else keeps it, `running`, `waiting_on_person` once its run is
        over and a document of it is a person's to answer or to close,
        `stopped`, `failed` or `done`, and `since` is when it came to be so.
        `why` gives the reason as a `code`. While it is queued that is `slot`,
        as many work items run as may at once, `queue`, another job of its
        project goes first, or `conversation`, another run on its conversation
        has to end; while it is held, `paused`, `week_halt`, `usage_limit` or
        the like, with `until` where it waits for a time. For one that was
        stopped it is who or what did it, such as `stopped_by_person`, with the
        person as `by`, and for one that failed `error`, with the words it
        failed on. `carried_on` is true where a usage limit or a pause cut its
        run off and Pilot carries it on by itself: nobody has to start it
        again.

        `steps` are its run's, each with its `label`, its `state` and the run's
        line on it, `why`, and `eta` is the time it still takes, as Pilot's app
        shows it. `documents` are the open ones its run handed in, each with
        the asks still to answer in it: an ask's `kind`, its `title`, who has
        it, `holder` and `person`, and since when.

        A link that names no work item is refused, saying what it names, and so
        are a project and a number that nothing has."""
        work = await apps.answer(
            ctx,
            lambda call: apps.projects.work_item(
                call, link=link, project=project, number=number
            ),
        )
        return WorkItem(
            seq=work.number,
            title=work.title,
            project=WorkProject(id=work.project.id, name=work.project.name),
            environment=work.environment and work.environment.name,
            state=work.state,
            since=in_utc(work.since),
            why=why_of(work.why),
            until=work.until
            and HeldUntil(at=in_utc(work.until.at), kind=work.until.kind),
            carried_on=work.carried_on,
            steps=[
                WorkStep(label=step.label, state=step.state, why=step.why)
                for step in work.steps
            ],
            eta=eta_of(work),
            documents=[
                OpenDocument(
                    title=document.title,
                    url=document.link,
                    person=document.person,
                    with_pilot=document.pilots,
                    asks=[
                        OpenAsk(
                            kind=ask.kind,
                            title=ask.title,
                            url=ask.link,
                            holder=ask.holder,
                            person=ask.person,
                            since=ask.since and in_utc(ask.since),
                        )
                        for ask in document.asks
                    ],
                )
                for document in work.documents
            ],
            url=work.link,
        )
