"""The list of conditions as an app sends it, by real calls, those that stand as a page
reads them, and when the pages are told. Who may send one, and what holds for either list,
is in `test_lists.py`, and how one is taken in `tests/services/test_conditions_service.py`."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from flask.testing import FlaskClient

from tests.support.channels import MARK, Json, Site
from tests.support.lists import TODAYS, a_condition, as_written

TOLD = {"type": "conditions_changed", "payload": {}, "channel": "core/conditions"}
"""What the pages are told, which says nothing of what is new."""

CONDITIONS = "/api/core/apps/projects/conditions"


def _list(*listed: Json, source: str = "projects/weather") -> Json:
    return {"source": source, "conditions": listed}


class TestSendConditions:
    def test_todays_four_are_read_as_todays_page_writes_them(
        self, committed_site: Site
    ) -> None:
        answer = committed_site.send_list("conditions", _list(*TODAYS))

        assert (answer.status_code, answer.content) == (204, b"")
        read = committed_site.read("conditions")["conditions"]
        assert [as_written(each) for each in read] == [
            {
                "icon": "server-off",
                "badge": "Controller unreachable since 30 Dec 09:12",
                "line": "The controller has been unreachable since 30 Dec 09:12. Nothing"
                " starts until it answers.",
                "button": None,
            },
            {
                "icon": "refresh-cw",
                "badge": "Pilot is updating since 30 Dec 10:40",
                "line": "Pilot is updating its store since 30 Dec 10:40. No chat answers"
                " and no job of Pilot’s starts until it is done; work items go on.",
                "button": None,
            },
            {
                "icon": "octagon-pause",
                "badge": "Halted at the week’s limit since 28 Dec 14:00",
                "line": "Work items have been halted at the week’s usage limit since 28 Dec"
                " 14:00. 92% of the week’s quota is used, as of 30 Dec 14:20. No work item"
                " starts until a reading puts it under the limit; chats and Pilot’s own"
                " jobs go on.",
                "button": (
                    "Go on to 97%",
                    "Work items go on until 97% of the week’s quota is used.",
                ),
            },
            {
                "icon": "hourglass",
                "badge": "Halted at the five-hour limit since 30 Dec 11:05",
                "line": "Work items have been halted at the five-hour usage limit since 30"
                " Dec 11:05. 100% of the five-hour window’s quota is used. Pilot has"
                " stopped every running work item, and none starts until a reading puts it"
                " under the limit; chats and Pilot’s own jobs go on.",
                "button": None,
            },
        ]
        assert [each["button"] and each["button"]["address"] for each in read] == [
            None,
            None,
            "/api/projects/ui/usage/overrule?kind=allowance",
            None,
        ]

    @pytest.mark.parametrize(
        "wrong",
        [
            {"icon": "ship-wheel"},
            {"key": " "},
            {"words": ""},
            {"title": None},
            {"detail": []},
            {"detail": [""]},
            {"detail": ["half of a character: \ud83d"]},
            {"detail": [{"at": "2026-12-30T14:20:00"}]},
            {"since": "2026-12-30T14:20:00"},
            {"weight": 1.5},
            {"button": {"words": "Sail", "address": "/api/projects/ui/sail"}},
        ],
        ids=[
            "an icon that core hasn't",
            "a blank key",
            "no words",
            "no title",
            "no detail",
            "an empty part",
            "a part that is no text",
            "a moment that can be any",
            "a since that can be any",
            "a weight that is no whole number",
            "a button that doesn't say what it does",
        ],
    )
    def test_one_that_cant_be_read_is_none(
        self, client: FlaskClient, wrong: Json
    ) -> None:
        good = a_condition("ice")
        assert client.put(CONDITIONS, json=_list(good)).status_code == 204

        answer = client.put(CONDITIONS, json=_list(a_condition(**wrong)))

        assert answer.status_code == 400
        assert f'"{next(iter(wrong))}"' in answer.get_data(as_text=True)
        assert _keys(client) == ["ice"]

    def test_one_that_is_refused_says_why_and_changes_nothing(
        self, committed_site: Site
    ) -> None:
        committed_site.send_list("conditions", _list(a_condition("ice")))
        button = {"words": "Sail", "does": "They sail.", "address": "/api/core/ui/sail"}

        with committed_site.page("core/conditions", MARK) as page:
            for given, why in (
                (_list(a_condition(), a_condition()), "the same one twice: 'fog'"),
                (_list(a_condition(button=button)), "'/api/core/ui/sail'"),
            ):
                answer = committed_site.send_list("conditions", given)

                assert answer.status_code == 400
                assert answer.json()["code"] == "VALIDATION_FAILED"
                assert why in answer.json()["error"]
            assert committed_site.told(page) == []
        assert [
            each["key"] for each in committed_site.read("conditions")["conditions"]
        ] == ["ice"]


class TestThePagesAreTold:
    def test_everybodys_and_only_where_something_changed(
        self, committed_site: Site
    ) -> None:
        fog, ice = a_condition("fog"), a_condition("ice")
        detail: list[Any] = ["Seen ", {"at": "2026-12-30T14:20:00+01:00"}, "."]
        in_utc: list[Any] = ["Seen ", {"at": "2026-12-30T13:20:00Z"}, "."]
        with (
            committed_site.page("core/conditions", MARK, request_id="ada") as adas,
            committed_site.page(
                "core/conditions", MARK, request_id="ben", subject="subject-ben"
            ) as bens,
        ):
            for listed, told in (
                ([fog, ice], [TOLD]),
                # As its app sends it again every few minutes, in whatever order.
                ([ice, fog], []),
                ([{**fog, "detail": detail}, ice], [TOLD]),
                ([{**fog, "detail": in_utc}, ice], []),
                ([{**fog, "detail": detail}], [TOLD]),
                ([], [TOLD]),
                ([], []),
            ):
                answer = committed_site.send_list("conditions", _list(*listed))
                assert answer.status_code == 204

                for page in (adas, bens):
                    assert committed_site.told(page) == told

    def test_a_page_that_reads_on_it_has_the_change(self, committed_site: Site) -> None:
        with (
            committed_site.page("core/conditions") as page,
            ThreadPoolExecutor() as app,
        ):
            for number in range(10):
                listed = _list(a_condition(words=f"Fog, {number}"))
                sent = app.submit(committed_site.send_list, "conditions", listed)

                assert page.event() == TOLD
                [read] = committed_site.read("conditions")["conditions"]
                assert read["words"] == f"Fog, {number}"
                assert sent.result().status_code == 204


class TestGetConditions:
    def test_each_has_a_number_of_its_own_that_stays(self, client: FlaskClient) -> None:
        for source in ("projects/weather", "projects/harbour"):
            client.put(CONDITIONS, json=_list(a_condition(), source=source))
        before = client.get("/api/core/ui/conditions").get_json()["conditions"]

        client.put(CONDITIONS, json=_list(a_condition(words="Thick fog")))

        after = client.get("/api/core/ui/conditions").get_json()["conditions"]
        assert [each["key"] for each in after] == ["fog", "fog"]
        assert len({each["id"] for each in after}) == 2
        assert [each["id"] for each in after] == [each["id"] for each in before]
        assert [each["words"] for each in after] == ["Thick fog", "Fog"]


def _keys(client: FlaskClient) -> list[str]:
    read = client.get("/api/core/ui/conditions").get_json()
    return [each["key"] for each in read["conditions"]]
