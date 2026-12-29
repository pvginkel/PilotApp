"""/api/projects/projects/head and /items: the project an address names and the index
of its items, as another program reads them (F150.8, D012)."""

import uuid
from datetime import UTC, datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.views import utc_time
from app.models import Environment, Item, Project, User
from app.services.container import ServiceContainer
from tests.api.projects.support import (
    BASE_URL,
    EXTERNAL_PROJECTS,
    PROJECTS,
    _adopted,
    _make,
    _run,
    _sign_in,
)
from tests.support.working_on import Camp

HEAD = f"{EXTERNAL_PROJECTS}/head"


@pytest.mark.usefixtures("person")
class TestGetProjectAtAddress:
    def test_a_slug_reads_its_projects_head(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _make(container, name="Bike log")
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": recipes.slug})

        assert response.status_code == 200
        assert response.get_json() == client.get(f"{PROJECTS}/{recipes.id}").get_json()
        assert response.get_json()["url"] == f"{BASE_URL}/projects/{recipes.slug}"
        assert response.get_json()["creator"]["handle"] == "ada"

    def test_an_id_reads_its_projects_head(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        recipes = _make(container, name="Recipe box")
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": str(recipes)})

        assert response.status_code == 200
        assert response.get_json()["id"] == str(recipes)

    def test_a_drafts_folder_reads_its_head(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        draft = session.get_one(Project, _make(container, state="draft"))
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": f"draft-{draft.number}"})

        assert response.status_code == 200
        body = response.get_json()
        assert (body["id"], body["address"], body["state"]) == (
            str(draft.id),
            f"draft-{draft.number}",
            "draft",
        )
        assert body["url"] == f"{BASE_URL}/projects/draft-{draft.number}"

    def test_a_link_reads_the_head_of_the_project_of_its_folder(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        """F185.5."""
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)

        response = client.get(
            HEAD, query_string={"address": f"{BASE_URL}/projects/{recipes.slug}/plan"}
        )

        assert response.status_code == 200
        assert response.get_json() == client.get(f"{PROJECTS}/{recipes.id}").get_json()

    def test_a_drafts_folder_goes_on_reading_its_project_once_created(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": f"draft-{recipes.number}"})

        assert response.status_code == 200
        body = response.get_json()
        assert (body["id"], body["address"]) == (str(recipes.id), recipes.slug)

    def test_an_adopted_projects_head_is_read(
        self, client: FlaskClient, container: ServiceContainer, service_user: User
    ) -> None:
        adopted = _adopted(container)
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": str(adopted)})

        assert response.status_code == 200
        body = response.get_json()
        assert (body["state"], body["archived"], body["name"]) == (
            "adopted",
            True,
            "The first menus",
        )
        assert (body["status"], body["members"], body["member"]) == (None, [], False)
        assert body["creator"] is None

    def test_an_archived_projects_head_is_read(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        album = session.get_one(
            Project, _make(container, name="Photo album", archived=True)
        )
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": album.slug})

        assert response.status_code == 200
        assert response.get_json()["archived"] is True

    @pytest.mark.parametrize(
        "address",
        [
            pytest.param("recipe-box", id="slug"),
            pytest.param("draft-999999", id="draft"),
            pytest.param(str(uuid.UUID(int=7)), id="id"),
        ],
    )
    def test_an_address_no_project_is_at_is_not_found(
        self, client: FlaskClient, container: ServiceContainer, address: str
    ) -> None:
        _make(container, name="Bike log")
        _sign_in(client)

        response = client.get(HEAD, query_string={"address": address})

        assert response.status_code == 404
        assert response.get_json()["error"] == f"Project {address} was not found"

    @pytest.mark.parametrize("query", [{}, {"address": ""}])
    def test_no_address_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        _sign_in(client)

        assert client.get(HEAD, query_string=query).status_code == 400

    def test_without_editor_it_is_refused(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client, roles=())

        response = client.get(HEAD, query_string={"address": recipes.slug})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(HEAD, query_string={"address": "recipe-box"})

        assert response.status_code == 401


ITEMS = f"{EXTERNAL_PROJECTS}/items"


@pytest.mark.usefixtures("person")
class TestListItemsAtAddress:
    def test_the_open_items_are_indexed_in_seq_order(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        recipes = session.get_one(
            Project,
            _make(
                container,
                name="Recipe box",
                open_items=2,
                environment_id=environment.id,
            ),
        )
        opening, first, second = session.scalars(
            select(Item).where(Item.project_id == recipes.id).order_by(Item.seq)
        )
        first.urgent = True
        first.for_user_id = recipes.created_by_user_id
        second.done_at = datetime.now(UTC)
        second.done_cause_code = "marked"
        session.flush()
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": recipes.slug})

        assert response.status_code == 200
        assert response.get_json() == {
            "items": [
                {
                    "seq": 1,
                    "kind": "opening",
                    "title": "Recipe box",
                    "path": f"{recipes.slug}/items/1-recipe-box.md",
                    "created_at": utc_time(opening.created_at),
                    "done_cause": None,
                    "for_handle": None,
                    "urgent": False,
                    "folded": False,
                    "awaiting_read": False,
                    "pilots_work": None,
                },
                {
                    "seq": 2,
                    "kind": "notice",
                    "title": "Notice 1",
                    "path": f"{recipes.slug}/items/2-notice-1.md",
                    "created_at": utc_time(first.created_at),
                    "done_cause": None,
                    "for_handle": "ada",
                    "urgent": True,
                    "folded": False,
                    "awaiting_read": False,
                    "pilots_work": None,
                },
            ]
        }

    def test_open_false_indexes_every_item(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=1, environment_id=environment.id
        )
        notice = session.scalars(
            select(Item).where(Item.project_id == recipes, Item.seq == 2)
        ).one()
        notice.done_at = datetime.now(UTC)
        notice.done_cause_code = "marked"
        session.flush()
        _sign_in(client)

        opened = client.get(ITEMS, query_string={"address": str(recipes)})
        every = client.get(
            ITEMS, query_string={"address": str(recipes), "open": "false"}
        )

        assert [item["seq"] for item in opened.get_json()["items"]] == [1]
        assert [
            (item["seq"], item["done_cause"]) for item in every.get_json()["items"]
        ] == [(1, None), (2, "marked")]

    def test_a_kind_indexes_its_items_alone(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        environment: Environment,
    ) -> None:
        recipes = _make(
            container, name="Recipe box", open_items=2, environment_id=environment.id
        )
        _sign_in(client)

        notices = client.get(
            ITEMS, query_string={"address": str(recipes), "kind": "notice"}
        )
        waits = client.get(
            ITEMS, query_string={"address": str(recipes), "kind": "card_wait"}
        )

        assert [item["seq"] for item in notices.get_json()["items"]] == [2, 3]
        assert (waits.status_code, waits.get_json()) == (200, {"items": []})

    def test_each_row_says_its_fold_read_and_pilots_work_as_the_timeline_does(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        """F12.3, F85.1, F13.7: at the same moment as the timeline's entry,
        so that a client picks what asks something of a person from the
        index alone."""
        camp = Camp(container, session)
        run = camp.worker()
        survey = camp.registered(run, read=False)
        lake = camp.own("notice", "The lake", "# The lake\n\nIt froze over.\n")
        container.record_service().fold(camp.project, lake, True)
        _sign_in(client)

        index = client.get(
            ITEMS, query_string={"address": camp.project.slug, "open": "false"}
        ).get_json()["items"]
        timeline = client.get(f"{PROJECTS}/{camp.project.id}/timeline").get_json()

        assert {
            row["seq"]: (row["folded"], row["awaiting_read"], row["pilots_work"])
            for row in index
        } == {
            entry["seq"]: (
                entry["folded"],
                entry["awaiting_read"],
                entry["pilots_work"],
            )
            for entry in timeline["items"]
        }
        rows = {row["seq"]: row for row in index}
        assert (rows[lake.seq]["folded"], rows[lake.seq]["pilots_work"]) == (True, None)
        assert rows[survey.seq]["awaiting_read"] is True
        assert rows[survey.seq]["pilots_work"] == {
            "doing": "awaiting_run",
            "work": {"id": str(run.id), "title": "Building the camp"},
            "pulse": False,
            "asked_in": None,
        }

    def test_a_drafts_folder_names_it_and_starts_its_paths(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        session: Session,
        environment: Environment,
    ) -> None:
        draft = session.get_one(Project, _make(container, state="draft"))
        run = _run(session, draft, environment)
        container.document_service().bear_item(draft, "notice", "The palette", run)
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": f"draft-{draft.number}"})

        assert response.status_code == 200
        assert [item["path"] for item in response.get_json()["items"]] == [
            f"draft-{draft.number}/items/1-the-palette.md"
        ]

    def test_a_link_names_the_project_of_its_folder(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        """F185.5: its paths start from the project's folder as it is now."""
        recipes = session.get_one(Project, _make(container, name="Recipe box"))
        _sign_in(client)
        link = f"{BASE_URL}/projects/draft-{recipes.number}/items/1"

        response = client.get(ITEMS, query_string={"address": link})

        assert response.status_code == 200
        assert response.get_json() == (
            client.get(ITEMS, query_string={"address": recipes.slug}).get_json()
        )
        assert [item["kind"] for item in response.get_json()["items"]] == ["opening"]

    def test_an_archived_projects_items_are_indexed(
        self, client: FlaskClient, container: ServiceContainer, session: Session
    ) -> None:
        album = session.get_one(
            Project,
            _make(container, name="Photo album", state="finished", archived=True),
        )
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": album.slug})

        assert response.status_code == 200
        assert [item["kind"] for item in response.get_json()["items"]] == ["opening"]

    def test_an_address_no_project_is_at_is_not_found(
        self, client: FlaskClient
    ) -> None:
        _sign_in(client)

        response = client.get(ITEMS, query_string={"address": "bike-log"})

        assert response.status_code == 404
        assert response.get_json()["error"] == "Project bike-log was not found"

    @pytest.mark.parametrize(
        "query",
        [
            {},
            {"address": ""},
            {"address": "recipe-box", "open": "maybe"},
            {"address": "recipe-box", "kind": "memo"},
        ],
    )
    def test_no_address_or_a_value_that_is_none_of_its_own_is_refused(
        self, client: FlaskClient, query: dict[str, str]
    ) -> None:
        _sign_in(client)

        assert client.get(ITEMS, query_string=query).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _sign_in(client, roles=())

        response = client.get(ITEMS, query_string={"address": "recipe-box"})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.get(ITEMS, query_string={"address": "recipe-box"})

        assert response.status_code == 401
