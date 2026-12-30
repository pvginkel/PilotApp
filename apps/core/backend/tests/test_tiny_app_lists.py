"""The sending of the lists of what stands now, `pilot_core_client.list_sender`, on the real
Core, from the backend of the tiny app of these tests to its page. What Core makes of a list
is in `api/test_badges.py`, `api/test_conditions.py` and `api/test_lists.py`, and when one is
sent in the package's own suite."""

import logging
import time
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from flask import Flask

from app.models import User
from app.services.sources_service import SourcesService
from tests.support.channels import MARK, Site
from tests.support.lists import a_condition
from tests.support.people import a_person, a_service_user
from tests.support.servers import until
from tests.support.signing_core import SigningCore
from tests.support.tiny_app import ENTRY, ItsCore, TinyApp

type MakeTinyApp = Callable[..., TinyApp]


@pytest.fixture
def people(its_core: ItsCore) -> dict[str, UUID]:
    """Those that Core knows, by their handles."""
    users: list[User] = [a_person("ada", 1), a_person("ben", 2), a_service_user()]
    with its_core.core.container.session_maker().begin() as session:
        session.add_all(users)
        session.flush()
        return {user.handle: user.id for user in users}


@pytest.fixture
def its_log(caplog: pytest.LogCaptureFixture) -> Callable[[], list[str]]:
    """What the sending has said in the app's log."""
    caplog.set_level(logging.INFO)
    return lambda: [
        record.getMessage()
        for record in list(caplog.records)
        if record.name == "pilot_core_client.list_sender"
    ]


def _dots(site: Site, handle: str) -> list[str]:
    """The entries that have a dot for somebody."""
    dots: list[str] = site.read("badges", f"subject-{handle}")["entries"]
    return dots


def _weather(site: Site) -> list[str]:
    """The keys of the conditions that stand."""
    return [each["key"] for each in site.read("conditions")["conditions"]]


