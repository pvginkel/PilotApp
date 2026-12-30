"""What holds for the list of badges and for that of conditions alike: who may send one, and
that what stands is what is saved, whenever Core ends."""

from collections.abc import Callable
from typing import Any

import pytest

from tests.support.channels import MARK, Json, Site
from tests.support.lists import a_condition
from tests.support.people import a_person
from tests.support.signing_core import PROJECTS, SigningCore, bearer, persons_token


@pytest.fixture(params=["badges", "conditions"])
def what(request: pytest.FixtureRequest) -> str:
    which: str = request.param
    return which


CHANNELS = {"badges": "core/badges/ada", "conditions": "core/conditions"}

NOTHING: Json = {"badges": {"entries": []}, "conditions": {"conditions": []}}
"""What a page reads where nothing stands."""


@pytest.fixture
def listed(committed_core: SigningCore, what: str) -> Json:
    """A list with one thing in it, and Ada, whom that of the badges is about."""
    ada = a_person("ada", 1)
    with committed_core.container.session_maker().begin() as session:
        session.add(ada)
        session.flush()
        badge = {"user_id": str(ada.id), "entry": "ships"}
    if what == "badges":
        return {"source": "projects/crew", "user_id": None, "badges": [badge]}
    return {"source": "projects/crew", "conditions": [a_condition()]}


class TestWhoSends:
    def test_an_app_does_by_its_own_client_and_nobody_else(
        self,
        committed_site: Site,
        committed_core: SigningCore,
        what: str,
        listed: Json,
    ) -> None:
        its_own = bearer(committed_core.services_token(client=PROJECTS))
        others = bearer(committed_core.services_token(client="the-ferry"))
        without_the_role = bearer(committed_core.services_token([], client=PROJECTS))
        a_person_ = bearer(persons_token(committed_core.signed_in()))

        for app, headers, status in (
            ("projects", {}, 401),
            ("projects", others, 403),
            ("projects", without_the_role, 403),
            ("projects", a_person_, 403),
            ("core", its_own, 403),
            ("ships", its_own, 404),
        ):
            answer = committed_site.send_list(what, listed, app=app, headers=headers)
            assert answer.status_code == status
        assert committed_site.read(what) == NOTHING[what]

        answer = committed_site.send_list(what, listed, headers=its_own)
        assert answer.status_code == 204
        assert committed_site.read(what) != NOTHING[what]

    def test_it_sends_none_of_another_apps_source(
        self, committed_site: Site, what: str, listed: Json
    ) -> None:
        answer = committed_site.send_list(what, listed | {"source": "ships/crew"})

        assert answer.status_code == 400
        assert "'ships/crew'" in answer.json()["error"]
        assert "begins with projects/" in answer.json()["error"]
        assert committed_site.read(what) == NOTHING[what]


class TestCoreEnds:
    def test_between_the_commit_of_a_list_and_the_word_of_it_and_no_page_misses_it(
        self,
        committed_site: Site,
        committed_core: SigningCore,
        make_signing_core: Callable[..., SigningCore],
        monkeypatch: pytest.MonkeyPatch,
        what: str,
        listed: Json,
    ) -> None:
        def end() -> None:
            committed_site.container.lifecycle_coordinator().shutdown()
            raise RuntimeError("Core has ended")

        with (
            monkeypatch.context() as patched,
            committed_site.page(CHANNELS[what]) as page,
        ):
            patched.setattr("app.run_after_commit_callbacks", end)
            assert committed_site.send_list(what, listed).status_code == 500

            assert page.rest() == []

        database: Any = committed_core.settings.database_url
        core = make_signing_core(database_url=database)
        core.container.auth_service().read_at_first()
        site = Site(core.url, core.app, core)
        with site.page(CHANNELS[what], MARK) as page:
            # It is there before the app has sent anything.
            standing = site.read(what)
            assert standing != NOTHING[what]

            assert site.send_list(what, listed).status_code == 204

            assert site.told(page) == []
            assert site.read(what) == standing

            emptied = listed | {what: []}
            assert site.send_list(what, emptied).status_code == 204
            assert len(site.told(page)) == 1
            assert site.read(what) == NOTHING[what]
