"""The file of states (F154.2): every state it holds as written, read
through the address's service, gives its normal form, its look-only parts,
its notes and the query it means, the planner's with its series' where it is
in order or over time, its lanes' where it is in lanes and its items' where
it names the row selected, the items' grain or an opened item, or the
refusal's exact text. The file is read whole, with the Pilot session its
focus names, which has no Call."""

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard import items, lanes, planner, series, statements
from app.dashboard.address import AddressService, View
from app.exceptions import StateRefusedException
from app.models import Project
from app.models.reference import SessionState
from app.services.container import ServiceContainer

FILE = Path(__file__).parents[2] / "dashboard-states" / "states.json"

STATES: list[dict[str, Any]] = json.loads(FILE.read_text())["states"]


FOCUSED = uuid.UUID("5b0e6a4c-2f4a-4d7e-9b1e-0c3f0c7c1a2b")
"""The Pilot session the file's focus names."""


@pytest.fixture
def service(container: ServiceContainer) -> AddressService:
    return container.address_service()


@pytest.fixture
def focused(session: DbSession, project: Project) -> None:
    session.add(
        models.Session(
            id=FOCUSED,
            project_id=project.id,
            kind_code="work",
            cwd="/work/Example",
            token_hash="5" * 64,
            state_code=SessionState.IDLE,
        )
    )
    session.flush()


NOW = datetime(2026, 11, 20, tzinfo=UTC)
"""The clock the queries are planned at: a range by its key is described by
its key, so no query reads it."""


def test_each_entry_reads_or_is_refused_never_both() -> None:
    for entry in STATES:
        assert ("refusal" in entry) != ("normal" in entry), entry["about"]
        assert ("query" in entry) == ("normal" in entry), entry["about"]
        assert set(entry) <= {
            "about",
            "state",
            "normal",
            "look",
            "notes",
            "query",
            "refusal",
        }


def test_no_two_entries_write_one_state() -> None:
    written = [entry["state"] for entry in STATES]

    assert len(written) == len(set(written))


@pytest.mark.usefixtures("focused")
@pytest.mark.parametrize("entry", STATES, ids=[entry["about"] for entry in STATES])
def test_an_entry(service: AddressService, entry: dict[str, Any]) -> None:
    if "refusal" in entry:
        with pytest.raises(StateRefusedException) as refused:
            service.address(entry["state"])
        assert refused.value.message.splitlines() == entry["refusal"]
        return

    view = service.view(entry["state"])
    found = view.address

    assert found.address == f"#dash/{entry['normal']}"
    assert list(found.look) == entry["look"]
    assert list(found.notes) == entry.get("notes", [])
    assert _query(view) == entry["query"]


def _query(view: View) -> dict[str, Any]:
    """The query a state means: the planner's, with its series' where it is
    in order or over time, its lanes' where it is in lanes, and its items'
    where it names them."""
    planned = planner.plan(view.address.state, view.catalogue, view.weeks, NOW)
    query = planner.described(planned, statements.described(planned, view.catalogue))
    for key, described in (
        ("series", series.described),
        ("lanes", lanes.described),
        ("items", items.described),
    ):
        shown = described(view, NOW)
        if shown is not None:
            query[key] = shown
    return query


@pytest.mark.usefixtures("focused")
@pytest.mark.parametrize(
    "entry",
    [entry for entry in STATES if "normal" in entry],
    ids=[entry["about"] for entry in STATES if "normal" in entry],
)
def test_a_normal_form_is_its_own(
    service: AddressService, entry: dict[str, Any]
) -> None:
    found = service.address(entry["normal"])

    assert found.address == f"#dash/{entry['normal']}"
    assert found.notes == ()
