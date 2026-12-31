"""The texts of the four answers for a data tool, the things found, a digest, a view in
words and the master data: an agent outside Pilot reads them, so they name nothing of
Pilot's inside (F150.3)."""

from datetime import UTC, datetime, timedelta
from typing import get_args

import pytest
from flask.testing import FlaskClient
from pilot_scenario import SCENARIO, Builder
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.master_data import Part
from app.models import Project, User
from app.services.container import ServiceContainer
from tests.api.dashboard.support import IN_WORDS, MASTER_DATA
from tests.support.pilot_mcp import INSIDE_WORDS, texts

pytestmark = pytest.mark.usefixtures("store")

THINGS = "/api/projects/dashboard/things"
DIGEST = "/api/projects/dashboard/digest"

UNTIL = datetime(2026, 11, 12, 11, 30, tzinfo=UTC)
"""The invented scenario's last moment."""


@pytest.fixture
def things(
    container: ServiceContainer,
    session: DbSession,
    person: User,
    service_user: User,
    project: Project,
) -> dict[str, str]:
    """The tokens of a thing of each kind of the invented scenario, which is on the
    project Recipe box."""
    project.name = "Recipe box"
    built = Builder(SCENARIO, UNTIL)
    container.scenario_service().write(built, {"recipe-box": project.id})
    session.add(models.Walk(ended_at=UNTIL + timedelta(minutes=5)))
    session.flush()
    [run] = built.runs()
    halving = session.scalars(
        select(models.Session.id).where(
            models.Session.conversation_id == run.conversation
        )
    ).one()
    units = {unit.title: unit.id for unit in session.scalars(select(models.WorkUnit))}
    return {
        "project": f"project:{project.id}",
        "psession": f"psession:{halving}",
        "errand": f"errand:{units['Scale the recipes']}",
        "leg": f"leg:{units['Halve the stew']}",
    }


def test_no_answer_names_anything_of_pilots_inside(
    client: FlaskClient, session: DbSession, person: User, things: dict[str, str]
) -> None:
    quiet = Project(created_by_user_id=person.id, name="Quiet corner")
    session.add(quiet)
    session.flush()
    asked = [
        *(
            (THINGS, {"words": words})
            for words in ("Halve", "Work", "Recipe box", "nothing of the kind")
        ),
        *((DIGEST, {"thing": thing}) for thing in things.values()),
        *(
            (IN_WORDS, {"state": state})
            for state in (
                "t=all&by=project&p=table&m=cost.sum&m=r:rework_share",
                "t=all&by=psession&p=lanes",
                "t=all&by=leg&p=order&mk=model",
                "t=c,2026-11-12,2026-11-12&p=time&mk=claude_code_version",
                f"t=all&by=call&c={things['psession']}",
                "t=all&by=event_kind&m=events.count",
                f"f=project:{quiet.id}",
            )
        ),
        *(
            (MASTER_DATA, {"part": part})
            for part in sorted(set(get_args(Part)) - {"values"})
        ),
        *(
            (MASTER_DATA, {"part": "values", "dimension": dimension})
            for dimension in ("segment_kind", "event_kind", "model", "project")
        ),
    ]

    said = []
    for path, query in asked:
        answer = client.get(path, query_string=query)
        assert answer.status_code == 200, (query, answer.get_json())
        said += texts(answer.get_json())

    assert [text for text in said if INSIDE_WORDS.search(text)] == []
    assert len(said) > 1000


@pytest.mark.parametrize(
    ("path", "query"),
    [
        (THINGS, {"words": " "}),
        (THINGS, {"words": "stew", "kind": "erand"}),
        (THINGS, {"words": "stew", "project": "nowhere"}),
        (DIGEST, {"thing": "erand:1"}),
        (DIGEST, {"thing": "psession:00000000-0000-0000-0000-000000000000"}),
        (IN_WORDS, {"state": "t=al&by=phases&m=cost.medain&c=modle:x&f=cours:1"}),
        (IN_WORDS, {"state": "t=qw&by=project&c=model:claude-opus-9"}),
        (MASTER_DATA, {"part": "values"}),
        (MASTER_DATA, {"part": "values", "dimension": "modle"}),
        (MASTER_DATA, {"part": "time", "words": "opus"}),
    ],
)
def test_no_refusal_names_anything_of_pilots_inside(
    client: FlaskClient, things: dict[str, str], path: str, query: dict[str, str]
) -> None:
    answer = client.get(path, query_string=query)

    assert answer.status_code in (400, 404), answer.get_json()
    assert INSIDE_WORDS.search(answer.get_json()["error"]) is None
