"""Things found by words, for a data tool (F150.18): a project, a Session of
Pilot's and a unit of each kind, by a name, a key, a card or a number, a
kind or a project narrowing them, at most ten, each with its Calls.

The record is `tests.support.dashboard.record`'s with the kitchen's labels:
on the project Recipe box, a work item's Session whose four Calls, from
09:31 to 09:33 UTC on 2026-11-12, cost 1.85 and carried out the course
Soup of the menu Dinner, and a chat's Turn of 0.75 that stands in for its
Calls, ending at 11:33.
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.config import Settings
from app.dashboard.search import Found, FoundThing, SearchService, capped
from app.dashboard.words_state import Named
from app.exceptions import RecordNotFoundException, ValidationException
from app.models import Project, User
from app.models.reference import ProjectState, SessionState
from app.services.container import ServiceContainer
from tests.support.dashboard import Labelled, Record, labelled, record
from tests.support.labels import COURSE, MENU, work_unit
from tests.support.transcripts import STARTED

ZONE = ZoneInfo("Europe/Amsterdam")


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def kitchen(session: DbSession, worked: Record) -> Labelled:
    return labelled(session, worked)


@pytest.fixture
def service(container: ServiceContainer) -> SearchService:
    return container.search_service()


def _tokens(found: Found) -> list[str]:
    return [one.token for one in found.things]


def _in_zone(minutes: int) -> datetime:
    return (STARTED + timedelta(minutes=minutes)).astimezone(ZONE)


def _recipe_box(worked: Record) -> Named:
    return Named(f"project:{worked.project.id}", "Recipe box")


def _work_item(session: DbSession, worked: Record, seq: int = 12) -> None:
    """The work item the record's work Session runs, which has its id."""
    session.add(
        models.Item(
            id=worked.work.id,
            project_id=worked.project.id,
            seq=seq,
            kind_code="work",
            title="Scale the recipes",
            created_by_session_id=worked.chat.id,
        )
    )
    session.flush()


def _spice_racks_chat(session: DbSession, person: User) -> models.Session:
    """The chat of a second project, the Spice rack."""
    other = Project(created_by_user_id=person.id, name="Spice rack")
    session.add(other)
    session.flush()
    chat = models.Session(
        project_id=other.id,
        kind_code="chat",
        cwd="/work/Store",
        token_hash="4" * 64,
        state_code=SessionState.IDLE,
    )
    session.add(chat)
    session.flush()
    return chat


