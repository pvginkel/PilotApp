"""`pilot-projects`' data tools (F150.16 to F150.23), each one REST call to a
route under `/api/`, behind the sign-in gate, under the service user's token and
never the caller's bearer (F150.13), on the invented scenario, their answers,
baselines and addresses and their refusals' texts pinned (F122.6). Here
`read_view` and `describe_data`, and the data tools' answers as they reach the
session."""

import json
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app.dashboard.cap import BUDGET
from app.models import Project, User
from app.models.reference import TransitionKind
from app.services.container import ServiceContainer
from pilot_mcp.server import PROJECTS_PATH
from tests.pilot_mcp.tools.support import (
    AS_OF,
    Supper,
    _ask,
    _make,
    _near,
    _passed_on,
    _query,
    _refusal,
    _token,
)
from tests.support.pilot_mcp import (
    INSIDE_WORDS,
    PROJECTS_HEADERS,
    ApiRoutes,
    RecordedCredential,
    error_text,
    mcp_session,
    texts,
)

pytestmark = pytest.mark.usefixtures("store")


@pytest.mark.anyio
class TestReadView:
    """`read_view` (F150.20), on the invented scenario: what a view shows, in
    words, from its state, whatever its presentation."""

    async def test_a_view_is_told_through_one_call_to_its_route(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        container: ServiceContainer,
        person: User,
        supper: Supper,
    ) -> None:
        container.project_service().transition_as(
            person, supper.club.id, TransitionKind.FINISHED
        )
        recipes = _token("project", supper.recipes.id)

        result = await _ask(projects_app, "read_view", {"state": "t=all&by=project"})

        assert not result.isError, result
        assert result.structuredContent == {
            "address": "#dash/t=all&by=project&m=cost.sum&col=none",
            "as_of": AS_OF,
            "shown": "Cost (sum) by Project, in rows, all time",
            "presentation": "rows",
            "scope": [],
            "window": None,
            "by": {"key": "project", "label": "Project", "group": "part"},
            "order": "By Cost (sum), the largest first",
            "measures": [
                {
                    "key": "cost.sum",
                    "name": "Cost (sum)",
                    "unit": "US dollars",
                    "definition": (
                        "A Call's tokens of each kind at the Price in force when"
                        " it ran, in US dollars; an estimate's is its Turn's own"
                        " reported cost. Sum over the calls: the items' figures"
                        " added up."
                    ),
                    "total": 2.4,
                    "baseline": {
                        "median": 0.6503,
                        "first": 0.6503,
                        "third": 0.6503,
                        "count": 1,
                        "over": "1 ended project",
                    },
                    "refused": None,
                    "stand_in": None,
                    "band": None,
                }
            ],
            "rows": [
                _project_row(
                    recipes, "Recipe box", 1, 1.301, 2.0, supper.recipes, "errand"
                ),
                _project_row(
                    _token("project", supper.club.id),
                    "Supper club",
                    2,
                    0.6503,
                    1.0,
                    supper.club,
                ),
                _project_row(
                    _token("project", supper.rides.id),
                    "Bike log: the first rides",
                    3,
                    0.449,
                    0.69,
                    supper.rides,
                ),
            ],
            "total_rows": 3,
            "color": None,
            "markers": None,
            "notes": [
                "m=cost.sum: its median is over 1 ended project, fewer than 5 peers."
            ],
            "cut": [],
        }
        assert _query(gated_routes)[0] == "/api/projects/dashboard/words"
        assert _query(gated_routes)[1] == [
            ("state", "t=all&by=project"),
            ("rows", "10"),
        ]
        _passed_on(gated_routes, result)

    async def test_the_things_asked_for_are_told_whatever_their_rank(
        self, projects_app: Starlette, gated_routes: ApiRoutes, supper: Supper
    ) -> None:
        clubs = _token("psession", supper.clubs.id)

        result = await _ask(
            projects_app,
            "read_view",
            {"state": "t=all&by=psession", "things": [clubs], "rows": 0},
        )

        assert not result.isError, result
        view = result.structuredContent
        assert [(row["token"], row["values"]) for row in view["rows"]] == [
            (clubs, [0.6503])
        ]
        assert view["measures"][0]["baseline"] == {
            "median": 0.6503,
            "first": 0.6503,
            "third": 0.6503,
            "count": 3,
            "over": "3 ended Pilot sessions",
        }
        assert _query(gated_routes) == (
            "/api/projects/dashboard/words",
            [("state", "t=all&by=psession"), ("rows", "0"), ("things", clubs)],
        )
        _passed_on(gated_routes, result)

    async def test_a_row_of_calls_names_its_conversation_and_opens_the_reader(
        self, projects_app: Starlette, supper: Supper
    ) -> None:
        """F150.16: and no text of it."""
        state = f"t=all&by=call&c=psession:{supper.halving.id}"

        result = await _ask(projects_app, "read_view", {"state": state, "rows": 1})

        assert not result.isError, result
        [row] = result.structuredContent["rows"]
        call = row["token"].removeprefix("call:")
        assert (row["label"], row["values"], row["conversation"]) == (
            "Call 5",
            [0.2482],
            {
                "token": f"conversation:{supper.thread.id}",
                "label": "Halve the stew · Scale the recipes",
            },
        )
        assert row["drill"] == (
            f"#dash/t=all&by=call&m=cost.sum&c=psession:{supper.halving.id}&col=none"
            f"&d=items&sel={call}&it=conversation,{supper.thread.id}&call={call}"
        )

    @pytest.mark.parametrize(
        ("state", "presentation"),
        [
            ("t=all&by=psession&p=lanes", "lanes"),
            ("t=all&by=leg&p=order", "order"),
            ("t=c,2026-11-12,2026-11-12&p=time", "time"),
            ("t=all&by=project&p=table", "table"),
        ],
    )
    async def test_every_presentation_is_read_through_the_same_route(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        supper: Supper,
        state: str,
        presentation: str,
    ) -> None:
        result = await _ask(projects_app, "read_view", {"state": state})

        assert not result.isError, result
        assert result.structuredContent["presentation"] == presentation
        assert _query(gated_routes) == (
            "/api/projects/dashboard/words",
            [("state", state), ("rows", "10")],
        )
        _passed_on(gated_routes, result)

    async def test_a_state_with_faults_is_refused_with_every_fault_at_once(
        self, projects_app: Starlette, gated_routes: ApiRoutes, supper: Supper
    ) -> None:
        """F150.22: each with its part as written, what is wrong, what is
        allowed there and what was probably meant, and an example of each
        kind of part refused."""
        result = await _ask(
            projects_app, "read_view", {"state": "t=all&by=phases&m=cost.medain"}
        )

        assert error_text(result) == (
            "Error executing tool read_view: Cannot read the view because its"
            " state has 2 faults.\n"
            '- by=phases: "phases" is no dimension. By takes a part or an'
            ' attribute; describe_data("dimensions") lists them.\n'
            '- m=cost.medain: "medain" is no aggregate. Did you mean "median" or'
            ' "mean"? cost takes sum, median, mean, max and p90, and calls.count'
            " counts its fact's items.\n"
            "A By reads by=<dimension>, as in by=project.\n"
            "A measure reads m=<figure>.<aggregate>[.<grain>][(<filter>;…)],"
            " m=r:<ratio> or m=r:<name>:<measure>/<measure>, as in"
            " m=cost.median.conversation or m=cost.sum(miss=1)."
        )
        assert error_text(result) == _refusal(gated_routes, "read_view")

    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"state": ""},
            {"state": "t=all", "rows": -1},
            {"state": "t=all", "things": "x"},
        ],
        ids=["no-state", "an-empty-state", "rows-below-none", "things-not-a-list"],
    )
    async def test_arguments_the_route_would_refuse_are_refused_without_calling_it(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "read_view", arguments)

        assert result.isError
        assert gated_routes.calls == []
        assert credential.minted == []