class TestWhatStands:
    def test_core_has_it_from_the_start_and_after_each_change_and_the_page_is_told(
        self, its_core: ItsCore, make_tiny_app: MakeTinyApp, people: dict[str, UUID]
    ) -> None:
        site = its_core.site
        tiny = make_tiny_app()
        tiny.messages.add(people["ada"])
        tiny.have_weather(a_condition("fog"))
        with site.page("core/conditions", "core/badges/ada", "core/badges/ben") as page:
            tiny.badges.start()
            assert page.event()["channel"] == "core/badges/ada"
            tiny.conditions.start()
            assert page.event()["channel"] == "core/conditions"
            assert (_dots(site, "ada"), _dots(site, "ben")) == ([ENTRY], [])
            assert _weather(site) == ["fog"]

            tiny.leave_a_message(people["ben"])
            assert page.event()["channel"] == "core/badges/ben"
            assert (_dots(site, "ada"), _dots(site, "ben")) == ([ENTRY], [ENTRY])

            tiny.take_a_message(people["ada"])
            assert page.event()["channel"] == "core/badges/ada"
            assert (_dots(site, "ada"), _dots(site, "ben")) == ([], [ENTRY])

            tiny.have_weather()
            assert page.event()["channel"] == "core/conditions"
            assert _weather(site) == []

    def test_where_nobody_signs_in_it_goes_without_a_token(
        self, committed_app: Flask, make_signing_core: Callable[..., SigningCore]
    ) -> None:
        its_core = ItsCore(
            make_signing_core,
            committed_app.config["SQLALCHEMY_DATABASE_URI"],
            oidc_enabled=False,
        )
        with TinyApp(its_core.core.url, signs_in=False) as tiny:
            tiny.have_weather(a_condition("fog"))

            until(lambda: _weather(its_core.site) == ["fog"])

    def test_what_changes_while_a_call_is_under_way_is_what_core_has_at_the_end(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        people: dict[str, UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        tiny = make_tiny_app()
        ada, ben = people["ada"], people["ben"]
        changes = [
            lambda: tiny.leave_a_message(ada),
            lambda: tiny.leave_a_message(ben),
            lambda: tiny.take_a_message(ada),
            # Of everybody at once.
            lambda: (tiny.messages.clear(), tiny.badges.changed()),
            lambda: tiny.leave_a_message(ben),
            lambda: tiny.leave_a_message(ada),
            lambda: tiny.take_a_message(ben),
        ]
        calls = 0
        take = SourcesService.take

        def change_and_take(self: SourcesService, *asked: Any) -> Any:
            # Core has the list by now, and takes it once the app has another one.
            nonlocal calls
            calls += 1
            if changes:
                changes.pop(0)()
            time.sleep(0.01)
            return take(self, *asked)

        monkeypatch.setattr(SourcesService, "take", change_and_take)
        tiny.badges.start()

        site = its_core.site
        until(
            lambda: (
                not changes
                and (_dots(site, "ada"), _dots(site, "ben")) == ([ENTRY], [])
            )
        )
        time.sleep(0.1)
        assert (_dots(site, "ada"), _dots(site, "ben")) == ([ENTRY], [])
        assert calls == 8


class TestWhileCoreIsAway:
    def test_the_app_starts_and_goes_on_and_core_then_has_what_stands_by_then(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        people: dict[str, UUID],
        its_log: Callable[[], list[str]],
    ) -> None:
        its_core.end()
        tiny = make_tiny_app()
        tiny.start()
        until(lambda: len(its_log()) == 2)
        tiny.leave_a_message(people["ada"])
        tiny.leave_a_message(people["ben"])
        tiny.have_weather(a_condition("fog"), a_condition("storm"))
        tiny.take_a_message(people["ada"])
        tiny.have_weather(a_condition("storm"))
        time.sleep(0.2)

        its_core.come_back()

        site = its_core.site
        until(lambda: _dots(site, "ben") == [ENTRY] and _weather(site) == ["storm"])
        assert _dots(site, "ada") == []
        until(lambda: len(its_log()) == 4)
        assert sorted(line.partition(": ")[0] for line in its_log()) == [
            "The list of harbour/messages is sent again",
            "The list of harbour/messages isn't sent",
            "The list of harbour/weather is sent again",
            "The list of harbour/weather isn't sent",
        ]

    def test_a_core_that_ends_and_comes_back_has_it_still_and_hears_what_changed(
        self, its_core: ItsCore, make_tiny_app: MakeTinyApp, people: dict[str, UUID]
    ) -> None:
        tiny = make_tiny_app()
        tiny.leave_a_message(people["ada"])
        tiny.have_weather(a_condition("fog"))
        tiny.start()
        until(lambda: _weather(its_core.site) == ["fog"])
        until(lambda: _dots(its_core.site, "ada") == [ENTRY])

        its_core.end()
        its_core.come_back()
        # Nothing has changed, so the app has sent nothing.
        assert _weather(its_core.site) == ["fog"]
        assert _dots(its_core.site, "ada") == [ENTRY]

        its_core.end()
        tiny.take_a_message(people["ada"])
        tiny.have_weather()
        its_core.come_back()

        until(lambda: _weather(its_core.site) == [])
        until(lambda: _dots(its_core.site, "ada") == [])


class TestWhatTheAppDoesWrong:
    @pytest.mark.parametrize("who", ["nobody whom Core knows", "ferry"])
    def test_a_list_for_somebody_who_can_have_none_is_refused_whole(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        people: dict[str, UUID],
        its_log: Callable[[], list[str]],
        who: str,
    ) -> None:
        site = its_core.site
        tiny = make_tiny_app()
        tiny.leave_a_message(people["ada"])
        tiny.badges.start()
        until(lambda: _dots(site, "ada") == [ENTRY])

        wrong = people.get(who, uuid4())
        tiny.messages = {people["ben"], wrong}
        tiny.badges.changed()
        until(lambda: its_log() != [])

        # In Core's words, with whom it is about, and not again at once.
        time.sleep(0.2)
        [refused] = its_log()
        assert refused.startswith(
            "Core refuses the list of harbour/messages: VALIDATION_FAILED: Cannot take the"
            " badges of the source 'harbour/messages' because"
        )
        assert str(wrong) in refused
        assert (_dots(site, "ada"), _dots(site, "ben")) == ([ENTRY], [])

        tiny.messages.remove(wrong)
        tiny.badges.changed()
        until(lambda: _dots(site, "ben") == [ENTRY])
        assert _dots(site, "ada") == []

    def test_a_list_of_another_apps_source_is_refused(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
    ) -> None:
        tiny = make_tiny_app(source="lighthouse")
        tiny.have_weather(a_condition("fog"))
        with its_core.site.page("core/conditions", MARK) as page:
            tiny.start()
            until(lambda: len(its_log()) == 2)

            for line in its_log():
                assert "begins with harbour/ and goes on behind it" in line
            assert its_core.site.told(page) == []
        assert _weather(its_core.site) == []

    def test_what_it_cant_read_itself_leaves_core_with_what_it_had(
        self,
        its_core: ItsCore,
        make_tiny_app: MakeTinyApp,
        its_log: Callable[[], list[str]],
    ) -> None:
        site = its_core.site
        tiny = make_tiny_app(every=0.05)
        tiny.have_weather(a_condition("fog"))
        tiny.conditions.start()
        until(lambda: _weather(site) == ["fog"])
        weather = tiny.weather

        del tiny.weather
        until(lambda: its_log() != [])
        time.sleep(0.2)
        assert _weather(site) == ["fog"]
        assert "AttributeError" in its_log()[0]

        tiny.weather = weather
        until(lambda: len(its_log()) == 2)
        assert _weather(site) == ["fog"]