class TestAUnit:
    def test_by_its_title_with_its_project_its_calls_and_their_cost(
        self, service: SearchService, worked: Record, kitchen: Labelled
    ) -> None:
        found = service.find("soup")

        assert found.things == (
            FoundThing(
                token=f"course:{kitchen.course.id}",
                kind=COURSE,
                kind_name="Course",
                name="Soup",
                project=_recipe_box(worked),
                state="running",
                first_call=_in_zone(1),
                last_call=_in_zone(3),
                cost=1.85,
                open=None,
            ),
        )
        assert found.total == 1
        assert found.notes == ()
        assert found.things[0].first_call is not None
        assert found.things[0].first_call.utcoffset() == timedelta(hours=1)

    def test_by_its_key_and_the_one_the_words_are_whole_first(
        self, service: SearchService, kitchen: Labelled
    ) -> None:
        assert _tokens(service.find("Dinner")) == [
            f"menu:{kitchen.menu.id}",
            f"course:{kitchen.course.id}",
        ]
        assert _tokens(service.find("KITCHEN|Dinner|Soup")) == [
            f"course:{kitchen.course.id}",
        ]
        assert _tokens(service.find("dinner soup")) == [f"course:{kitchen.course.id}"]

    def test_by_its_card_whole(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        kitchen.course.card = "P-230"
        session.flush()

        assert _tokens(service.find("p-230")) == [f"course:{kitchen.course.id}"]
        assert _tokens(service.find("P-23")) == []

    def test_ended_once_its_end_is_known(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        kitchen.course.ended_at = STARTED + timedelta(minutes=4)
        session.flush()

        assert service.find("soup").things[0].state == "ended"

    def test_one_with_no_call_has_no_project_no_calls_and_no_cost(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        supper = work_unit(session, "kitchen|Supper", MENU)

        (found,) = service.find("supper").things

        assert (found.token, found.project, found.first_call, found.cost) == (
            f"menu:{supper.id}",
            None,
            None,
            None,
        )


class TestAProject:
    def test_by_its_name_its_folder_or_its_card(
        self,
        session: DbSession,
        service: SearchService,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        worked.project.ticket = "P-12"
        session.flush()
        token = f"project:{worked.project.id}"

        for words in ("recipe", f"draft-{worked.project.number}", "p-12"):
            assert _tokens(service.find(words)) == [token]
        (found,) = service.find("Recipe box").things
        assert found == FoundThing(
            token=token,
            kind="project",
            kind_name="project",
            name="Recipe box",
            project=_recipe_box(worked),
            state="running",
            first_call=_in_zone(1),
            last_call=_in_zone(123),
            cost=2.6,
            open=f"/projects/draft-{worked.project.number}",
        )


class TestAWorkItemsRun:
    def test_by_its_title_or_its_number_among_its_projects_items(
        self, session: DbSession, service: SearchService, worked: Record
    ) -> None:
        _work_item(session, worked)
        # An open project, whose folder, its slug, holds no number searched.
        worked.project.state_code = ProjectState.OPEN
        worked.project.slug = folder = "recipe-box"
        session.flush()

        expected = FoundThing(
            token=f"psession:{worked.work.id}",
            kind="psession",
            kind_name="Pilot session",
            name="#12 Scale the recipes",
            project=_recipe_box(worked),
            state="running",
            first_call=_in_zone(1),
            last_call=_in_zone(3),
            cost=1.85,
            open=f"/projects/{folder}/sessions/{worked.work.id}",
        )
        assert service.find("scale the recipes").things == (expected,)
        assert service.find("12").things == (expected,)
        assert service.find("#12", project=folder).things == (expected,)
        assert service.find("13").things == ()

    def test_the_one_its_number_names_whole_before_a_thing_that_holds_it(
        self, session: DbSession, service: SearchService, worked: Record
    ) -> None:
        _work_item(session, worked)
        worked.project.name = "Recipe box 12"
        session.flush()

        assert _tokens(service.find("12"))[:2] == [
            f"psession:{worked.work.id}",
            f"project:{worked.project.id}",
        ]

    def test_a_chat_by_its_kind(self, service: SearchService, worked: Record) -> None:
        (found,) = service.find("project chat").things

        assert (found.token, found.name, found.last_call, found.cost, found.open) == (
            f"psession:{worked.chat.id}",
            "Project chat",
            _in_zone(123),
            0.75,
            None,
        )


class TestNarrowed:
    def test_by_a_kind(self, service: SearchService, kitchen: Labelled) -> None:
        assert _tokens(service.find("dinner", kind=COURSE)) == [
            f"course:{kitchen.course.id}"
        ]

    def test_a_kind_no_thing_is_of_is_refused_with_the_nearest(
        self, service: SearchService, kitchen: Labelled
    ) -> None:
        with pytest.raises(ValidationException) as refused:
            service.find("dinner", kind="cours")

        assert refused.value.message == (
            'Cannot find work of the kind "cours" because no thing is of that '
            'kind. Did you mean "course"? The kinds are "project", "psession", '
            '"menu", "course" and "dish"; describe_data("dimensions") defines '
            "each, its focus true."
        )

    def test_by_a_project_its_units_by_their_calls(
        self,
        session: DbSession,
        service: SearchService,
        person: User,
        worked: Record,
        kitchen: Labelled,
    ) -> None:
        supper = work_unit(
            session, "kitchen|Supper", MENU, started_at=STARTED + timedelta(hours=1)
        )
        elsewhere = _spice_racks_chat(session, person)
        kitchen_tokens = [f"menu:{kitchen.menu.id}", f"course:{kitchen.course.id}"]

        assert _tokens(service.find("kitchen")) == [
            f"menu:{supper.id}",
            *kitchen_tokens,
        ]
        for named in (
            f"draft-{worked.project.number}",
            str(worked.project.id),
            f"project:{worked.project.id}",
        ):
            found = service.find("kitchen", project=named)
            assert (_tokens(found), found.total) == (kitchen_tokens, 2)
        assert _tokens(service.find("chat", project=str(elsewhere.project_id))) == [
            f"psession:{elsewhere.id}"
        ]

    def test_by_a_link_whose_folder_names_the_project(
        self,
        session: DbSession,
        service: SearchService,
        person: User,
        worked: Record,
        test_settings: Settings,
    ) -> None:
        """What the link leads to there is read for nothing, and the folder that the
        project had as a draft names it once it is open too."""
        _spice_racks_chat(session, person)
        worked.project.state_code = ProjectState.OPEN
        worked.project.slug = "recipe-box"
        session.flush()

        assert service.find("chat").total == 2
        for folder in ("recipe-box", f"draft-{worked.project.number}"):
            link = f"{test_settings.baseurl}/projects/{folder}/items/1"
            assert _tokens(service.find("chat", project=link)) == [
                f"psession:{worked.chat.id}"
            ]

    def test_a_project_none_is_at_is_not_found(
        self, service: SearchService, worked: Record
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            service.find("soup", project="spice-rack")


class TestAtMostTen:
    def test_the_latest_begun_first_and_the_rest_counted(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        dishes = [
            work_unit(
                session,
                f"kitchen|Dish {number}",
                MENU,
                started_at=STARTED + timedelta(hours=number),
            )
            for number in range(1, 12)
        ]

        found = service.find("dish")

        assert _tokens(found) == [f"menu:{dish.id}" for dish in reversed(dishes[1:])]
        assert found.total == 11
        assert found.notes == (
            "1 more thing holds the words: kind or project narrows them.",
        )
        assert service.find("dish", kind=MENU, project=None).notes == (
            "1 more thing holds the words: project narrows them.",
        )

    def test_the_one_the_words_name_whole_before_the_newer_that_hold_them(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        whole = work_unit(session, "kitchen|Dish", MENU)
        for number in range(1, 12):
            work_unit(
                session,
                f"kitchen|Dish {number}",
                MENU,
                started_at=STARTED + timedelta(hours=number),
            )

        found = service.find("dish")

        assert _tokens(found)[0] == f"menu:{whole.id}"
        assert (len(found.things), found.total) == (10, 12)

    def test_a_whole_match_before_another_kinds_that_hold_the_words(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        menu = work_unit(session, "kitchen|Soup night", MENU)
        bread = work_unit(session, "kitchen|Bread", MENU)
        rolls = work_unit(
            session, "kitchen|Dinner|Bread rolls", COURSE, part_of=kitchen.menu
        )

        assert _tokens(service.find("soup"))[:2] == [
            f"course:{kitchen.course.id}",
            f"menu:{menu.id}",
        ]
        assert _tokens(service.find("bread"))[:2] == [
            f"menu:{bread.id}",
            f"course:{rolls.id}",
        ]

    def test_nothing_found_says_how_words_are_found(
        self, service: SearchService, kitchen: Labelled
    ) -> None:
        found = service.find("stew")

        assert (found.things, found.total) == ((), 0)
        assert found.notes == (
            'No thing holds the words "stew": every word is looked for in a name '
            "or a key, and a card or a number is matched whole.",
        )


class TestTheAnswer:
    def test_no_words_are_refused(self, service: SearchService) -> None:
        with pytest.raises(ValidationException) as refused:
            service.find("  ")

        assert refused.value.message == (
            "Cannot find work because no words are given: a name, a card or a "
            'number, as in find_work("Scale the recipes").'
        )

    def test_as_of_the_collectors_last_walk_in_the_zone(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        walked = datetime(2026, 11, 19, 8, 0, tzinfo=UTC)
        session.add(models.Walk(ended_at=walked))
        session.flush()

        as_of = service.find("soup").as_of

        assert as_of == walked
        assert as_of is not None and as_of.tzinfo == ZONE

    def test_past_its_budget_it_cuts_the_things_from_the_last(
        self, session: DbSession, service: SearchService, kitchen: Labelled
    ) -> None:
        found = service.find("dinner")

        cut = capped(found, 100, lambda one: 40 + 50 * len(one.things))

        assert _tokens(cut) == [f"menu:{kitchen.menu.id}"]
        assert cut.cut == ("things: the last 1 of 2, past the answer's 100 bytes",)