def _project_row(
    token: str,
    label: str,
    rank: int,
    cost: float,
    times: float,
    project: Project,
    opens: str = "psession",
) -> dict[str, Any]:
    """A project's row: `opens` the By its drill moves to, the widest kind of
    work where the project holds a unit of it."""
    return {
        "token": token,
        "label": label,
        "at": None,
        "rank": rank,
        "focus": False,
        "marked": False,
        "values": [cost],
        "times": [times],
        "drill": f"#dash/t=all&by={opens}&m=cost.sum&dr={token}@project&col=none",
        "open": f"/projects/{project.slug or f'draft-{project.number}'}",
        "conversation": None,
        "starts_at": None,
        "ends_at": None,
    }


PARTS = {
    "dimensions": ("dimensions", "markers"),
    "measures": ("figures", "aggregates", "grains", "ratios"),
    "values": ("dimension", "address", "values", "total"),
    "time": ("ranges", "quota_weeks", "zone"),
    "views": ("saved_views", "quick_filters"),
}


"""Each part, and the fields of the answer it sets."""


@pytest.mark.anyio
class TestDescribeData:
    """`describe_data` (F150.21), on the invented scenario: the master data a
    view's state is written from, one part at a call."""

    @pytest.mark.parametrize("part", sorted(PARTS))
    async def test_each_part_is_read_through_one_call_to_its_route(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        supper: Supper,
        part: str,
    ) -> None:
        arguments = {"part": part} | (
            {"dimension": "segment_kind"} if part == "values" else {}
        )

        result = await _ask(projects_app, "describe_data", arguments)

        assert not result.isError, result
        data = result.structuredContent
        assert data["part"] == part
        assert data["as_of"] == AS_OF
        assert [
            field
            for fields in PARTS.values()
            for field in fields
            if data[field] is not None
        ] == list(PARTS[part])
        assert _query(gated_routes) == (
            "/api/projects/dashboard/master-data",
            list(arguments.items()),
        )
        _passed_on(gated_routes, result)

    async def test_keys_narrow_a_part_and_a_key_that_names_nothing_is_noted(
        self, projects_app: Starlette, gated_routes: ApiRoutes, supper: Supper
    ) -> None:
        result = await _ask(
            projects_app,
            "describe_data",
            {"part": "dimensions", "keys": ["project", "errand", "projects"]},
        )

        assert not result.isError, result
        data = result.structuredContent
        assert (data["dimensions"], data["markers"], data["notes"]) == (
            [
                {
                    "key": "project",
                    "label": "Project",
                    "group": "part",
                    "definition": (
                        "The project a Session of Pilot's worked, or the adopted"
                        " one a thread is of"
                    ),
                    "focus": True,
                    "closed": False,
                    "base": None,
                    "unit": None,
                },
                {
                    "key": "errand",
                    "label": "Errand",
                    "group": "part",
                    "definition": "The widest kind of work.",
                    "focus": True,
                    "closed": False,
                    "base": None,
                    "unit": None,
                },
            ],
            [],
            [
                "keys=projects: no dimension or kind of marker has that key. Did"
                ' you mean "project"?'
            ],
        )
        assert _query(gated_routes) == (
            "/api/projects/dashboard/master-data",
            [
                ("part", "dimensions"),
                ("keys", "project"),
                ("keys", "errand"),
                ("keys", "projects"),
            ],
        )
        _passed_on(gated_routes, result)

    async def test_the_values_are_one_dimensions_in_a_views_scope_searched_by_words(
        self, projects_app: Starlette, gated_routes: ApiRoutes, supper: Supper
    ) -> None:
        state = f"t=all&c=project:{supper.club.id}"

        result = await _ask(
            projects_app,
            "describe_data",
            {
                "part": "values",
                "dimension": "segment_kind",
                "state": state,
                "words": "sim",
            },
        )

        assert not result.isError, result
        data = result.structuredContent
        assert {key: data[key] for key in PARTS["values"]} == {
            "dimension": {
                "key": "segment_kind",
                "label": "Segment kind",
                "group": "attribute",
            },
            "address": (
                f"#dash/t=all&by=project&m=cost.sum&c=project:{supper.club.id}&col=none"
            ),
            "values": [
                {
                    "token": "segment_kind:simmer",
                    "label": "Simmer",
                    "count": 2,
                    "cost": 0.2583,
                    "definition": "Running a command.",
                }
            ],
            "total": 1,
        }
        assert _query(gated_routes) == (
            "/api/projects/dashboard/master-data",
            [
                ("part", "values"),
                ("dimension", "segment_kind"),
                ("state", state),
                ("words", "sim"),
            ],
        )
        _passed_on(gated_routes, result)

    @pytest.mark.parametrize(
        ("arguments", "refusal"),
        [
            (
                {"part": "values"},
                "Cannot list values because no dimension is named:"
                ' describe_data("values", dimension="model") lists the models, and'
                ' describe_data("dimensions") lists the dimensions.',
            ),
            (
                {"part": "values", "dimension": "modle"},
                'Cannot list the values of "modle" because it is no dimension. Did'
                ' you mean "model"? describe_data("dimensions") lists them.',
            ),
            (
                {"part": "time", "dimension": "model"},
                "Cannot describe the time because dimension narrows the values"
                ' alone, as in describe_data("values", dimension="model",'
                ' words="opus").',
            ),
            (
                {"part": "values", "dimension": "model", "state": "t=al"},
                "Cannot read the view because its state has 1 fault.\n"
                '- t=al: "al" is no time range. Did you mean "all"? A range is'
                " today, d2, d7, qw, lqw, l2, l4, l8 or all.\n"
                "A time reads t=<range>, t=wk,<week's key>,… or t=c,<from>,<to>,"
                " as in t=qw or t=c,2026-11-01,2026-11-07.",
            ),
        ],
        ids=[
            "values-of-no-dimension",
            "a-dimension-there-is-not",
            "a-dimension-on-another-part",
            "a-state-with-a-fault",
        ],
    )
    async def test_a_refusal_is_its_routes_reason_whole(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        supper: Supper,
        arguments: dict[str, Any],
        refusal: str,
    ) -> None:
        result = await _ask(projects_app, "describe_data", arguments)

        assert error_text(result) == f"Error executing tool describe_data: {refusal}"
        assert error_text(result) == _refusal(gated_routes, "describe_data")

    @pytest.mark.parametrize(
        "arguments",
        [
            {},
            {"part": "people"},
            {"part": "values", "dimension": ""},
            {"part": "values", "dimension": "model", "words": ""},
        ],
        ids=["no-part", "a-part-there-is-not", "an-empty-dimension", "empty-words"],
    )
    async def test_arguments_the_route_would_refuse_are_refused_without_calling_it(
        self,
        projects_app: Starlette,
        gated_routes: ApiRoutes,
        credential: RecordedCredential,
        arguments: dict[str, Any],
    ) -> None:
        result = await _ask(projects_app, "describe_data", arguments)

        assert result.isError
        assert gated_routes.calls == []
        assert credential.minted == []


