"""/api/projects/testing/permalink-reads: the hold on the reads of links (POST
/api/projects/ui/permalinks/read), set on the running app, for the specs that see the
page before a link's read answers."""

from collections.abc import Iterator

import pytest
from dependency_injector import providers
from flask import Flask
from flask.testing import FlaskClient

from app.services.container import ServiceContainer
from app.utils.read_hold import ReadHold

HOLD = "/api/projects/testing/permalink-reads"
READ = "/api/projects/ui/permalinks/read"


class _Counted(ReadHold):
    """A hold that counts the reads that waited on it."""

    def __init__(self) -> None:
        super().__init__()
        self.waited = 0

    def wait(self) -> None:
        self.waited += 1
        super().wait()


@pytest.fixture(autouse=True)
def _unheld(client: FlaskClient) -> Iterator[None]:
    """The session app's reads not held after the test."""
    yield
    assert client.put(HOLD, json={"held": False}).status_code == 200


class TestPutPermalinkReads:
    def test_held_the_hold_is_held_and_ended_it_is_not(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        response = client.put(HOLD, json={"held": True})

        assert response.status_code == 200
        assert response.get_json() == {"held": True}
        assert container.permalink_read_hold().held
        ended = client.put(HOLD, json={"held": False})
        assert ended.get_json() == {"held": False}
        assert not container.permalink_read_hold().held

    def test_a_read_of_links_waits_on_the_hold_before_it_reads(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        hold = _Counted()

        with container.permalink_read_hold.override(providers.Object(hold)):
            response = client.post(
                READ, json={"links": ["http://localhost:3500/projects/none"]}
            )

        assert response.status_code == 200
        assert hold.waited == 1

    @pytest.mark.parametrize("held", ["one", -1, None])
    def test_a_hold_not_true_or_false_is_refused(
        self, client: FlaskClient, container: ServiceContainer, held: object
    ) -> None:
        response = client.put(HOLD, json={"held": held})

        assert response.status_code == 400
        assert not container.permalink_read_hold().held

    def test_it_is_refused_in_production(
        self,
        app: Flask,
        client: FlaskClient,
        container: ServiceContainer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(app.container.config(), "flask_env", "production")

        response = client.put(HOLD, json={"held": True})

        assert response.status_code == 400
        monkeypatch.undo()
        assert not container.permalink_read_hold().held
