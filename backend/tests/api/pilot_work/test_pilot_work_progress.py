"""`pilot-work`'s routes for a work item's progress (F85.3, F85.4), a step's
why with it (DB 327), and past runs' timings by their keys (F156.3)."""

from datetime import UTC, datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import (
    Environment,
    ProgressStep,
    Project,
    StepKind,
    StepTiming,
    StepTranscript,
    Work,
)
from app.models.reference import ProgressState, SessionState
from app.services.container import ServiceContainer
from tests.api.pilot_work.support import (
    _PUBLISHED,
    _WHY,
    PROGRESS,
    STEP_TIMINGS,
    _bearer,
    _session,
)
from tests.support.environments import reported_environment


def _steps(session: DbSession, run: models.Session) -> list[tuple[str, str, str]]:
    return [
        (step.code, step.label, step.state_code)
        for step in session.scalars(
            select(ProgressStep)
            .where(ProgressStep.work_id == run.id)
            .order_by(ProgressStep.position)
        )
    ]


_ANSWERED = {
    "steps": [
        {"code": "P1.code", "label": "P1 · the client", "state": "done", "why": None},
        {"code": "P1.review", "label": "P1 · review", "state": "active", "why": None},
        {"code": "test", "label": "Test", "state": "pending", "why": None},
    ]
}


_DONE = {"code": "docs", "label": "Docs", "state": "done"}


"""A done step, which takes every field."""


_THREAD = "6f1d2c9e-0b7a-4e58-9a31-5c8e2f4d7b06"


"""Claude Code's session id of a conversation, invented."""


def _conversations(session: DbSession, run: models.Session) -> list[tuple[str, str]]:
    """The conversations the run's steps name, by step and id."""
    return [
        (naming.code, naming.session_id)
        for naming in session.scalars(
            select(StepTranscript)
            .where(StepTranscript.work_id == run.id)
            .order_by(StepTranscript.code, StepTranscript.session_id)
        )
    ]