@pytest.mark.anyio
async def test_the_data_tools_answers_and_refusals_keep_the_outsides_words(
    projects_app: Starlette,
    container: ServiceContainer,
    session: DbSession,
    supper: Supper,
) -> None:
    """F150.3: the engine's texts a data tool passes on name nothing of
    Pilot's inside, the catalogue's definitions, the notes and the refusals
    among them."""
    quiet = _make(container, name="Quiet corner")
    session.commit()
    things = [
        _token("project", supper.recipes.id),
        _token("psession", supper.halving.id),
        _token("errand", supper.errand.id),
        _token("leg", supper.stew.id),
    ]
    calls = [
        *(
            ("find_work", {"words": words})
            for words in ("Halve", "Work", "Recipe box", "nothing of the kind")
        ),
        *(("read_work", {"thing": thing}) for thing in things),
        *(
            ("read_view", {"state": state})
            for state in (
                "t=all&by=project&p=table&m=cost.sum&m=r:rework_share",
                "t=all&by=psession&p=lanes",
                "t=all&by=leg&p=order&mk=model",
                "t=c,2026-11-12,2026-11-12&p=time&mk=claude_code_version",
                f"t=all&by=call&c=psession:{supper.halving.id}",
                "t=all&by=event_kind&m=events.count",
                "t=qw&by=project&c=model:claude-opus-9",
                f"f=project:{quiet.id}",
            )
        ),
        *(
            ("describe_data", {"part": part})
            for part in sorted(set(PARTS) - {"values"})
        ),
        *(
            ("describe_data", {"part": "values", "dimension": dimension})
            for dimension in ("segment_kind", "event_kind", "model", "project")
        ),
        ("find_work", {"words": "stew", "kind": "erand"}),
        ("read_work", {"thing": "erand:1"}),
        ("read_work", {"thing": _token("psession", _near(supper.halving.id))}),
        ("read_view", {"state": "t=al&by=phases&m=cost.medain&c=modle:x&f=cours:1"}),
        ("describe_data", {"part": "values"}),
        ("describe_data", {"part": "values", "dimension": "modle"}),
        ("describe_data", {"part": "time", "words": "opus"}),
    ]

    said: list[str] = []
    async with mcp_session(projects_app, PROJECTS_HEADERS, PROJECTS_PATH) as (
        session,
        _,
    ):
        for tool, arguments in calls:
            result = await session.call_tool(tool, arguments)
            said += (
                [error_text(result)]
                if result.isError
                else texts(result.structuredContent)
            )

    assert [text for text in said if INSIDE_WORDS.search(text)] == []
    assert len(said) > 1000


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("find_work", {"words": "Halve the stew"}),
        ("read_work", {"thing": "project:{recipes}"}),
        (
            "read_view",
            {
                "state": "t=all&by=call&m=cost.sum&m=calls.count&m=misses.sum",
                "rows": 500,
            },
        ),
        ("describe_data", {"part": "measures"}),
    ],
    ids=["find_work", "read_work", "read_view", "describe_data"],
)
async def test_a_data_tools_answer_reaches_the_session_as_its_route_counted_it(
    projects_app: Starlette,
    gated_routes: ApiRoutes,
    supper: Supper,
    tool: str,
    arguments: dict[str, Any],
) -> None:
    """F150.17: the text a session reads is as many bytes as the route sent,
    which are those its cap counted, 16 KB at most."""
    arguments = {
        name: value.format(recipes=supper.recipes.id)
        if isinstance(value, str)
        else value
        for name, value in arguments.items()
    }

    result = await _ask(projects_app, tool, arguments)

    assert not result.isError, result
    [(_, answer)] = gated_routes.calls
    [text] = result.content
    assert len(text.text.encode()) == len(answer.content) <= BUDGET
    assert json.loads(text.text) == result.structuredContent
