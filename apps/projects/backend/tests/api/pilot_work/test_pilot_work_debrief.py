"""`pilot-work`'s route for a work item's debrief (F85.5; DB 323 to 329), with
its subject and whether it completes it (DB 608)."""

from datetime import UTC, datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import DebriefEntry, Effect, Environment, Project, Turn, Work
from app.models.reference import SessionState, TurnCause
from app.services.container import ServiceContainer
from app.services.session_record_service import read_records
from tests.api.pilot_work.support import (
    _PUBLISHED,
    _WHY,
    DEBRIEF,
    PROGRESS,
    _bearer,
    _session,
)
from tests.support.debriefs import FIGURES

SUBJECT = "Slice 058 · The search page"


_DEBRIEF = {
    "debrief": "It went well, if slowly: the second review was worth it.",
    "entries": [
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
            "role": "code-writer",
            "duration": 600,
            "why": _WHY,
        },
        {
            "section": "Completion check",
            "round": 1,
            "role": "sweep",
            "duration": 0,
            "passed": False,
        },
    ],
}


_STORED = [
    (
        1,
        "P1 · The client",
        1,
        "code-writer",
        2400,
        "The client came out cleanly.",
        None,
        None,
    ),
    (2, "P1 · The client", 2, "code-writer", 600, None, None, _WHY),
    (3, "Completion check", 1, "sweep", 0, None, False, None),
]


def _entries(session: DbSession, run: models.Session) -> list[tuple[object, ...]]:
    return [
        (
            entry.position,
            entry.section,
            entry.round,
            entry.role,
            entry.duration,
            entry.words,
            entry.passed,
            entry.why,
        )
        for entry in session.scalars(
            select(DebriefEntry)
            .where(DebriefEntry.work_id == run.id)
            .order_by(DebriefEntry.position)
        )
    ]


def _debriefed(session: DbSession, run: models.Session) -> str | None:
    session.expire_all()
    return session.get_one(Work, run.id).debrief


def _subject(session: DbSession, run: models.Session) -> tuple[str | None, bool | None]:
    """The Work's debrief subject and whether its debrief completes it."""
    session.expire_all()
    work = session.get_one(Work, run.id)
    return work.debrief_subject, work.debrief_completes


def _entry(**overrides: object) -> dict[str, object]:
    """An entry inside every limit, with `overrides`; one given None goes."""
    entry: dict[str, object] = {
        "section": "P1 · The client",
        "round": 1,
        "role": "code-writer",
        "duration": 60,
    }
    entry.update(overrides)
    return {name: value for name, value in entry.items() if value is not None}


