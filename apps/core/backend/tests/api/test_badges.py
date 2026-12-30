"""The list of badges as an app sends it, by real calls, the dots as a page reads them, and
whose pages are told. Who may send one, and what holds for either list, is in
`test_lists.py`, and how one is taken in `tests/services/test_badges_service.py`."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from flask.testing import FlaskClient

from tests.support.channels import MARK, Json, Site
from tests.support.people import a_person, a_service_user

CREW = "projects/crew"


@pytest.fixture
def people(committed_site: Site) -> dict[str, UUID]:
    """Ada and Ben, each with their id."""
    people = [a_person("ada", 1), a_person("ben", 2)]
    with committed_site.container.session_maker().begin() as session:
        session.add_all(people)
        session.flush()
        return {person.handle: person.id for person in people}


def _list(
    *listed: tuple[UUID, str], source: str = CREW, of: UUID | None = None
) -> Json:
    return {
        "source": source,
        "user_id": None if of is None else str(of),
        "badges": [{"user_id": str(user), "entry": entry} for user, entry in listed],
    }


def _told(handle: str) -> Json:
    """What the pages of a person are told, which says nothing of what is new."""
    return {"type": "badges_changed", "payload": {}, "channel": f"core/badges/{handle}"}


class TestSendBadges:
    def test_each_person_reads_their_own_dots(
        self, committed_site: Site, people: dict[str, UUID]
    ) -> None:
        ada, ben = people["ada"], people["ben"]

        for given in (
            _list((ada, "ships"), (ada, "harbour"), (ben, "ships")),
            _list((ada, "ships"), source="projects/cargo"),
            _list((ben, "sea"), of=ben),
        ):
            answer = committed_site.send_list("badges", given)
            assert (answer.status_code, answer.content) == (204, b"")

        assert committed_site.read("badges", "subject-ada") == {
            "entries": ["harbour", "ships"]
        }
        assert committed_site.read("badges", "subject-ben") == {"entries": ["sea"]}
        assert committed_site.read("badges", "subject-cleo") == {"entries": []}

    def test_one_that_is_refused_says_whom_it_is_about_and_changes_nothing(
        self, committed_site: Site, people: dict[str, UUID]
    ) -> None:
        ada, nobody = people["ada"], uuid4()
        committed_site.send_list("badges", _list((ada, "ships")))

        with committed_site.page("core/badges/ada", MARK) as page:
            for given in (
                _list((ada, "sea"), (nobody, "sea")),
                _list((nobody, "sea"), (ada, "sea"), of=nobody),
                _list((ada, "sea"), source="projects/cargo") | {"user_id": str(nobody)},
            ):
                answer = committed_site.send_list("badges", given)

                assert answer.status_code == 400
                assert answer.json()["code"] == "VALIDATION_FAILED"
                assert str(nobody) in answer.json()["error"]
            assert committed_site.told(page) == []
        assert committed_site.read("badges") == {"entries": ["ships"]}

    @pytest.mark.parametrize(
        "wrong",
        [
            {"user_id": None, "badges": []},
            {"source": CREW, "badges": []},
            {"source": CREW, "user_id": None},
            {"source": CREW, "user_id": "ada", "badges": []},
            {**_list((uuid4(), " "))},
            {**_list((uuid4(), "half of a character: \ud83d"))},
            {"source": f"{CREW} \ud83d", "user_id": None, "badges": []},
        ],
        ids=[
            "no source",
            "nothing of whom it is about",
            "no list",
            "a handle",
            "a blank entry",
            "an entry that is no text",
            "a source that is none",
        ],
    )
    def test_one_that_cant_be_read_is_none(
        self, client: FlaskClient, wrong: Json
    ) -> None:
        answer = client.put("/api/core/apps/projects/badges", json=wrong)

        assert answer.status_code == 400


class TestThePagesAreTold:
    def test_those_of_each_person_whose_badges_changed_and_of_nobody_else(
        self, committed_site: Site, people: dict[str, UUID]
    ) -> None:
        ada, ben = people["ada"], people["ben"]
        committed_site.send_list("badges", _list((ada, "ships"), (ben, "ships")))

        with (
            committed_site.page("core/badges/ada", MARK, request_id="ada") as adas,
            committed_site.page("core/badges/ben", MARK, request_id="ben") as bens,
        ):
            for given, whose in (
                # As its app sends it again every few minutes.
                (_list((ben, "ships"), (ada, "ships")), set()),
                (_list((ada, "ships"), (ada, "sea"), (ben, "ships")), {"ada"}),
                (_list((ada, "sea")), {"ada", "ben"}),
                (_list((ada, "sea"), of=ada), set()),
                (_list(of=ben), set()),
                (_list((ben, "ships"), of=ben), {"ben"}),
                (_list(), {"ada", "ben"}),
                (_list(), set()),
            ):
                assert committed_site.send_list("badges", given).status_code == 204

                # Each is told once, however many of their badges it is.
                for handle, page in (("ada", adas), ("ben", bens)):
                    expected = [_told(handle)] if handle in whose else []
                    assert committed_site.told(page) == expected

    def test_a_page_that_reads_on_it_has_the_change(
        self, committed_site: Site, people: dict[str, UUID]
    ) -> None:
        with (
            committed_site.page("core/badges/ada") as page,
            ThreadPoolExecutor() as app,
        ):
            for number in range(10):
                listed = _list((people["ada"], f"ship-{number}"))
                sent = app.submit(committed_site.send_list, "badges", listed)

                assert page.event() == _told("ada")
                assert committed_site.read("badges") == {"entries": [f"ship-{number}"]}
                assert sent.result().status_code == 204


class TestGetBadges:
    def test_a_service_user_has_none(self, committed_site: Site) -> None:
        with committed_site.container.session_maker().begin() as session:
            session.add(a_service_user("ferry"))

        assert committed_site.read("badges", "subject-ferry") == {"entries": []}
