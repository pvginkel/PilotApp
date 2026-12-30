"""A project's items as a service reads them, beside what the old set of tools says of the
same record."""

from datetime import UTC, datetime
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app.engine.views import utc_time
from app.models import Item, User
from app.services.container import ServiceContainer
from pilot_mcp.api_projects import Items, ListedItem
from tests.api.external.support import (
    NOBODY,
    answer_of,
    answered,
    old_tools,
    refused,
)
from tests.api.projects.support import BASE_URL
from tests.support.core import RunningCore
from tests.support.working_on import Camp

ITEMS = "/api/projects/project-items"

LAKE = "# The lake\n\nIt froze over.\n"

SURVEY = """---
title: The survey
---

```question id=Q1
```

```question id=Q2
```
"""


def _items(client: FlaskClient, **asked: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = answered(client, ITEMS, **asked)["items"]
    return items


@pytest.fixture
def camp(container: ServiceContainer, session: Session, person: User) -> Camp:
    """A project with an item of most kinds, the first notice of them done."""
    camp = Camp(container, session)
    run = camp.worker()
    camp.registered(run, read=False)
    camp.registered(run, SURVEY)
    lake = camp.own("notice", "The lake", LAKE)
    question = camp.own("question", "Which lake?", "```question id=Q1\n```\n")
    question.for_user_id, question.urgent = person.id, True
    camp.wait(run)
    done = session.get_one(Item, lake.id)
    done.done_at, done.done_cause_code = datetime.now(UTC), "marked"
    session.commit()
    return camp


class TestListItems:
    def test_the_open_ones(self, client: FlaskClient, camp: Camp) -> None:
        page = f"{BASE_URL}/projects/{camp.project.slug}"
        made = {
            item.seq: item
            for item in camp.session.query(Item).filter_by(project_id=camp.project.id)
        }

        items = _items(client, project=camp.project.slug)

        assert [
            (item["number"], item["kind"], item["title"], item["link"], item["path"])
            for item in items
        ] == [
            (
                1,
                "opening",
                "Camp",
                f"{page}/items/1-camp",
                f"{camp.project.slug}/items/1-camp.md",
            ),
            (
                2,
                "work",
                "Building the camp",
                f"{page}/items/2-building-the-camp",
                None,
            ),
            # Pilot has still to read it, so that it has no file.
            (3, "review", None, f"{page}/inbox/3-1", None),
            (
                4,
                "document",
                "The survey",
                f"{page}/inbox/4-2",
                f"{camp.project.slug}/inbox/4-2.md",
            ),
            (
                6,
                "question",
                "Which lake?",
                f"{page}/items/6-which-lake",
                f"{camp.project.slug}/items/6-which-lake.md",
            ),
            (
                7,
                "timed_wait",
                "The site opens",
                f"{page}/items/7-the-site-opens",
                None,
            ),
        ]
        assert items[4] == {
            "id": str(made[6].id),
            "link": f"{page}/items/6-which-lake",
            "number": 6,
            "kind": "question",
            "title": "Which lake?",
            "path": f"{camp.project.slug}/items/6-which-lake.md",
            "created_at": utc_time(made[6].created_at),
            "done_cause": None,
            "person": "ada",
            "urgent": True,
        }

    def test_every_one_with_how_it_was_done(
        self, client: FlaskClient, camp: Camp
    ) -> None:
        items = _items(client, project=camp.project.id, open_only="false")

        assert [item["number"] for item in items] == [1, 2, 3, 4, 5, 6, 7]
        assert [item["done_cause"] for item in items] == [
            "marked" if item["number"] == 5 else None for item in items
        ]

    def test_those_of_one_kind(self, client: FlaskClient, camp: Camp) -> None:
        def numbers(**asked: str) -> list[int]:
            return [
                item["number"]
                for item in _items(client, project=camp.project.slug, **asked)
            ]

        assert numbers(kind="document") == [4]
        assert numbers(kind="notice") == []
        assert numbers(kind="notice", open_only="false") == [5]

    def test_nothing_of_a_text_is_in_it(self, client: FlaskClient, camp: Camp) -> None:
        answer = client.get(
            ITEMS, query_string={"project": camp.project.slug, "open_only": "false"}
        )

        assert "froze" not in answer.get_data(as_text=True)

    @pytest.mark.parametrize("open_only", [True, False], ids=["open", "all"])
    @pytest.mark.parametrize("kind", [None, "document"])
    def test_all_that_the_old_tool_says_can_be_said_from_it(
        self,
        client: FlaskClient,
        core: RunningCore,
        camp: Camp,
        open_only: bool,
        kind: Any,
    ) -> None:
        todays = answer_of(
            old_tools(client, core).list_items(
                NOBODY,
                camp.project.slug or "",
                open_only=open_only,
                kind=kind,
                offset=0,
                limit=100,
            )
        )

        asked = {"open_only": open_only} | ({} if kind is None else {"kind": kind})
        items = _items(client, project=camp.project.slug, **asked)

        assert todays == Items(
            items=[
                ListedItem(
                    seq=item["number"],
                    kind=item["kind"],
                    title=item["title"],
                    path=item["path"],
                    created_at=item["created_at"],
                    done_cause=item["done_cause"],
                    for_=item["person"],
                    urgent=item["urgent"],
                )
                for item in items
            ],
            total_count=len(items),
            limit_hit=False,
        )
        assert items

    def test_what_it_gives_names_things_to_the_next_call(
        self, client: FlaskClient, camp: Camp
    ) -> None:
        items = _items(client, project=camp.project.slug, open_only="false")

        links = [item["link"] for item in items]
        named = camp.container.permalink_service().named(links)
        assert [
            each.thing and each.thing.item and (each.link, str(each.thing.item.id))
            for each in named
        ] == [(item["link"], item["id"]) for item in items]
        # Any of them names its project too.
        for link in links:
            assert _items(client, project=link, open_only="false") == items
        (run,) = (item for item in items if item["kind"] == "work")
        for asked in (
            {"link": run["link"]},
            {"project": camp.project.slug, "number": run["number"]},
        ):
            assert (
                answered(client, "/api/projects/work-item", **asked)["id"]
                == (run["id"])
            )
        paths = {item["path"] for item in items if item["path"] is not None}
        assert paths <= set(camp.container.every_tree_service().paths())

    def test_two_services_get_the_same(
        self,
        oidc_client: FlaskClient,
        core: RunningCore,
        camp: Camp,
        service_user: User,
    ) -> None:
        """One of them with no User that stands for it."""
        camp.session.commit()

        fleets, ferrys = (
            oidc_client.get(
                ITEMS,
                query_string={"project": camp.project.slug},
                headers={"Authorization": f"Bearer {core.service_token(service)}"},
            )
            for service in ("subject-fleet", "the-ferry")
        )

        assert fleets.status_code == 200
        assert fleets.get_json() == ferrys.get_json()


class TestWhatIsRefused:
    def test_a_project_that_is_not_there(self, client: FlaskClient) -> None:
        assert refused(client, ITEMS, project="harbour") == (
            404,
            "RECORD_NOT_FOUND",
            "Project harbour was not found",
        )

    @pytest.mark.parametrize(
        ("asked", "words"),
        [
            ({}, "project: Field required"),
            (
                {"project": "camp", "open_only": "maybe"},
                "open_only: Input should be a valid boolean, unable to interpret input",
            ),
            (
                {"project": "camp", "kind": "memo"},
                "kind: 'memo' is no kind of item. There are opening, decision,"
                " confirmation, question, action, notice, document, review,"
                " archive_question, work, card_wait, timed_wait, debrief_notice",
            ),
        ],
    )
    def test_a_value_that_it_does_not_take(
        self, client: FlaskClient, asked: dict[str, str], words: str
    ) -> None:
        assert refused(client, ITEMS, **asked) == (400, "VALIDATION_FAILED", words)
