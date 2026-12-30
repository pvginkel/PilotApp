"""/api/projects/ui/quota-overrules: a person's overrule of the week's usage halt, the
gold bar's button, and one made ahead of it and taken back, the usage ring's popover's
(F135.2, F135.11; DB Quota Overrule)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import QuotaOverrule, UsageReading, User, WindowShare
from app.models.reference import UsageWindow
from app.services.container import ServiceContainer
from app.services.sse_connection_manager import SSEConnectionManager
from app.services.usage_halts import UsageWatcher
from app.services.usage_service import UsageService
from tests.support.sign_in import sign_in
from tests.support.supervisor import Supervise
from tests.support.unrouted_requests import UnroutedRequests

OVERRULES = "/api/projects/ui/quota-overrules"

TAKEN_AT = datetime(2026, 10, 6, 18, tzinfo=UTC)


def _week(session: Session, share: float) -> None:
    reading = UsageReading(taken_at=TAKEN_AT, received_at=TAKEN_AT, stale=False)
    session.add(reading)
    session.flush()
    session.add(
        WindowShare(
            reading_id=reading.id,
            window_code=UsageWindow.SEVEN_DAY,
            share=share,
            resets_at=TAKEN_AT + timedelta(days=1),
        )
    )
    session.flush()


def _sign_in(
    client: FlaskClient,
    subject: str = "subject-ada",
    roles: tuple[str, ...] = ("editor",),
) -> None:
    sign_in(client, subject, roles=roles, name="Ada Example")


class _Watcher:
    """The usage watcher, as an overrule made or taken back calls it once
    committed."""

    def __init__(self) -> None:
        self.overruled_calls = 0
        self.preapproved_calls = 0

    def overruled(self) -> None:
        self.overruled_calls += 1

    def preapproved(self) -> None:
        self.preapproved_calls += 1


class _Gate:
    """The session start, as the watcher asks it again and for the nudges
    owed."""

    def __init__(self) -> None:
        self.released = 0
        self.nudged = 0

    def release_held(self) -> None:
        self.released += 1

    def send_nudges(self) -> None:
        self.nudged += 1


@pytest.fixture
def watcher(container: ServiceContainer) -> _Watcher:
    watcher = _Watcher()
    container.usage_watcher.override(providers.Object(watcher))
    return watcher


class TestMakeQuotaOverrule:
    def test_the_allowance_is_made_and_the_weeks_halt_lifts(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.91)
        _sign_in(client)

        response = client.post(OVERRULES, json={"kind": "allowance"})

        assert response.status_code == 201
        body = response.get_json()
        assert body == {
            "id": body["id"],
            "kind": "allowance",
            "target": 0.96,
            "made_at": body["made_at"],
        }
        assert client.get("/api/projects/ui/conditions").get_json() == {
            "conditions": []
        }
        assert watcher.overruled_calls == 1

    def test_once_committed_every_persons_connections_hear_the_halt_lift(
        self,
        client: FlaskClient,
        container: ServiceContainer,
        supervise: Supervise,
        session: Session,
        person: User,
    ) -> None:
        # The watcher itself, among the request's after-commit callbacks.
        gate = _Gate()
        container.session_start_service.override(providers.Object(gate))
        container.usage_watcher.override(
            providers.Object(
                UsageWatcher(
                    container=container,
                    supervisor=supervise(container)[0],
                    usage_service=UsageService(container=container),
                    usage_halts=container.usage_halts(),
                )
            )
        )
        _week(session, 0.91)
        _sign_in(client)
        manager: SSEConnectionManager = container.sse_connection_manager()
        assert person.subject is not None
        connection = manager.on_connect("ada-1", person.subject)
        try:
            response = client.post(OVERRULES, json={"kind": "allowance"})

            frame = connection.next_frame(timeout=0)
        finally:
            manager.on_disconnect(connection)

        assert response.status_code == 201
        assert frame is not None
        assert json.loads(frame.removeprefix("data: "))["payload"] == {"conditions": []}
        assert (gate.released, gate.nudged) == (1, 1)

    def test_run_out_at_the_second_limit_has_no_target(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.98)
        _sign_in(client)

        response = client.post(OVERRULES, json={"kind": "run_out"})

        assert response.status_code == 201
        assert (response.get_json()["kind"], response.get_json()["target"]) == (
            "run_out",
            None,
        )

    def test_while_the_weeks_halt_does_not_hold_it_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.5)
        _sign_in(client)

        response = client.post(OVERRULES, json={"kind": "allowance"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot add the week's allowance because the week's halt does not hold"
        )
        assert watcher.overruled_calls == 0

    def test_while_another_holds_it_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.91)
        _sign_in(client)
        client.post(OVERRULES, json={"kind": "allowance"})

        response = client.post(OVERRULES, json={"kind": "allowance"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot add the week's allowance because an overrule holds already"
        )

    def test_the_kind_the_halt_does_not_offer_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.91)
        _sign_in(client)

        response = client.post(OVERRULES, json={"kind": "run_out"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot run out the week's quota because the week's share is under the "
            "second limit, where the allowance is offered"
        )

    def test_at_the_wall_it_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 1.0)
        _sign_in(client)

        response = client.post(OVERRULES, json={"kind": "run_out"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot run out the week's quota because the week's share is at the "
            "wall, where no overrule is offered"
        )

    def test_a_caller_without_a_handle_is_a_conflict(
        self, client: FlaskClient, session: Session, watcher: _Watcher
    ) -> None:
        _week(session, 0.91)
        _sign_in(client, subject="subject-newcomer")

        response = client.post(OVERRULES, json={"kind": "allowance"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot add the week's allowance because you have not chosen your "
            "handle yet"
        )

    @pytest.mark.parametrize(
        "body", [{"kind": "add_five"}, {}], ids=["a-stale-kind", "no-kind"]
    )
    def test_a_kind_that_is_no_overrules_is_a_bad_request(
        self,
        client: FlaskClient,
        person: User,
        watcher: _Watcher,
        body: dict[str, str],
    ) -> None:
        _sign_in(client)

        assert client.post(OVERRULES, json=body).status_code == 400

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _sign_in(client, subject="someone", roles=())

        response = client.post(OVERRULES, json={"kind": "allowance"})

        assert response.status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        response = oidc_client.post(OVERRULES, json={"kind": "allowance"})

        assert response.status_code == 401


class TestPressQuotaOverrule:
    """The button of the week's halt among Core's conditions: a press has no body, and
    its answer is what the page shows."""

    @pytest.mark.parametrize(
        ("week", "kind", "target", "done"),
        [
            (
                0.91,
                "allowance",
                0.96,
                "Work items go on until 96% of the week’s quota is used.",
            ),
            (
                0.98,
                "run_out",
                None,
                "Work items go on until the week’s quota runs out.",
            ),
        ],
    )
    def test_it_makes_the_overrule_and_says_what_it_did(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
        week: float,
        kind: str,
        target: float | None,
        done: str,
    ) -> None:
        _week(session, week)
        _sign_in(client)

        response = client.post(f"{OVERRULES}/{kind}")

        assert response.status_code == 201
        assert response.get_json() == {"done": done}
        (made,) = session.scalars(select(QuotaOverrule))
        assert (made.kind_code.value, made.target) == (kind, target)
        assert made.made_by_user_id == person.id
        assert client.get("/api/projects/ui/conditions").get_json() == {
            "conditions": []
        }
        assert watcher.overruled_calls == 1

    def test_its_words_have_the_target_as_the_overrule_was_made(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        """The button said 95% when the page got it, and another reading has come."""
        _week(session, 0.9)
        _sign_in(client)
        _week(session, 0.92)

        response = client.post(f"{OVERRULES}/allowance")

        assert response.get_json() == {
            "done": "Work items go on until 97% of the week’s quota is used."
        }

    @pytest.mark.parametrize(
        ("week", "kind", "refusal"),
        [
            (
                0.5,
                "allowance",
                "Cannot add the week's allowance because the week's halt does not hold",
            ),
            (
                0.91,
                "run_out",
                "Cannot run out the week's quota because the week's share is under the "
                "second limit, where the allowance is offered",
            ),
            (
                1.0,
                "run_out",
                "Cannot run out the week's quota because the week's share is at the "
                "wall, where no overrule is offered",
            ),
        ],
        ids=["no-halt", "the-other-kind", "at-the-wall"],
    )
    def test_what_the_halt_does_not_offer_now_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
        week: float,
        kind: str,
        refusal: str,
    ) -> None:
        _week(session, week)
        _sign_in(client)

        response = client.post(f"{OVERRULES}/{kind}")

        assert response.status_code == 409
        assert response.get_json()["error"] == refusal
        assert watcher.overruled_calls == 0

    def test_a_second_press_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.91)
        _sign_in(client)
        client.post(f"{OVERRULES}/allowance")

        response = client.post(f"{OVERRULES}/allowance")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot add the week's allowance because an overrule holds already"
        )

    def test_a_kind_that_is_no_overrules_has_no_address(
        self,
        client: FlaskClient,
        person: User,
        unrouted_requests: UnroutedRequests,
    ) -> None:
        _sign_in(client)

        assert client.post(f"{OVERRULES}/add_five").status_code == 404
        assert len(unrouted_requests.drain()) == 1

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _sign_in(client, subject="someone", roles=())

        assert client.post(f"{OVERRULES}/allowance").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.post(f"{OVERRULES}/allowance").status_code == 401


class TestMakeQuotaOverruleAhead:
    @pytest.mark.parametrize(
        ("kind", "target"), [("allowance", 0.95), ("run_out", None)]
    )
    def test_it_is_made_for_the_halt_it_names_and_waits(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
        kind: str,
        target: float | None,
    ) -> None:
        _week(session, 0.37)
        _sign_in(client)

        response = client.post(OVERRULES, json={"kind": kind, "ahead_of": 0.9})

        assert response.status_code == 201
        body = response.get_json()
        assert body == {
            "id": body["id"],
            "kind": kind,
            "target": target,
            "made_at": body["made_at"],
        }
        assert session.get_one(QuotaOverrule, body["id"]).took_hold_at is None
        assert (watcher.overruled_calls, watcher.preapproved_calls) == (0, 1)

    @pytest.mark.parametrize(
        ("week", "ahead_of", "cause"),
        [
            (0.91, 0.9, "the week's halt holds"),
            (0.37, 0.95, "the week's next halt is at 90%, not at 95%"),
        ],
        ids=["the-halt-came", "the-halt-moved"],
    )
    def test_one_that_no_longer_fits_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
        week: float,
        ahead_of: float,
        cause: str,
    ) -> None:
        _week(session, week)
        _sign_in(client)

        response = client.post(
            OVERRULES, json={"kind": "allowance", "ahead_of": ahead_of}
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            f"Cannot pre-approve the week's allowance because {cause}"
        )
        assert watcher.preapproved_calls == 0

    def test_a_halt_that_is_no_share_is_a_bad_request(
        self, client: FlaskClient, person: User, watcher: _Watcher
    ) -> None:
        _sign_in(client)

        response = client.post(
            OVERRULES, json={"kind": "allowance", "ahead_of": "the next one"}
        )

        assert response.status_code == 400


class TestTakeBackQuotaOverrule:
    def _given(self, client: FlaskClient) -> str:
        """The path of an overrule made ahead of the halt at the first limit."""
        response = client.post(OVERRULES, json={"kind": "run_out", "ahead_of": 0.9})
        assert response.status_code == 201
        return f"{OVERRULES}/{response.get_json()['id']}/take-back"

    def test_the_one_that_waits_is_taken_back_once(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.37)
        _sign_in(client)
        path = self._given(client)

        response = client.post(path)

        assert (response.status_code, response.data) == (204, b"")
        (taken,) = session.scalars(select(QuotaOverrule))
        assert taken.took_hold_at is None and taken.ended_at is not None
        assert watcher.preapproved_calls == 2

        again = client.post(path)

        assert again.status_code == 409
        assert again.get_json()["error"] == (
            "Cannot take back the pre-approval because it waits no longer"
        )

    def test_one_that_took_hold_is_a_conflict(
        self,
        client: FlaskClient,
        session: Session,
        person: User,
        watcher: _Watcher,
    ) -> None:
        _week(session, 0.37)
        _sign_in(client)
        path = self._given(client)
        _week(session, 0.9)

        response = client.post(path)

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot take back the pre-approval because it has taken hold"
        )

    def test_an_id_of_none_is_not_found(
        self, client: FlaskClient, person: User, watcher: _Watcher
    ) -> None:
        _sign_in(client)

        assert client.post(f"{OVERRULES}/4040/take-back").status_code == 404

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        _sign_in(client, subject="someone", roles=())

        assert client.post(f"{OVERRULES}/1/take-back").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.post(f"{OVERRULES}/1/take-back").status_code == 401
