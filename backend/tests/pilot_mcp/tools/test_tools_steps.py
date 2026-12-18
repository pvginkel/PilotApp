"""`pilot-work`'s tools (F85, ruling D1, F85.3, F85.4, F85.5) driven through a
real MCP client to the API's routes: each one REST call under the caller's
bearer as it came, its answer the route's, and the route's refusal the tool's
error, its reason whole. Here `seed_step_timings`, `register_debrief`,
`set_progress_step` and the tool-use id."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.applications import Starlette

from app import models
from app.models import DebriefEntry, Environment, Turn, Work
from app.models.reference import TurnCause
from app.services.controller_client import ControllerClient
from app.services.session_record_service import read_records
from pilot_mcp.tools import TOOL_USE_ID_META
from tests.pilot_mcp.tools.support import _PUBLISHED, _WHY, PATH, _file, _refusal
from tests.support.debriefs import FIGURES
from tests.support.environments import reported_environment
from tests.support.fake_controller import ServedFakeController
from tests.support.pilot_mcp import (
    API_URL,
    BEARER,
    ApiRoutes,
    call,
    error_text,
    mcp_session,
)

pytestmark = pytest.mark.usefixtures("store")


_PAST = {
    "key": "021/P1.code",
    "kind": "code-writer",
    "ended_at": "2026-10-03T16:05:00+02:00",
    "duration": 2400,
}


"""A finished step of a past run, invented."""


def _in_a_repo(session: DbSession, worker: models.Session) -> None:
    session.get_one(Work, worker.id).repo = "example/Example"
    session.commit()


@pytest.mark.anyio
class TestSeedStepTimings:
    async def test_the_timings_are_written_through_their_route_naming_no_call(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        """F156.3: each sent as given, its end with the offset it came with,
        a listing not given not sent; the call records no effect, so its
        tool-use id goes nowhere."""
        _in_a_repo(session, worker)
        timings = [
            {**_PAST, "listed_ahead": True},
            {**_PAST, "key": "021/P1.review", "kind": "review", "duration": 0},
        ]

        result = await call(
            mcp_app,
            "seed_step_timings",
            {"timings": timings},
            meta={TOOL_USE_ID_META: "toolu_01ABC"},
        )

        assert not result.isError
        [(request, answer)] = routes.calls
        assert (request.method, str(request.url)) == (
            "POST",
            f"{API_URL}/tools/pilot-work/step-timings",
        )
        assert request.headers["authorization"] == BEARER["Authorization"]
        assert "tool-use-id" not in request.headers
        assert json.loads(request.content) == {"timings": timings}
        assert answer.status_code == 200
        assert result.structuredContent == answer.json() == {"timings": 2}
        assert [
            (
                timing.key,
                timing.repo,
                timing.work_id,
                timing.kind_code,
                timing.ended_at,
                timing.duration,
                timing.listed_ahead,
                timing.marked,
                timing.code,
            )
            for timing in session.scalars(
                select(models.StepTiming).order_by(models.StepTiming.key)
            )
        ] == [
            (
                "021/P1.code",
                "example/Example",
                worker.id,
                "code-writer",
                datetime(2026, 10, 3, 14, 5, tzinfo=UTC),
                2400,
                True,
                None,
                None,
            ),
            (
                "021/P1.review",
                "example/Example",
                worker.id,
                "review",
                datetime(2026, 10, 3, 14, 5, tzinfo=UTC),
                0,
                None,
                None,
                None,
            ),
        ]

    async def test_a_key_published_again_replaces_its_timing(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        _in_a_repo(session, worker)
        again = {**_PAST, "kind": "review", "duration": 60}

        async with mcp_session(mcp_app) as (mcp, _):
            first = await mcp.call_tool("seed_step_timings", {"timings": [_PAST]})
            second = await mcp.call_tool("seed_step_timings", {"timings": [again]})

        assert not first.isError and not second.isError
        assert second.structuredContent == {"timings": 1}
        assert [
            (timing.key, timing.kind_code, timing.duration)
            for timing in session.scalars(select(models.StepTiming))
        ] == [("021/P1.code", "review", 60)]

    async def test_a_work_item_placed_in_no_repo_is_the_routes_refusal_its_reason_whole(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        # Not the store's: the record's store has its repository.
        worker.environment_id = reported_environment(session, started=False).id
        session.flush()

        result = await call(mcp_app, "seed_step_timings", {"timings": [_PAST]})

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == _refusal(routes, "seed_step_timings")
        assert error_text(result) == (
            f"Error executing tool seed_step_timings: Cannot seed the step timings"
            f" of work item {worker.id} because it is placed in no repo, neither"
            " its own nor its environment's, and a key is unique within a repo"
        )
        assert session.scalars(select(models.StepTiming)).all() == []

    async def test_a_repeated_key_is_the_routes_refusal(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        _in_a_repo(session, worker)

        result = await call(mcp_app, "seed_step_timings", {"timings": [_PAST, _PAST]})

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == _refusal(routes, "seed_step_timings")
        assert error_text(result) == (
            f"Error executing tool seed_step_timings: Cannot seed the step timings"
            f" of work item {worker.id} because key 021/P1.code is repeated"
        )

    @pytest.mark.parametrize(
        "timings",
        [
            [],
            [{**_PAST, "key": f"k{n}"} for n in range(1001)],
            [{name: _PAST[name] for name in _PAST if name != "key"}],
            [{**_PAST, "key": ""}],
            [{**_PAST, "key": "  "}],
            [{**_PAST, "key": "k" * 201}],
            [{**_PAST, "kind": ""}],
            [{**_PAST, "kind": "  "}],
            [{**_PAST, "kind": "k" * 65}],
            [{name: _PAST[name] for name in _PAST if name != "ended_at"}],
            [{**_PAST, "ended_at": "2026-10-03T14:05:00"}],
            [{**_PAST, "ended_at": "last week"}],
            [{**_PAST, "ended_at": 1790000000}],
            [{name: _PAST[name] for name in _PAST if name != "duration"}],
            [{**_PAST, "duration": -1}],
            [{**_PAST, "duration": 90.5}],
            [{**_PAST, "duration": "90"}],
            [{**_PAST, "duration": 2**31}],
            [{**_PAST, "listed_ahead": "yes"}],
            [{**_PAST, "marked": False}],
            [{**_PAST, "code": "P1.code"}],
        ],
        ids=[
            "empty-list",
            "long-list",
            "no-key",
            "empty-key",
            "blank-key",
            "long-key",
            "empty-kind",
            "blank-kind",
            "long-kind",
            "no-end",
            "end-without-offset",
            "end-not-a-time",
            "end-a-number",
            "no-duration",
            "negative-duration",
            "duration-not-whole",
            "duration-a-text",
            "long-duration",
            "listing-a-text",
            "a-mark",
            "a-code",
        ],
    )
    async def test_timings_outside_the_limits_are_refused_without_calling_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        timings: list[dict[str, object]],
    ) -> None:
        result = await call(mcp_app, "seed_step_timings", {"timings": timings})

        assert error_text(result).startswith("Error executing tool seed_step_timings: ")
        assert routes.calls == []


_ACCOUNTS = [
    {
        "section": "P1 · The client",
        "round": 1,
        "role": "code-writer",
        "duration": 2400,
        "words": "The client came out cleanly.",
    },
    {
        "section": "P1 · The client",
        "round": 2,
        "role": "code-reviewer",
        "duration": 600,
        "why": _WHY,
    },
    {
        "section": "Completion check",
        "round": 1,
        "role": "sweep",
        "duration": 0,
        "passed": True,
    },
]


_DEBRIEF = {"debrief": "It went well, if slowly.", "entries": _ACCOUNTS}


_SUBJECT = "Slice 058 · The search page"


def _entry(**overrides: object) -> dict[str, object]:
    return {
        "section": "P1 · The client",
        "round": 1,
        "role": "code-writer",
        "duration": 60,
        **overrides,
    }


@pytest.mark.anyio
class TestRegisterDebrief:
    async def test_the_debrief_is_stored_through_its_route_naming_no_call(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        """The call records no effect, so its tool-use id goes nowhere."""
        result = await call(
            mcp_app,
            "register_debrief",
            _DEBRIEF,
            meta={TOOL_USE_ID_META: "toolu_01ABC"},
        )

        assert not result.isError
        [(request, answer)] = routes.calls
        assert (request.method, str(request.url)) == (
            "POST",
            f"{API_URL}/tools/pilot-work/debrief",
        )
        assert request.headers["authorization"] == BEARER["Authorization"]
        assert "tool-use-id" not in request.headers
        assert json.loads(request.content) == _DEBRIEF | {
            "subject": None,
            "completes": True,
            "figures": None,
        }
        assert answer.status_code == 201
        assert result.structuredContent == answer.json() == {"entries": 3}
        session.expire_all()
        assert session.get_one(Work, worker.id).debrief == _DEBRIEF["debrief"]
        assert [
            (entry.position, entry.role, entry.words, entry.passed, entry.why)
            for entry in session.scalars(
                select(DebriefEntry).order_by(DebriefEntry.position)
            )
        ] == [
            (1, "code-writer", "The client came out cleanly.", None, None),
            (2, "code-reviewer", None, None, _WHY),
            (3, "sweep", None, True, None),
        ]

    async def test_its_subject_and_whether_it_completes_it_reach_the_route(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        """DB 608: the client posts both, so the route stores what the tool
        took."""
        arguments = _DEBRIEF | {"subject": _SUBJECT, "completes": False}

        result = await call(mcp_app, "register_debrief", arguments)

        assert not result.isError
        [(request, _)] = routes.calls
        assert json.loads(request.content) == arguments | {"figures": None}
        session.expire_all()
        work = session.get_one(Work, worker.id)
        assert (work.debrief_subject, work.debrief_completes) == (_SUBJECT, False)

    async def test_the_loops_figures_reach_the_route(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        session: DbSession,
    ) -> None:
        """DB 635: the client posts its fields one by one, so one the tool
        takes and the client drops would be lost without a word."""
        result = await call(
            mcp_app, "register_debrief", _DEBRIEF | {"figures": FIGURES}
        )

        assert not result.isError
        [(request, _)] = routes.calls
        assert json.loads(request.content)["figures"] == FIGURES
        session.expire_all()
        assert session.get_one(Work, worker.id).debrief_figures == FIGURES

    async def test_its_input_schema_lists_figures(self, mcp_app: Starlette) -> None:
        """F92.15: the workflow hands its figures only to a `register_debrief`
        whose input schema lists the property."""
        async with mcp_session(mcp_app) as (mcp, _):
            tools = (await mcp.list_tools()).tools

        [tool] = [tool for tool in tools if tool.name == "register_debrief"]
        assert "figures" in tool.inputSchema["properties"]

    async def test_a_second_call_is_the_routes_refusal_its_reason_whole(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        async with mcp_session(mcp_app) as (mcp, _):
            await mcp.call_tool("register_debrief", _DEBRIEF)
            result = await mcp.call_tool("register_debrief", _DEBRIEF)

        assert routes.calls[-1][1].status_code == 409
        assert error_text(result) == _refusal(routes, "register_debrief")
        assert error_text(result) == (
            f"Error executing tool register_debrief: Cannot register the debrief"
            f" of work item {worker.id} because it has its debrief already"
        )

    @pytest.mark.parametrize(
        "arguments",
        [
            {"debrief": "", "entries": [_entry()]},
            {"debrief": "   ", "entries": [_entry()]},
            {"debrief": "\n", "entries": [_entry()]},
            {"debrief": "d" * 16_001, "entries": [_entry()]},
            {"debrief": "Fine.", "entries": []},
            {"debrief": "Fine.", "entries": [_entry()] * 501},
            {"debrief": "Fine.", "entries": [_entry(section="")]},
            {"debrief": "Fine.", "entries": [_entry(section="s" * 121)]},
            {"debrief": "Fine.", "entries": [_entry(round=0)]},
            {"debrief": "Fine.", "entries": [_entry(round="2")]},
            {"debrief": "Fine.", "entries": [_entry(role="")]},
            {"debrief": "Fine.", "entries": [_entry(role="r" * 65)]},
            {"debrief": "Fine.", "entries": [_entry(duration=-1)]},
            {"debrief": "Fine.", "entries": [_entry(words="")]},
            {"debrief": "Fine.", "entries": [_entry(words="w" * 4_001)]},
            {"debrief": "Fine.", "entries": [_entry(passed="yes")]},
            {"debrief": "Fine.", "entries": [_entry(words="Fine.", passed=True)]},
            {"debrief": "Fine.", "entries": [_entry(why="")]},
            {"debrief": "Fine.", "entries": [_entry(why="w" * 121)]},
            {"debrief": "Fine.", "entries": [_entry(verdict="good")]},
            {"debrief": "Fine.", "entries": [_entry()], "subject": ""},
            {"debrief": "Fine.", "entries": [_entry()], "subject": "  "},
            {"debrief": "Fine.", "entries": [_entry()], "subject": "s" * 121},
            {"debrief": "Fine.", "entries": [_entry()], "completes": False},
            {
                "debrief": "Fine.",
                "entries": [_entry()],
                "subject": _SUBJECT,
                "completes": "no",
            },
            {"debrief": "Fine.", "entries": [_entry()], "figures": ""},
            {"debrief": "Fine.", "entries": [_entry()], "figures": "  "},
            {"debrief": "Fine.", "entries": [_entry()], "figures": "f" * 8_001},
        ],
        ids=[
            "empty-debrief",
            "blank-debrief",
            "newline-debrief",
            "long-debrief",
            "no-entries",
            "long-entries",
            "empty-section",
            "long-section",
            "round-0",
            "round-text",
            "empty-role",
            "long-role",
            "negative-duration",
            "empty-words",
            "long-words",
            "passed-text",
            "words-and-passed",
            "empty-why",
            "long-why",
            "extra-field",
            "empty-subject",
            "blank-subject",
            "long-subject",
            "not-completing-without-subject",
            "completes-text",
            "empty-figures",
            "blank-figures",
            "long-figures",
        ],
    )
    async def test_arguments_outside_the_limits_are_refused_without_calling_the_api(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        arguments: dict[str, object],
    ) -> None:
        result = await call(mcp_app, "register_debrief", arguments)

        assert error_text(result).startswith("Error executing tool register_debrief: ")
        assert routes.calls == []

    async def test_a_call_with_faults_names_each(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        """DB 325: refused with the reason, each fault named, nothing stored."""
        arguments = {
            "debrief": "",
            "entries": [
                _entry(),
                _entry(role="r" * 65, duration=-1),
                _entry(words="Fine.", passed=True),
            ],
        }

        result = await call(mcp_app, "register_debrief", arguments)

        text = error_text(result)
        assert "4 validation errors" in text
        for fault in ("debrief", "entries.1.role", "entries.1.duration", "entries.2"):
            assert f"\n{fault}\n" in text
        assert "an entry gives at most one of words and passed" in text
        assert routes.calls == []

    async def test_completes_false_without_a_subject_says_why(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        """DB 608: refused with the reason, nothing stored."""
        result = await call(
            mcp_app, "register_debrief", _DEBRIEF | {"completes": False}
        )

        assert error_text(result) == (
            "Error executing tool register_debrief: a debrief that does not"
            " complete names its subject"
        )
        assert routes.calls == []


@pytest.mark.anyio
class TestSetProgressStep:
    async def test_the_steps_state_is_set_through_its_route(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        async with mcp_session(mcp_app) as (mcp, _):
            await mcp.call_tool("set_progress", {"steps": _PUBLISHED})
            result = await mcp.call_tool(
                "set_progress_step", {"code": "test", "state": "active"}
            )

        assert not result.isError
        request, answer = routes.calls[-1]
        assert (request.method, str(request.url)) == (
            "PATCH",
            f"{API_URL}/tools/pilot-work/progress",
        )
        assert request.headers["authorization"] == BEARER["Authorization"]
        assert json.loads(request.content) == {"code": "test", "state": "active"}
        assert result.structuredContent == answer.json()
        assert answer.json()["steps"][1] == {
            "code": "test",
            "label": "Test",
            "state": "active",
            "why": None,
        }

    async def test_a_code_not_on_the_list_is_the_routes_refusal(
        self, mcp_app: Starlette, routes: ApiRoutes, worker: models.Session
    ) -> None:
        result = await call(
            mcp_app, "set_progress_step", {"code": "docs", "state": "done"}
        )

        assert routes.calls[-1][1].status_code == 404
        assert error_text(result) == (
            "Error executing tool set_progress_step: Progress step docs was not found"
        )

    @pytest.mark.parametrize(
        "arguments",
        [{"code": "test", "state": "skipped"}, {"code": "", "state": "done"}],
        ids=["state", "empty-code"],
    )
    async def test_arguments_the_route_would_refuse_are_refused_without_calling_it(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        worker: models.Session,
        arguments: dict[str, str],
    ) -> None:
        result = await call(mcp_app, "set_progress_step", arguments)

        assert error_text(result).startswith("Error executing tool set_progress_step: ")
        assert routes.calls == []


@pytest.mark.anyio
class TestTheToolUseId:
    """Claude Code sends each call's tool-use id in its `_meta`; the tool
    passes it to its route, whose effect's record names it."""

    async def test_the_calls_tool_use_id_reaches_its_effect(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        session: DbSession,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        session.add(
            Turn(
                session_id=worker.id,
                seq=1,
                message="Refine the camp.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.commit()
        _file(fake_controller, environment)

        result = await call(
            mcp_app,
            "register_document",
            {"path": PATH},
            meta={TOOL_USE_ID_META: "toolu_01ABC"},
        )

        assert not result.isError
        [(request, _)] = routes.calls
        assert request.headers["tool-use-id"] == "toolu_01ABC"
        [record] = read_records(session, worker.id, limit=10)
        assert record.record.payload["toolUseId"] == "toolu_01ABC"

    async def test_a_call_without_one_sends_none(
        self,
        mcp_app: Starlette,
        routes: ApiRoutes,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        environment: Environment,
        worker: models.Session,
    ) -> None:
        _file(fake_controller, environment)

        result = await call(mcp_app, "attach_file", {"path": PATH})

        assert not result.isError
        [(request, _)] = routes.calls
        assert "tool-use-id" not in request.headers
