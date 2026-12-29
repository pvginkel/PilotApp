"""Chat's chats, on no project (F178, F179.1, F180.1, F180.5, F182; DB
decisions 93 and 94): the list and a chat, as a person reads them; a chat's
first Send, which makes it, a person's message in it and their Stop of its
answer."""

import uuid
from typing import Any

import pytest
from flask.testing import FlaskClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import StandaloneChat, StandaloneChatRead, StandaloneChatRun, Turn, User
from app.models.reference import SessionState
from app.services.environment_service import GONE
from app.services.standalone_chat_service import StandaloneChatService
from tests.api.standalone_chats.support import (
    BEA,
    CHATS,
    CWD,
    ENV,
    ENV_NAME,
    REPO,
    THREAD,
    TITLE,
    _ago,
    _chat,
    _environment,
    _run,
    _sign_in,
    _stamp,
    _turn,
)

pytestmark = pytest.mark.usefixtures("store")


def _counts(db: DbSession) -> tuple[int, int, int, int]:
    """The chats, the runs, the Sessions and the Turns."""
    return tuple(  # type: ignore[return-value]
        db.scalar(select(func.count()).select_from(table)) or 0
        for table in (StandaloneChat, StandaloneChatRun, models.Session, Turn)
    )


def _member(person: User) -> dict[str, Any]:
    return {
        "handle": person.handle,
        "name": person.name,
        "initials": "".join(word[0] for word in person.name.split()),
        "avatar_slot": person.avatar_slot,
    }


