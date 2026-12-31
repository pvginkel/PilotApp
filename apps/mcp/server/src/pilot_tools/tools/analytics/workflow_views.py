"""The tool that loads the workflow's own views and ratios into the dashboard."""

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

from pilot_tools.calls import Apps, ToolCall
from pilot_tools.tools.analytics.shared import ask_dashboard

_MOST = 200
"""How many views one load may have, and how many ratios."""

_KEY = r"^[a-z][a-z0-9_]*$"
_ONE_LINE = r"^[^\r\n]*\S[^\r\n]*$"

_NOTE = "A line shown with it, at most 200 characters; omit for none"


class WorkflowView(BaseModel):
    """A view of the workflow's file."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(
        pattern=_KEY,
        max_length=60,
        description=(
            "The key your file names it by: lower-case letters, digits and"
            " underscores, a letter first, at most 60 characters. Each load"
            " matches it to its view by it, so that a view renamed keeps its"
            " stars"
        ),
    )
    name: str = Field(
        pattern=_ONE_LINE,
        max_length=80,
        description=(
            "Its name in the dashboard's list of views, one line of at most 80"
            " characters, which no other view of the workflow's or of Pilot's"
            " own has"
        ),
    )
    state: str = Field(
        min_length=1,
        description=(
            "The view, as the dashboard's address writes it after `#dash/`"
            " (e.g. `t=qw&by=project&m=cost.sum`); it may name a ratio of the"
            " same call by `r:<key>`"
        ),
    )
    note: str | None = Field(
        default=None,
        pattern=r"\S",
        max_length=200,
        description=_NOTE,
    )


class WorkflowRatio(BaseModel):
    """A ratio of the workflow's file."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(
        pattern=_KEY,
        max_length=60,
        description=(
            "The key your file names it by, which a view's state names it by"
            " after `r:`: lower-case letters, digits and underscores, a letter"
            " first, at most 60 characters; neither the key of a ratio built"
            " into the dashboard nor one that begins `person_`"
        ),
    )
    name: str = Field(
        pattern=_ONE_LINE,
        max_length=60,
        description=(
            "Its name in the dashboard's list of ratios, one line of at most 60"
            " characters, which no other ratio of the workflow's has"
        ),
    )
    numerator: str = Field(
        min_length=1,
        description=(
            "The measure above the line, as a view's state writes it after"
            " `m=` (e.g. `cost.sum`)"
        ),
    )
    denominator: str = Field(
        min_length=1,
        description=(
            "The measure below the line, as a view's state writes it after"
            " `m=` (e.g. `calls.count`)"
        ),
    )
    note: str | None = Field(
        default=None,
        pattern=r"\S",
        max_length=200,
        description=_NOTE,
    )


class LoadCounts(BaseModel):
    """What a load did to the workflow's views, or to its ratios."""

    added: int = Field(description="How many it added")
    changed: int = Field(description="How many it changed in place")
    removed: int = Field(description="How many it removed")


class LoadedWorkflow(BaseModel):
    """What a load of the workflow's views and ratios did."""

    views: LoadCounts
    ratios: LoadCounts
    notes: list[str] = Field(
        description=(
            "One for each part of a view's state left out, after the view it"
            " is in: a quick filter or a ratio it names by a key that is gone"
        )
    )


def register_workflow_views(server: FastMCP, apps: Apps) -> None:
    @server.tool()
    async def load_workflow_views(
        ctx: ToolCall,
        views: Annotated[
            list[WorkflowView],
            Field(
                max_length=_MOST,
                description=(
                    "Every view of the workflow's file, each key once, at most"
                    " 200; an empty list removes every view of the workflow's"
                ),
            ),
        ],
        ratios: Annotated[
            list[WorkflowRatio],
            Field(
                max_length=_MOST,
                description=(
                    "Every ratio of the workflow's file, each key once, at most"
                    " 200; an empty list removes every ratio of the workflow's"
                ),
            ),
        ],
    ) -> LoadedWorkflow:
        """Load the workflow's views and ratios into the dashboard of what
        the projects Pilot manages cost, from the entries of the workflow's
        file, each under its key: after the call the workflow's views and
        ratios on the dashboard are those entries. A view or a ratio whose
        key the call holds is changed in place, a view keeping the stars
        people gave it; one whose key is new is added; one whose key the call
        no longer holds is removed, a view's stars with it. A view's `state`
        is the view as the dashboard's address writes it after `#dash/`, and
        may name a ratio of the same call by `r:<key>`; a ratio's `numerator`
        and `denominator` are measures as a view's state writes them after
        `m=`. Each is kept as the dashboard writes it. Every entry is checked
        before any is written, and a call with a fault anywhere is refused
        whole, every fault named with its entry, and changes nothing: a state
        or a measure the dashboard cannot read, a key or a name given twice,
        a view under the name of one of Pilot's own views, and a ratio under
        the key of one built into the dashboard or a key that begins
        `person_`, which a person's ratios take. Answers `{views, ratios,
        notes}`: how many views and how many ratios it added, changed and
        removed, and a note for each part of a view's state left out, a quick
        filter or a ratio it names that is gone."""
        body = {
            "views": [view.model_dump(exclude_none=True) for view in views],
            "ratios": [ratio.model_dump(exclude_none=True) for ratio in ratios],
        }
        return await ask_dashboard(
            apps, ctx, "PUT", "workflow", LoadedWorkflow, body=body
        )