class TestRegisterDebrief:
    """`POST /tools/pilot-work/debrief`: `register_debrief(debrief, entries)`."""

    def test_the_debrief_stored_is_201_with_the_number_of_its_entries(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)

        response = client.post(DEBRIEF, json=_DEBRIEF, headers=_bearer())

        assert response.status_code == 201
        assert response.get_json() == {"entries": 3}
        assert _debriefed(session, run) == _DEBRIEF["debrief"]
        assert _entries(session, run) == _STORED
        assert _subject(session, run) == (None, True)

    @pytest.mark.parametrize(
        ("fields", "stored"),
        [
            ({"subject": SUBJECT}, (SUBJECT, True)),
            ({"subject": SUBJECT, "completes": False}, (SUBJECT, False)),
            ({"subject": SUBJECT, "completes": True}, (SUBJECT, True)),
            ({"subject": None, "completes": True}, (None, True)),
        ],
        ids=["subject", "not-completing", "completing", "none-completing"],
    )
    def test_its_subject_and_whether_it_completes_it_are_stored_as_given(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, object],
        stored: tuple[str | None, bool],
    ) -> None:
        """DB 608: compared whole, so stored as given; completes true where
        the call gives none."""
        run = _session(session, container, project, environment)

        response = client.post(DEBRIEF, json=_DEBRIEF | fields, headers=_bearer())

        assert response.status_code == 201
        assert _subject(session, run) == stored

    @pytest.mark.parametrize(
        ("fields", "stored"),
        [
            ({"figures": FIGURES}, FIGURES),
            ({"figures": "f" * 8_000}, "f" * 8_000),
            ({"figures": None}, None),
            ({}, None),
        ],
        ids=["figures", "at-the-limit", "none", "left-out"],
    )
    def test_the_loops_figures_are_stored_as_given(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        fields: dict[str, object],
        stored: str | None,
    ) -> None:
        """DB 635: opaque text, stored whole; none where the call gives
        none."""
        run = _session(session, container, project, environment)

        response = client.post(DEBRIEF, json=_DEBRIEF | fields, headers=_bearer())

        assert response.status_code == 201
        session.expire_all()
        assert session.get_one(Work, run.id).debrief_figures == stored

    def test_a_second_call_is_409_with_the_reason_and_changes_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 324: a work item is debriefed once."""
        run = _session(session, container, project, environment)
        client.post(DEBRIEF, json=_DEBRIEF, headers=_bearer())

        response = client.post(
            DEBRIEF,
            json={
                "debrief": "Another account.",
                "entries": [_entry()],
                "subject": SUBJECT,
                "completes": False,
            },
            headers=_bearer(),
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot register the debrief of work item {run.id} because it has"
            " its debrief already"
        )
        assert _debriefed(session, run) == _DEBRIEF["debrief"]
        assert _entries(session, run) == _STORED
        assert _subject(session, run) == (None, True)

    @pytest.mark.parametrize(
        "body",
        [
            {"entries": [_entry()]},
            {"debrief": "", "entries": [_entry()]},
            {"debrief": "   ", "entries": [_entry()]},
            {"debrief": "\n", "entries": [_entry()]},
            {"debrief": "d" * 16_001, "entries": [_entry()]},
            {"debrief": "Fine."},
            {"debrief": "Fine.", "entries": []},
            {"debrief": "Fine.", "entries": [_entry()] * 501},
            {"debrief": "Fine.", "entries": [_entry(section="")]},
            {"debrief": "Fine.", "entries": [_entry(section="s" * 121)]},
            {"debrief": "Fine.", "entries": [_entry(round=0)]},
            {"debrief": "Fine.", "entries": [_entry(round=1.5)]},
            {"debrief": "Fine.", "entries": [_entry(round="2")]},
            {"debrief": "Fine.", "entries": [_entry(round=True)]},
            {"debrief": "Fine.", "entries": [_entry(role="")]},
            {"debrief": "Fine.", "entries": [_entry(role="r" * 65)]},
            {"debrief": "Fine.", "entries": [_entry(duration=-1)]},
            {"debrief": "Fine.", "entries": [_entry(duration=2**31)]},
            {"debrief": "Fine.", "entries": [_entry(words="")]},
            {"debrief": "Fine.", "entries": [_entry(words="w" * 4_001)]},
            {"debrief": "Fine.", "entries": [_entry(passed="yes")]},
            {"debrief": "Fine.", "entries": [_entry(words="Fine.", passed=True)]},
            {"debrief": "Fine.", "entries": [_entry(why="")]},
            {"debrief": "Fine.", "entries": [_entry(why="w" * 121)]},
            {"debrief": "Fine.", "entries": [_entry(verdict="good")]},
            {"debrief": "Fine.", "entries": [_entry()], "verdict": "good"},
            {"debrief": "Fine.", "entries": [_entry()], "subject": ""},
            {"debrief": "Fine.", "entries": [_entry()], "subject": "  "},
            {"debrief": "Fine.", "entries": [_entry()], "subject": "s" * 121},
            {"debrief": "Fine.", "entries": [_entry()], "subject": 58},
            {"debrief": "Fine.", "entries": [_entry()], "completes": False},
            {
                "debrief": "Fine.",
                "entries": [_entry()],
                "subject": None,
                "completes": False,
            },
            {"debrief": "Fine.", "entries": [_entry()], "completes": None},
            {
                "debrief": "Fine.",
                "entries": [_entry()],
                "subject": SUBJECT,
                "completes": "false",
            },
            {
                "debrief": "Fine.",
                "entries": [_entry()],
                "subject": SUBJECT,
                "completes": 0,
            },
            {"debrief": "Fine.", "entries": [_entry()], "figures": ""},
            {"debrief": "Fine.", "entries": [_entry()], "figures": " \n"},
            {"debrief": "Fine.", "entries": [_entry()], "figures": "f" * 8_001},
            {"debrief": "Fine.", "entries": [_entry()], "figures": 8},
        ],
        ids=[
            "no-debrief",
            "empty-debrief",
            "blank-debrief",
            "newline-debrief",
            "long-debrief",
            "no-entries",
            "empty-entries",
            "long-entries",
            "empty-section",
            "long-section",
            "round-0",
            "round-fraction",
            "round-text",
            "round-bool",
            "empty-role",
            "long-role",
            "negative-duration",
            "huge-duration",
            "empty-words",
            "long-words",
            "passed-text",
            "words-and-passed",
            "empty-why",
            "long-why",
            "entry-extra-field",
            "extra-field",
            "empty-subject",
            "blank-subject",
            "long-subject",
            "subject-number",
            "not-completing-without-subject",
            "not-completing-with-none",
            "completes-none",
            "completes-text",
            "completes-number",
            "empty-figures",
            "blank-figures",
            "long-figures",
            "figures-number",
        ],
    )
    def test_a_body_outside_the_limits_is_400_and_stores_nothing(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        body: dict[str, object],
    ) -> None:
        run = _session(session, container, project, environment)

        response = client.post(DEBRIEF, json=body, headers=_bearer())

        assert response.status_code == 400
        assert _debriefed(session, run) is None
        assert _entries(session, run) == []

    def test_a_body_with_faults_names_each(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 325: refused with the reason, each fault named."""
        _session(session, container, project, environment)
        body = {
            "debrief": "",
            "entries": [
                _entry(),
                _entry(role="r" * 65, duration=-1),
                _entry(words="Fine.", passed=True),
            ],
        }

        response = client.post(DEBRIEF, json=body, headers=_bearer())

        assert response.status_code == 400
        assert [fault["loc"] for fault in response.get_json()] == [
            ["debrief"],
            ["entries", 1, "role"],
            ["entries", 1, "duration"],
            ["entries", 2],
        ]

    def test_completes_false_without_a_subject_says_why(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        """DB 608: refused with the reason."""
        _session(session, container, project, environment)

        response = client.post(
            DEBRIEF, json=_DEBRIEF | {"completes": False}, headers=_bearer()
        )

        assert response.status_code == 400
        assert [fault["msg"] for fault in response.get_json()] == [
            "Value error, a debrief that does not complete names its subject"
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
        longest = _entry(
            section="s" * 120,
            role="r" * 64,
            duration=2**31 - 1,
            words="w" * 4_000,
            why="w" * 120,
        )
        least = _entry(duration=0, passed=True)
        body = {
            "debrief": "d" * 16_000,
            "entries": [longest] * 499 + [least],
            "subject": "s" * 120,
        }

        response = client.post(DEBRIEF, json=body, headers=_bearer())

        assert response.status_code == 201
        assert response.get_json() == {"entries": 500}
        assert len(_entries(session, run)) == 500
        assert _subject(session, run) == ("s" * 120, True)

    def test_no_bearer_is_401(self, client: FlaskClient) -> None:
        response = client.post(DEBRIEF, json=_DEBRIEF)

        assert response.status_code == 401

    @pytest.mark.parametrize(
        ("kind", "state", "error"),
        [
            ("chat", SessionState.RUNNING, "is a chat session, not a work item's"),
            ("job", SessionState.RUNNING, "is a job session, not a work item's"),
            ("work", SessionState.IDLE, "has no turn running"),
        ],
        ids=["chat", "job", "turn-ended"],
    )
    def test_a_session_that_is_not_a_running_work_items_is_403_and_stores_nothing(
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
        """DB 323: only a work item's own Session gives its debrief, while
        its turn runs; a job gives none."""
        run = _session(session, container, project, environment, kind, state)

        response = client.post(DEBRIEF, json=_DEBRIEF, headers=_bearer())

        assert response.status_code == 403
        assert response.get_json()["error"] == (
            f"Cannot call pilot-work because session {run.id} {error}"
        )
        assert session.scalars(select(DebriefEntry)).all() == []
        assert session.scalars(select(Work.debrief)).all() == [None] * len(
            session.scalars(select(Work.id)).all()
        )


class TestTheProgressRecordsNothing:
    """Neither progress call nor the debrief's records an Effect or a line of
    the server's in the session's records, its turn in flight (F145.4; DB
    289, 328)."""

    def test_neither_call_writes_an_effect_or_a_record(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Refine the camp.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()
        tool_use = {"Tool-Use-Id": "toolu_01ABC"}

        published = client.put(PROGRESS, json=_PUBLISHED, headers=_bearer() | tool_use)
        moved = client.patch(
            PROGRESS,
            json={"code": "test", "state": "active"},
            headers=_bearer() | tool_use,
        )

        assert (published.status_code, moved.status_code) == (200, 200)
        assert read_records(session, run.id, limit=10) == []
        assert session.scalars(select(Effect)).all() == []

    def test_the_debrief_writes_no_effect_or_record(
        self,
        client: FlaskClient,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        session.add(
            Turn(
                session_id=run.id,
                seq=1,
                message="Refine the camp.",
                started_at=datetime.now(UTC),
                cause_code=TurnCause.BRIEF,
            )
        )
        session.flush()

        response = client.post(
            DEBRIEF, json=_DEBRIEF, headers=_bearer() | {"Tool-Use-Id": "toolu_01ABC"}
        )

        assert response.status_code == 201
        assert read_records(session, run.id, limit=10) == []
        assert session.scalars(select(Effect)).all() == []