class TestTheList:
    def test_it_holds_every_chat_by_last_message_newest_first_twenty_at_a_time(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        made = [_chat(session, title=f"Chat {n}", last=_ago(n)) for n in range(22)]
        _sign_in(client)

        first = client.get(CHATS)
        second = client.get(CHATS, query_string={"offset": 20})

        assert first.status_code == 200, first.get_json()
        assert [row["id"] for row in first.get_json()["chats"]] == [
            str(chat.id) for chat in made[:20]
        ]
        assert first.get_json()["more"] == 2
        assert [row["id"] for row in second.get_json()["chats"]] == [
            str(chat.id) for chat in made[20:]
        ]
        assert second.get_json()["more"] == 0

    def test_it_holds_chats_alone_never_a_projects_session(
        self,
        client: FlaskClient,
        session: DbSession,
        person: User,
        project_session: models.Session,
    ) -> None:
        """F182.2: read from Chat's records alone."""
        chat = _chat(session)
        _sign_in(client)

        body = client.get(CHATS).get_json()

        assert [row["id"] for row in body["chats"]] == [str(chat.id)]

    def test_a_row_draws_the_chat(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session, last=_ago(3))
        run = _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        _turn(client.application.container, run, person, "Why?", at=_ago(3))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row == {
            "id": str(chat.id),
            "kind": "environment",
            "title": TITLE,
            "running": True,
            "answering": True,
            "unread": False,
            "people": [_member(person)],
            "environment": {
                "id": ENV,
                "name": ENV_NAME,
                "repo": REPO,
                "gone": False,
            },
            "cwd": CWD,
            "model": "opus",
            "reasoning_effort": "xhigh",
            "last_message_at": _stamp(chat.last_message_at),
        }

    @pytest.mark.parametrize(
        ("state", "closed", "running", "answering"),
        [
            pytest.param(SessionState.HELD, False, True, True, id="held"),
            pytest.param(SessionState.STARTING, False, True, True, id="starting"),
            pytest.param(SessionState.IDLE, False, True, False, id="idle"),
            pytest.param(SessionState.ENDED, True, False, False, id="closed"),
        ],
    )
    def test_it_runs_while_a_run_is_open_and_answers_while_its_turn_is_under_way(
        self,
        client: FlaskClient,
        session: DbSession,
        person: User,
        state: SessionState,
        closed: bool,
        running: bool,
        answering: bool,
    ) -> None:
        """DB 672."""
        chat = _chat(session)
        _run(
            session, chat, at=_ago(10), state=state, closed=_ago(1) if closed else None
        )
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert (row["running"], row["answering"]) == (running, answering)

    def test_a_chat_whose_environment_is_gone_names_it_by_its_last_name(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        """F182.7."""
        _environment(session, state=GONE)
        _chat(session)
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["environment"] == {
            "id": ENV,
            "name": ENV_NAME,
            "repo": REPO,
            "gone": True,
        }

    def test_a_chat_with_pilot_has_no_environment(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        _chat(session, env_id=None)
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert (row["kind"], row["environment"], row["cwd"]) == ("pilot", None, None)

    def test_its_people_are_its_senders_in_the_order_of_their_first_across_runs(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        """DB 677; F182.4."""
        container = client.application.container
        chat = _chat(session)
        first = _run(session, chat, at=_ago(30), closed=_ago(20))
        second = _run(session, chat, at=_ago(10))
        _turn(container, first, bea, "Is it Sunday?", at=_ago(30), ended=_ago(29))
        _turn(container, first, bea, "And Monday?", at=_ago(28), ended=_ago(27))
        _turn(container, second, person, "Yes.", at=_ago(10), ended=_ago(9))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["people"] == [_member(bea), _member(person)]

    @pytest.mark.parametrize(
        ("find", "titles"),
        [
            pytest.param("BADGE", ["The badge twice"], id="the title, case-blind"),
            pytest.param("example/bravo", ["Header"], id="the repository"),
            pytest.param("camp", ["Header"], id="the environment's name"),
            pytest.param("pil", ["Which projects waited?"], id="Pilot"),
            pytest.param("100%", ["100% done"], id="a wildcard taken as it reads"),
            pytest.param("  ", None, id="blank finds every chat"),
            pytest.param("nothing", [], id="no match"),
        ],
    )
    def test_the_find_runs_over_every_chat(
        self,
        client: FlaskClient,
        session: DbSession,
        person: User,
        find: str,
        titles: list[str] | None,
    ) -> None:
        """F178.1."""
        _environment(session, "example-alpha-1", name="Alpha-1", repo="example/Alpha")
        _environment(session, "example-bravo-1", name="Camp-2", repo="example/Bravo")
        made = [
            _chat(
                session, title="The badge twice", env_id="example-alpha-1", last=_ago(1)
            ),
            _chat(session, title="Header", env_id="example-bravo-1", last=_ago(2)),
            _chat(session, title="Which projects waited?", env_id=None, last=_ago(3)),
            _chat(session, title="100% done", env_id="example-alpha-1", last=_ago(4)),
            _chat(session, title="1000 done", env_id="example-alpha-1", last=_ago(5)),
        ]
        _sign_in(client)

        body = client.get(CHATS, query_string={"find": find}).get_json()

        expected = [chat.title for chat in made] if titles is None else titles
        assert [row["title"] for row in body["chats"]] == expected
        assert body["more"] == 0

    def test_its_matches_page_as_the_list_does(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        for n in range(3):
            _chat(session, title=f"Badge {n}", last=_ago(n))
        _chat(session, title="Header", last=_ago(10))
        _sign_in(client)

        body = client.get(CHATS, query_string={"find": "badge", "limit": 2}).get_json()

        assert [row["title"] for row in body["chats"]] == ["Badge 0", "Badge 1"]
        assert body["more"] == 1

    @pytest.mark.parametrize(
        "query", [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"after": 3}]
    )
    def test_a_bad_query_is_400(
        self, client: FlaskClient, person: User, query: dict[str, Any]
    ) -> None:
        _sign_in(client)

        assert client.get(CHATS, query_string=query).status_code == 400


class TestUnread:
    """DB 680; F178.5, F182.9."""

    def test_a_turn_ended_after_a_senders_mark_marks_the_chat(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(5),
        )
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=chat.id, read_at=_ago(10)
            )
        )
        session.flush()
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is True

    def test_a_mark_after_the_last_turns_end_reads_it_read(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(10),
        )
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=chat.id, read_at=_ago(5)
            )
        )
        session.flush()
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is False

    def test_with_no_mark_it_counts_from_the_senders_first_message(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        container = client.application.container
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(container, run, bea, "Why?", at=_ago(30), ended=_ago(25))
        _turn(container, run, person, "And?", at=_ago(20), ended=_ago(15))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is True

    def test_with_no_mark_a_turn_ended_before_the_senders_first_message_is_read(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        container = client.application.container
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(container, run, bea, "Why?", at=_ago(30), ended=_ago(25))
        _turn(container, run, person, "And?", at=_ago(20))
        _sign_in(client)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is False

    def test_it_never_marks_one_who_sent_nothing_whatever_their_mark(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(5),
        )
        session.add(
            StandaloneChatRead(
                user_id=bea.id, standalone_chat_id=chat.id, read_at=_ago(29)
            )
        )
        session.flush()
        _sign_in(client, BEA)

        (row,) = client.get(CHATS).get_json()["chats"]

        assert row["unread"] is False

    def test_a_caller_with_no_handle_reads_every_chat_and_none_unread(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(5),
        )
        _sign_in(client, "subject-new")

        (row,) = client.get(CHATS).get_json()["chats"]

        assert (row["id"], row["unread"]) == (str(chat.id), False)


class TestAnyUnread:
    """F175.4: whether any chat is unread for the caller, by the rule of a
    chat's `unread`, whatever page of the list is read."""

    def test_a_chat_past_the_lists_first_page_marks_it(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        container = client.application.container
        oldest = _chat(session, title="The oldest", last=_ago(100))
        run = _run(session, oldest, at=_ago(100))
        _turn(container, run, person, "Why?", at=_ago(100), ended=_ago(99))
        for minutes in range(20):
            _chat(session, title=f"Newer {minutes}", last=_ago(minutes))
        _sign_in(client)

        page = client.get(CHATS).get_json()
        response = client.get(f"{CHATS}/unread")

        assert str(oldest.id) not in {row["id"] for row in page["chats"]}
        assert response.status_code == 200
        assert response.get_json() == {"unread": True}

    def test_with_every_chat_read_nothing_is_unread(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(10),
        )
        session.add(
            StandaloneChatRead(
                user_id=person.id, standalone_chat_id=chat.id, read_at=_ago(5)
            )
        )
        session.flush()
        _sign_in(client)

        assert client.get(f"{CHATS}/unread").get_json() == {"unread": False}

    def test_with_no_mark_it_counts_from_the_senders_first_message(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        container = client.application.container
        before = _run(session, _chat(session, title="Before"), at=_ago(30))
        _turn(container, before, bea, "Why?", at=_ago(30), ended=_ago(25))
        _turn(container, before, person, "And?", at=_ago(20))
        after = _run(session, _chat(session, title="After"), at=_ago(30))
        _turn(container, after, bea, "Why?", at=_ago(30), ended=_ago(25))
        _sign_in(client)

        unread = client.get(f"{CHATS}/unread").get_json()
        _turn(container, after, person, "And?", at=_ago(20), ended=_ago(15))

        assert unread == {"unread": False}
        assert client.get(f"{CHATS}/unread").get_json() == {"unread": True}

    def test_it_never_marks_one_who_sent_nothing(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        run = _run(session, _chat(session), at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(5),
        )
        _sign_in(client, BEA)

        assert client.get(f"{CHATS}/unread").get_json() == {"unread": False}

    def test_a_caller_with_no_handle_has_none_unread(
        self, client: FlaskClient, session: DbSession, person: User
    ) -> None:
        run = _run(session, _chat(session), at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(5),
        )
        _sign_in(client, "subject-new")

        response = client.get(f"{CHATS}/unread")

        assert response.status_code == 200
        assert response.get_json() == {"unread": False}

    def test_without_editor_it_is_refused(self, client: FlaskClient) -> None:
        signed = client.post(
            "/api/projects/testing/auth/session",
            json={"subject": "subject-ada", "roles": []},
        )
        assert signed.status_code == 201

        assert client.get(f"{CHATS}/unread").status_code == 403

    def test_without_a_token_it_is_unauthenticated(
        self, oidc_client: FlaskClient
    ) -> None:
        assert oidc_client.get(f"{CHATS}/unread").status_code == 401


class TestAChat:
    def test_it_reads_the_chat_whoever_started_it(
        self, client: FlaskClient, session: DbSession, person: User, bea: User
    ) -> None:
        chat = _chat(session)
        run = _run(session, chat, at=_ago(30))
        _turn(
            client.application.container,
            run,
            person,
            "Why?",
            at=_ago(30),
            ended=_ago(5),
        )
        _sign_in(client, BEA)

        response = client.get(f"{CHATS}/{chat.id}")

        assert response.status_code == 200
        assert response.get_json()["id"] == str(chat.id)
        assert response.get_json()["people"] == [_member(person)]

    def test_no_chat_has_the_id_404(self, client: FlaskClient, person: User) -> None:
        _sign_in(client)
        unknown = uuid.uuid4()

        response = client.get(f"{CHATS}/{unknown}")

        assert response.status_code == 404
        assert (
            response.get_json()["error"] == f"Standalone chat {unknown} was not found"
        )


class TestTheFirstSend:
    def test_a_chat_in_an_environment_is_made_with_its_first_turn(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """DB 671; F182.3."""
        _sign_in(client)

        response = client.post(
            CHATS,
            json={
                "kind": "environment",
                "environment_id": ENV,
                "cwd": CWD,
                "model": "sonnet",
                "reasoning_effort": "high",
                "words": "Why does the badge render twice?",
            },
        )

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        chat = session.scalars(select(StandaloneChat)).one()
        assert body["id"] == str(chat.id)
        assert (body["kind"], body["title"], body["cwd"]) == (
            "environment",
            "Why does the badge render twice?",
            CWD,
        )
        assert (body["model"], body["reasoning_effort"]) == ("sonnet", "high")
        assert (body["running"], body["answering"]) == (True, True)
        assert body["environment"]["id"] == ENV
        assert body["people"] == [_member(person)]
        turn = session.scalars(select(Turn)).one()
        assert (turn.author_user_id, turn.words) == (
            person.id,
            "Why does the badge render twice?",
        )

    def test_a_chat_with_pilot_is_made_on_the_brains_model_and_effort(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """F181.4, F181.5; ruling D1."""
        _sign_in(client)

        response = client.post(
            CHATS, json={"kind": "pilot", "words": "Which projects waited?"}
        )

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert (body["kind"], body["environment"], body["cwd"]) == ("pilot", None, None)
        assert (body["model"], body["reasoning_effort"]) == ("opus", "xhigh")

    def test_a_caller_with_no_handle_is_refused_and_nothing_is_made(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
    ) -> None:
        """F182.1."""
        _sign_in(client, "subject-new")

        response = client.post(
            CHATS,
            json={
                "kind": "environment",
                "environment_id": ENV,
                "cwd": CWD,
                "words": "Hi",
            },
        )

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message because you have not chosen your handle yet"
        )
        assert _counts(session) == (0, 0, 0, 0)

    @pytest.mark.parametrize(
        ("picked", "error"),
        [
            pytest.param(
                {"model": "haiku"},
                "Cannot send a message to Pilot because 'haiku' is no model on the list",
                id="model",
            ),
            pytest.param(
                {"reasoning_effort": "extra"},
                "Cannot send a message to Pilot because 'extra' is no effort on the list",
                id="effort",
            ),
        ],
    )
    def test_a_pick_off_the_lists_is_refused_in_the_apis_words(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        picked: dict[str, str],
        error: str,
    ) -> None:
        _sign_in(client)

        response = client.post(CHATS, json={"kind": "pilot", "words": "Hi", **picked})

        assert response.status_code == 409
        assert response.get_json()["error"] == error
        assert _counts(session) == (0, 0, 0, 0)

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({"kind": "environment", "cwd": CWD}, id="no environment"),
            pytest.param(
                {"kind": "environment", "environment_id": ENV}, id="no folder"
            ),
            pytest.param({"kind": "pilot", "environment_id": ENV}, id="pilot bound"),
            pytest.param({"kind": "pilot", "words": "  "}, id="no words"),
            pytest.param({"kind": "elsewhere"}, id="no such kind"),
        ],
    )
    def test_a_body_that_does_not_fit_its_kind_is_400(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        body: dict[str, str],
    ) -> None:
        _sign_in(client)

        response = client.post(CHATS, json={"words": "Hi", **body})

        assert response.status_code == 400
        assert _counts(session) == (0, 0, 0, 0)

    def test_an_environment_the_controller_lacks_is_404(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        _sign_in(client)

        response = client.post(
            CHATS,
            json={
                "kind": "environment",
                "environment_id": "example-none-0a0b0c",
                "cwd": CWD,
                "words": "Hi",
            },
        )

        assert response.status_code == 404
        assert _counts(session) == (0, 0, 0, 0)


class TestASend:
    def test_a_message_to_a_stopped_chat_makes_its_next_run(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        bea: User,
        person: User,
    ) -> None:
        """F180.3; DB 673: whoever sends it."""
        chat = _chat(session, conversation=THREAD)
        before = _run(session, chat, at=_ago(90), closed=_ago(30), conversation=THREAD)
        _turn(
            client.application.container,
            before,
            person,
            "Why?",
            at=_ago(90),
            ended=_ago(89),
        )
        _sign_in(client, BEA)

        response = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "Still?"})

        assert response.status_code == 201, response.get_json()
        body = response.get_json()
        assert body["chat"] == str(chat.id)
        assert body["run"] != str(before.id)
        assert (body["turn"], body["error"]) == (1, None)
        run = session.get_one(models.Session, uuid.UUID(body["run"]))
        assert run.conversation_id == THREAD

    def test_a_message_while_a_turn_is_in_flight_is_refused(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """F182.11; DB 678."""
        chat = _chat(session)
        run = _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        _turn(client.application.container, run, person, "Why?", at=_ago(10))
        _sign_in(client)

        response = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "And?"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message because a turn is in flight"
        )
        assert session.scalar(select(func.count()).select_from(Turn)) == 1

    def test_a_caller_with_no_handle_is_refused(
        self, client: FlaskClient, session: DbSession, chats: StandaloneChatService
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(10), closed=_ago(5))
        _sign_in(client, "subject-new")

        response = client.post(f"{CHATS}/{chat.id}/messages", json={"words": "Hi"})

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot send a message because you have not chosen your handle yet"
        )

    def test_no_chat_has_the_id_404(
        self, client: FlaskClient, chats: StandaloneChatService, person: User
    ) -> None:
        _sign_in(client)

        response = client.post(f"{CHATS}/{uuid.uuid4()}/messages", json={"words": "Hi"})

        assert response.status_code == 404


class TestStop:
    def test_a_stop_with_no_turn_in_flight_is_refused(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
    ) -> None:
        """F180.1."""
        chat = _chat(session)
        _run(session, chat, at=_ago(10))
        _sign_in(client)

        response = client.post(f"{CHATS}/{chat.id}/stop")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot stop Claude's answer because no turn is in flight"
        )

    def test_a_stop_before_the_session_came_up_stops_the_chat(
        self,
        client: FlaskClient,
        session: DbSession,
        chats: StandaloneChatService,
        person: User,
        bea: User,
    ) -> None:
        """F180.1; DB 675: anyone's, whoever sent the message."""
        chat = _chat(session)
        run = _run(session, chat, at=_ago(1), state=SessionState.HELD)
        turn = _turn(client.application.container, run, person, "Why?", at=_ago(1))
        run.turns, run.turn_started_at = 1, turn.started_at
        session.flush()
        _sign_in(client, BEA)

        response = client.post(f"{CHATS}/{chat.id}/stop")

        assert response.status_code == 200, response.get_json()
        assert (response.get_json()["running"], response.get_json()["answering"]) == (
            False,
            False,
        )

    def test_a_caller_with_no_handle_is_refused(
        self, client: FlaskClient, session: DbSession, chats: StandaloneChatService
    ) -> None:
        chat = _chat(session)
        _run(session, chat, at=_ago(10), state=SessionState.RUNNING)
        _sign_in(client, "subject-new")

        response = client.post(f"{CHATS}/{chat.id}/stop")

        assert response.status_code == 409
        assert response.get_json()["error"] == (
            "Cannot stop Claude's answer because you have not chosen your handle yet"
        )
