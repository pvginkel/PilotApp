"""A thing of any part and its peers (F150.17): the standing Pilot holds of
each thing, its page in the app among it, a focus's key no thing has refused
with the nearest keys, and the peers' rule with the baseline it gives.

The record is `tests.support.dashboard.record`'s, its work item's Session
running and its chat's idle, with the kitchen's labels where a test asks for
them (`labelled`)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.catalogue import Catalogue
from app.dashboard.state import Focus
from app.dashboard.things import (
    Baseline,
    Peers,
    Standing,
    part_of,
    peers,
    standings,
    unknown,
)
from app.models import Project, User
from app.models.reference import ProjectState, SessionState
from tests.support.dashboard import Record, catalogue, labelled, record

ENDED = datetime(2026, 11, 6, tzinfo=UTC)


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def held(session: DbSession, worked: Record) -> Catalogue:
    labelled(session, worked)
    return catalogue(session)


class TestStandings:
    def test_a_session_ends_once_closed_or_once_its_work_item_is_done(
        self, session: DbSession, held: Catalogue, worked: Record
    ) -> None:
        part = held.dimension("psession")
        assert standings(session, part, {worked.work.id, worked.chat.id}) == {
            worked.work.id: Standing(False),
            worked.chat.id: Standing(False),
        }

        worked.chat.ended_at = ENDED
        if session.get(models.DoneCause, "done") is None:
            session.add(models.DoneCause(code="done", name="Done", undo_offered=False))
            session.flush()
        session.add(
            models.Item(
                id=worked.work.id,
                project_id=worked.project.id,
                seq=1,
                kind_code="work",
                title="Sort the spices",
                created_by_session_id=worked.chat.id,
                done_at=ENDED,
                done_cause_code="done",
            )
        )
        session.flush()

        log = f"/projects/draft-{worked.project.number}/sessions/{worked.work.id}"
        assert standings(session, part, {worked.work.id, worked.chat.id}) == {
            worked.work.id: Standing(True, page=log),
            worked.chat.id: Standing(True),
        }

    def test_a_conversations_page_is_its_transcript(
        self, session: DbSession, held: Catalogue, worked: Record
    ) -> None:
        talk = models.Session(
            project_id=worked.project.id,
            kind_code="conversation",
            cwd="/work/Store",
            token_hash="3" * 64,
            state_code=SessionState.IDLE,
        )
        session.add(talk)
        session.flush()

        assert standings(session, held.dimension("psession"), {talk.id}) == {
            talk.id: Standing(
                False,
                page=f"/projects/draft-{worked.project.number}/conversations/{talk.id}",
            )
        }

    def test_a_project_ends_once_finished(
        self, session: DbSession, held: Catalogue, worked: Record
    ) -> None:
        part = held.dimension("project")
        assert standings(session, part, {worked.project.id}) == {
            worked.project.id: Standing(
                False, page=f"/projects/draft-{worked.project.number}"
            )
        }

        worked.project.slug = "recipe-box"
        worked.project.state_code = ProjectState.FINISHED
        session.flush()

        assert standings(session, part, {worked.project.id}) == {
            worked.project.id: Standing(True, page="/projects/recipe-box")
        }

    def test_a_unit_ends_where_it_has_its_end_and_has_its_role(
        self, session: DbSession, held: Catalogue
    ) -> None:
        units = session.scalars(select(models.WorkUnit)).all()
        course = next(unit for unit in units if unit.kind_code == "course")
        course.ended_at = ENDED
        session.flush()

        assert standings(
            session, held.dimension("course"), {unit.id for unit in units}
        ) == {course.id: Standing(True, "cook")}

    def test_none_for_values_that_are_no_things_or_no_values(
        self, session: DbSession, held: Catalogue, worked: Record
    ) -> None:
        assert standings(session, held.dimension("model"), {"opus"}) == {}
        assert standings(session, held.dimension("psession"), {None}) == {}

    def test_a_part_along_its_order_is_its_part(self, held: Catalogue) -> None:
        assert part_of(held, held.dimension("course_start")).key == "course"
        assert part_of(held, held.dimension("psession")).key == "psession"


class TestUnknown:
    def test_none_for_a_key_a_thing_has(
        self, session: DbSession, held: Catalogue, worked: Record
    ) -> None:
        focus = Focus("psession", worked.work.id)

        assert unknown(session, held.dimension("psession"), focus) is None

    def test_a_key_no_thing_has_names_the_nearest(
        self, session: DbSession, held: Catalogue, worked: Record
    ) -> None:
        written = str(worked.work.id)
        near = uuid.UUID(written[:-1] + ("0" if written[-1] != "0" else "1"))

        fault = unknown(session, held.dimension("psession"), Focus("psession", near))

        assert fault is not None
        assert fault.line() == (
            f'- f=psession:{near}: no Pilot session has the key "{near}". '
            f'Did you mean "{written}"?'
        )

    def test_a_units_key_is_of_its_own_kind(
        self, session: DbSession, held: Catalogue
    ) -> None:
        menu = session.scalars(
            select(models.WorkUnit).where(models.WorkUnit.kind_code == "menu")
        ).one()

        fault = unknown(session, held.dimension("course"), Focus("course", menu.id))

        assert fault is not None
        assert fault.wrong == f'no Course has the key "{menu.id}"'


class TestPeers:
    def test_never_the_focus_a_running_thing_or_the_row_of_none(
        self, held: Catalogue
    ) -> None:
        among = Peers(
            held.dimension("psession"), {1: Standing(True), 2: Standing(False)}
        )

        assert among.holds(1, focus=False)
        assert not among.holds(1, focus=True)
        assert not among.holds(2, focus=False)
        assert not among.holds(3, focus=False)
        assert not among.holds(None, focus=False)

    def test_every_value_of_a_dimension_of_no_things_but_none_and_the_focus(
        self, held: Catalogue
    ) -> None:
        among = Peers(held.dimension("model"), {})

        assert among.holds("opus", focus=False)
        assert not among.holds("opus", focus=True)
        assert not among.holds(None, focus=False)

    def test_of_the_role_of_the_focus_where_it_is_one_of_them(
        self, held: Catalogue
    ) -> None:
        held_standings = {
            1: Standing(True, "cook"),
            2: Standing(True, "cook"),
            3: Standing(True, "waiter"),
        }

        among = peers(held.dimension("course"), Focus("course", 1), held_standings)

        assert among.role == "cook"
        assert [key for key in (1, 2, 3) if among.holds(key, key == 1)] == [2]
        assert peers(held.dimension("course"), None, held_standings).role is None
        assert (
            peers(held.dimension("course"), Focus("menu", 1), held_standings).role
            is None
        )

    def test_a_baseline_is_the_median_the_quartiles_how_many_and_what(
        self, held: Catalogue
    ) -> None:
        among = Peers(held.dimension("course"), {}, role="cook")

        assert among.baseline([4.0, 1.0, 3.0, 2.0, 5.0]) == Baseline(
            median=3.0,
            first=2.0,
            third=4.0,
            count=5,
            over="5 ended Course of the role cook",
        )
        assert among.baseline([]) is None

    def test_its_words_take_one_or_many_and_a_dimensions_label(
        self, held: Catalogue
    ) -> None:
        assert Peers(held.dimension("psession"), {}).words(1) == (
            "1 ended Pilot session"
        )
        assert Peers(held.dimension("project"), {}).words(3) == "3 ended projects"
        assert Peers(held.dimension("model"), {}).words(2) == "2 values of Model"