class TestSetProgress:
    """`PUT /tools/pilot-work/progress`: `set_progress(steps)`."""

    def test_the_list_replaced_is_200_with_the_list_as_it_stands(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)

        response = client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == _ANSWERED
        assert _steps(session, run) == [
            ("P1.code", "P1 · the client", ProgressState.DONE),
            ("P1.review", "P1 · review", ProgressState.ACTIVE),
            ("test", "Test", ProgressState.PENDING),
        ]

    def test_no_steps_remove_the_list(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())

        response = client.put(PROGRESS, json={"steps": []}, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"steps": []}
        assert _steps(session, run) == []

    def test_a_steps_why_stands_as_the_last_call_gave_it(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 327: taken on any step, answered with the list, and a step given
        without one has none."""
        run = _session(session, container, project, environment)
        given = {
            "steps": [
                {"code": "P1.code", "label": "P1 · code", "state": "done"},
                {"code": "P1.code-2", "label": "P1 · code 2", "why": _WHY},
            ]
        }

        published = client.put(PROGRESS, json=given, headers=_bearer())
        given["steps"][1].pop("why")
        republished = client.put(PROGRESS, json=given, headers=_bearer())

        assert published.status_code == 200
        assert [step["why"] for step in published.get_json()["steps"]] == [None, _WHY]
        assert republished.status_code == 200
        assert [step["why"] for step in republished.get_json()["steps"]] == [
            None,
            None,
        ]
        assert [
            step.why
            for step in session.scalars(
                select(ProgressStep).where(ProgressStep.work_id == run.id)
            )
        ] == [None, None]

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"steps": [{"code": "", "label": "Test"}]},
            {"steps": [{"code": "c" * 65, "label": "Test"}]},
            {"steps": [{"code": "test", "label": ""}]},
            {"steps": [{"code": "test", "label": "l" * 121}]},
            {"steps": [{"code": "test", "label": "Test", "state": "failed"}]},
            {"steps": [{"code": "test", "label": "Test", "why": ""}]},
            {"steps": [{"code": "test", "label": "Test", "why": "w" * 121}]},
            {"steps": [{"code": f"s{n}", "label": "Step"} for n in range(101)]},
            {"steps": [{"code": "test", "label": "Test", "note": "x"}]},
            {"steps": [{**_DONE, "kind": ""}]},
            {"steps": [{**_DONE, "kind": "  "}]},
            {"steps": [{**_DONE, "kind": "k" * 65}]},
            {"steps": [{**_DONE, "kind": 7}]},
            {"steps": [{**_DONE, "duration": -1}]},
            {"steps": [{**_DONE, "duration": 90.5}]},
            {"steps": [{**_DONE, "duration": 90.0}]},
            {"steps": [{**_DONE, "duration": "90"}]},
            {"steps": [{**_DONE, "duration": True}]},
            {"steps": [{**_DONE, "duration": 2**31}]},
            {"steps": [{**_DONE, "marked": "yes"}]},
            {"steps": [{**_DONE, "marked": 1}]},
            {"steps": [{**_DONE, "conversations": _THREAD}]},
            {"steps": [{**_DONE, "conversations": [""]}]},
            {"steps": [{**_DONE, "conversations": [" "]}]},
            {"steps": [{**_DONE, "conversations": ["c" * 65]}]},
            {"steps": [{**_DONE, "conversations": [_THREAD, _THREAD]}]},
            {"steps": [{**_DONE, "conversations": [f"c{n}" for n in range(101)]}]},
        ],
        ids=[
            "no-steps",
            "empty-code",
            "long-code",
            "empty-label",
            "long-label",
            "state",
            "empty-why",
            "long-why",
            "long-list",
            "extra-field",
            "empty-kind",
            "blank-kind",
            "long-kind",
            "kind-not-text",
            "negative-duration",
            "duration-not-whole",
            "duration-a-float",
            "duration-a-text",
            "duration-a-flag",
            "long-duration",
            "mark-a-text",
            "mark-a-number",
            "conversations-not-a-list",
            "empty-conversation",
            "blank-conversation",
            "long-conversation",
            "repeated-conversation",
            "many-conversations",
        ],
    )
    def test_a_body_that_is_not_a_list_of_steps_is_400_and_changes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, object],
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())

        response = client.put(PROGRESS, json=body, headers=_bearer())

        assert response.status_code == 400
        assert len(_steps(session, run)) == 3
        assert session.scalars(select(StepKind)).all() == []

    def test_the_limits_themselves_are_taken(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        steps: list[dict[str, object]] = [
            {
                "code": f"{n:064d}",
                "label": "l" * 120,
                "why": "w" * 120,
                "kind": "k" * 64,
            }
            for n in range(100)
        ]
        steps[0] |= {
            "state": "done",
            "duration": 2**31 - 1,
            "conversations": [f"{n:064d}" for n in range(100)],
        }

        response = client.put(PROGRESS, json={"steps": steps}, headers=_bearer())

        assert response.status_code == 200
        assert len(_steps(session, run)) == 100
        assert len(_conversations(session, run)) == 100

    def test_a_steps_kind_mark_and_conversations_are_kept_and_a_done_step_timed(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """F156.1, F156.2: the four fields taken; the answer is the list as
        the tile shows it."""
        run = _session(session, container, project, environment)
        listed = {
            "steps": [
                {
                    "code": "P1.code",
                    "label": "P1 · code",
                    "state": "active",
                    "kind": "code-writer",
                    "marked": False,
                    "conversations": [_THREAD],
                },
                {"code": "test", "label": "Test", "kind": "test"},
            ]
        }
        done = {
            "steps": [
                {
                    **listed["steps"][0],
                    "state": "done",
                    "duration": 1440,
                    "marked": True,
                },
                {**listed["steps"][1], "state": "done", "duration": 300},
            ]
        }

        published = client.put(PROGRESS, json=listed, headers=_bearer())
        finished = client.put(PROGRESS, json=done, headers=_bearer())

        assert (published.status_code, finished.status_code) == (200, 200)
        assert finished.get_json() == {
            "steps": [
                {"code": "P1.code", "label": "P1 · code", "state": "done", "why": None},
                {"code": "test", "label": "Test", "state": "done", "why": None},
            ]
        }
        assert [
            (step.code, step.kind_code, step.marked, step.listed_ahead)
            for step in session.scalars(
                select(ProgressStep)
                .where(ProgressStep.work_id == run.id)
                .order_by(ProgressStep.position)
            )
        ] == [("P1.code", "code-writer", True, None), ("test", "test", None, True)]
        assert _conversations(session, run) == [("P1.code", _THREAD)]
        assert [
            (
                timing.code,
                timing.kind_code,
                timing.duration,
                timing.listed_ahead,
                timing.marked,
            )
            for timing in session.scalars(
                select(StepTiming)
                .where(StepTiming.work_id == run.id)
                .order_by(StepTiming.id)
            )
        ] == [
            ("P1.code", "code-writer", 1440, None, True),
            ("test", "test", 300, True, None),
        ]

    def test_a_duration_on_a_step_left_not_done_is_409_and_changes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())
        early = {
            "steps": [
                {"code": "docs", "label": "Docs", "kind": "doc-writer"},
                {
                    "code": "test",
                    "label": "Test",
                    "state": "active",
                    "kind": "test",
                    "duration": 60,
                },
            ]
        }

        response = client.put(PROGRESS, json=early, headers=_bearer())

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot set the progress of work item {run.id} because step test has a"
            " duration and is not done"
        )
        assert len(_steps(session, run)) == 3
        assert session.scalars(select(StepKind)).all() == []

    def test_a_repeated_code_is_409_with_the_reason_and_changes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())
        repeated = {
            "steps": [{"code": "test", "label": "Test"}, {"code": "test", "label": "T"}]
        }

        response = client.put(PROGRESS, json=repeated, headers=_bearer())

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot set the progress of work item {run.id} because code test is"
            " repeated"
        )
        assert len(_steps(session, run)) == 3

    def test_no_bearer_is_401(self, client: FlaskClient) -> None:
        response = client.put(PROGRESS, json=_PUBLISHED)

        assert response.status_code == 401

    @pytest.mark.parametrize(
        ("kind", "state", "error"),
        [
            ("chat", SessionState.RUNNING, "is a chat session, not a work item's"),
            ("work", SessionState.STOPPED, "has no turn running"),
        ],
        ids=["chat", "stopped"],
    )
    def test_a_session_that_is_not_a_running_work_items_is_403_and_lists_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: str,
        state: SessionState,
        error: str,
    ) -> None:
        run = _session(session, container, project, environment, kind, state)

        response = client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())

        assert response.status_code == 403
        assert response.get_json()["error"] == (
            f"Cannot call pilot-work because session {run.id} {error}"
        )
        assert session.scalars(select(ProgressStep)).all() == []


REPO = "example/Example"


_PAST = {
    "key": "021/P1.code",
    "kind": "code-writer",
    "ended_at": "2026-10-03T16:05:00+02:00",
    "duration": 2400,
}


"""A finished step of a past run, invented."""


_SEED = {
    "timings": [
        {**_PAST, "listed_ahead": True},
        {**_PAST, "key": "021/P1.review", "kind": "review", "duration": 0},
    ]
}


def _in_a_repo(session: DbSession, run: models.Session, repo: str = REPO) -> None:
    session.get_one(Work, run.id).repo = repo
    session.flush()


def _seeded(session: DbSession) -> list[tuple[object, ...]]:
    """Every seeded timing: its key, repo, Work, kind, end, duration, listing
    and mark, by key."""
    return [
        (
            timing.key,
            timing.repo,
            timing.work_id,
            timing.kind_code,
            timing.ended_at,
            timing.duration,
            timing.listed_ahead,
            timing.marked,
        )
        for timing in session.scalars(
            select(StepTiming)
            .where(StepTiming.key.is_not(None))
            .order_by(StepTiming.key)
            .execution_options(populate_existing=True)
        )
    ]


class TestSeedStepTimings:
    """`POST /tools/pilot-work/step-timings`: `seed_step_timings(timings)`."""

    def test_the_timings_written_are_200_with_their_number(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _in_a_repo(session, run)
        ended = datetime(2026, 10, 3, 14, 5, tzinfo=UTC)

        response = client.post(STEP_TIMINGS, json=_SEED, headers=_bearer())

        assert response.status_code == 200
        assert response.get_json() == {"timings": 2}
        assert _seeded(session) == [
            ("021/P1.code", REPO, run.id, "code-writer", ended, 2400, True, None),
            ("021/P1.review", REPO, run.id, "review", ended, 0, None, None),
        ]
        assert session.scalars(select(ProgressStep)).all() == []

    def test_a_key_published_again_replaces_its_timing_whole(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _in_a_repo(session, run)
        client.post(STEP_TIMINGS, json=_SEED, headers=_bearer())
        again = {**_PAST, "kind": "review", "ended_at": "2026-10-09T08:00:00Z"}

        response = client.post(
            STEP_TIMINGS, json={"timings": [again]}, headers=_bearer()
        )

        assert response.status_code == 200
        assert response.get_json() == {"timings": 1}
        later = datetime(2026, 10, 9, 8, 0, tzinfo=UTC)
        assert [timing[:1] + timing[3:] for timing in _seeded(session)] == [
            ("021/P1.code", "review", later, 2400, None, None),
            (
                "021/P1.review",
                "review",
                datetime(2026, 10, 3, 14, 5, tzinfo=UTC),
                0,
                None,
                None,
            ),
        ]

    def test_the_limits_themselves_are_taken(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _in_a_repo(session, run)
        timings = [
            {
                "key": f"{n:0200d}",
                "kind": "k" * 64,
                "ended_at": "2026-10-03T14:05:00Z",
                "duration": 2**31 - 1,
                "listed_ahead": False,
            }
            for n in range(1000)
        ]

        response = client.post(
            STEP_TIMINGS, json={"timings": timings}, headers=_bearer()
        )

        assert response.status_code == 200
        assert response.get_json() == {"timings": 1000}
        assert len(_seeded(session)) == 1000

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"timings": []},
            {"timings": [{**_PAST, "key": f"k{n}"} for n in range(1001)]},
            {"timings": [{name: _PAST[name] for name in _PAST if name != "key"}]},
            {"timings": [{**_PAST, "key": ""}]},
            {"timings": [{**_PAST, "key": "  "}]},
            {"timings": [{**_PAST, "key": "k" * 201}]},
            {"timings": [{**_PAST, "key": 21}]},
            {"timings": [{name: _PAST[name] for name in _PAST if name != "kind"}]},
            {"timings": [{**_PAST, "kind": ""}]},
            {"timings": [{**_PAST, "kind": "  "}]},
            {"timings": [{**_PAST, "kind": "k" * 65}]},
            {"timings": [{name: _PAST[name] for name in _PAST if name != "ended_at"}]},
            {"timings": [{**_PAST, "ended_at": "2026-10-03T14:05:00"}]},
            {"timings": [{**_PAST, "ended_at": "2026-10-03"}]},
            {"timings": [{**_PAST, "ended_at": "last week"}]},
            {"timings": [{**_PAST, "ended_at": 1790000000}]},
            {"timings": [{**_PAST, "ended_at": None}]},
            {"timings": [{name: _PAST[name] for name in _PAST if name != "duration"}]},
            {"timings": [{**_PAST, "duration": -1}]},
            {"timings": [{**_PAST, "duration": 90.5}]},
            {"timings": [{**_PAST, "duration": "90"}]},
            {"timings": [{**_PAST, "duration": True}]},
            {"timings": [{**_PAST, "duration": 2**31}]},
            {"timings": [{**_PAST, "listed_ahead": "yes"}]},
            {"timings": [{**_PAST, "listed_ahead": 1}]},
            {"timings": [{**_PAST, "marked": False}]},
            {"timings": [{**_PAST, "code": "P1.code"}]},
        ],
        ids=[
            "no-timings",
            "empty-list",
            "long-list",
            "no-key",
            "empty-key",
            "blank-key",
            "long-key",
            "key-not-text",
            "no-kind",
            "empty-kind",
            "blank-kind",
            "long-kind",
            "no-end",
            "end-without-offset",
            "end-a-date",
            "end-not-a-time",
            "end-a-number",
            "end-none",
            "no-duration",
            "negative-duration",
            "duration-not-whole",
            "duration-a-text",
            "duration-a-flag",
            "long-duration",
            "listing-a-text",
            "listing-a-number",
            "a-mark",
            "a-code",
        ],
    )
    def test_a_body_that_is_not_a_list_of_timings_is_400_and_writes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, object],
    ) -> None:
        run = _session(session, container, project, environment)
        _in_a_repo(session, run)

        response = client.post(STEP_TIMINGS, json=body, headers=_bearer())

        assert response.status_code == 400
        assert _seeded(session) == []
        assert session.scalars(select(StepKind)).all() == []

    def test_a_work_item_placed_in_no_repo_is_409_and_writes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
    ) -> None:
        # Not the store's: the record's store has its repository.
        run = _session(
            session, container, project, reported_environment(session, started=False)
        )

        response = client.post(STEP_TIMINGS, json=_SEED, headers=_bearer())

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot seed the step timings of work item {run.id} because it is"
            " placed in no repo, neither its own nor its environment's, and a key"
            " is unique within a repo"
        )
        assert _seeded(session) == []
        assert session.scalars(select(StepKind)).all() == []

    def test_a_repeated_key_is_409_with_the_reason_and_writes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _in_a_repo(session, run)
        repeated = {"timings": [_PAST, {**_PAST, "kind": "review"}]}

        response = client.post(STEP_TIMINGS, json=repeated, headers=_bearer())

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot seed the step timings of work item {run.id} because key"
            " 021/P1.code is repeated"
        )
        assert _seeded(session) == []
        assert session.scalars(select(StepKind)).all() == []

    def test_no_bearer_is_401(self, client: FlaskClient) -> None:
        response = client.post(STEP_TIMINGS, json=_SEED)

        assert response.status_code == 401

    @pytest.mark.parametrize(
        ("kind", "state", "error"),
        [
            ("chat", SessionState.RUNNING, "is a chat session, not a work item's"),
            ("work", SessionState.STOPPED, "has no turn running"),
        ],
        ids=["chat", "stopped"],
    )
    def test_a_session_that_is_not_a_running_work_items_is_403_and_writes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: str,
        state: SessionState,
        error: str,
    ) -> None:
        run = _session(session, container, project, environment, kind, state)

        response = client.post(STEP_TIMINGS, json=_SEED, headers=_bearer())

        assert response.status_code == 403
        assert response.get_json()["error"] == (
            f"Cannot call pilot-work because session {run.id} {error}"
        )
        assert _seeded(session) == []


class TestSetProgressStep:
    """`PATCH /tools/pilot-work/progress`: `set_progress_step(code, state)`."""

    def test_the_steps_state_set_is_200_with_the_list_as_it_stands(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())

        response = client.patch(
            PROGRESS, json={"code": "P1.review", "state": "done"}, headers=_bearer()
        )

        assert response.status_code == 200
        assert [step["state"] for step in response.get_json()["steps"]] == [
            "done",
            "done",
            "pending",
        ]
        assert _steps(session, run)[1] == (
            "P1.review",
            "P1 · review",
            ProgressState.DONE,
        )

    def test_a_code_not_on_the_list_is_404_and_changes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())

        response = client.patch(
            PROGRESS, json={"code": "docs", "state": "active"}, headers=_bearer()
        )

        assert response.status_code == 404
        assert response.get_json()["error"] == "Progress step docs was not found"
        assert [state for _, _, state in _steps(session, run)] == [
            ProgressState.DONE,
            ProgressState.ACTIVE,
            ProgressState.PENDING,
        ]

    @pytest.mark.parametrize(
        "body",
        [
            {"code": "test"},
            {"code": "test", "state": "skipped"},
            {"code": "", "state": "done"},
            {"state": "done"},
        ],
        ids=["no-state", "state", "empty-code", "no-code"],
    )
    def test_a_body_that_is_not_a_code_and_a_state_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, str],
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())

        response = client.patch(PROGRESS, json=body, headers=_bearer())

        assert response.status_code == 400
        assert _steps(session, run)[2][2] == ProgressState.PENDING

    def test_no_bearer_is_401(self, client: FlaskClient) -> None:
        response = client.patch(PROGRESS, json={"code": "test", "state": "done"})

        assert response.status_code == 401

    def test_a_session_whose_turn_has_ended_is_403_and_changes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        client.put(PROGRESS, json=_PUBLISHED, headers=_bearer())
        run.state_code = SessionState.IDLE
        session.flush()

        response = client.patch(
            PROGRESS, json={"code": "test", "state": "active"}, headers=_bearer()
        )

        assert response.status_code == 403
        assert _steps(session, run)[2][2] == ProgressState.PENDING
