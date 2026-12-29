"""What the copy of Core's Users takes of what Core told, and what it refuses. The Users
come from the real Core in `test_core_following.py`; here they are ones that no Core would
tell of, or that it tells of at the same moment twice."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask
from pilot_core_client.people import UserSchema
from sqlalchemy.orm import Session

from app.database import scoped_session
from app.models import User
from app.services.people_copy import DoesNotFitError, PeopleCopy, UnknownKindError
from app.services.test_data_service import PEOPLE, PILOT
from tests.support.database import writes
from tests.support.locks import in_thread, lock_waits
from tests.support.people import in_the_copy
from tests.support.supervisor import wait_until

_, ADA, BEN = PEOPLE
FLEET = UserSchema(
    id=uuid.UUID("7f1c9a52-31a5-4c0c-8a49-0d0d3f3f1f01"),
    kind="service",
    subject="subject-fleet",
    handle="fleet",
    name="KubeCoder fleet",
    email=None,
    avatar_slot=None,
    alarms=True,
    created_at=datetime(2026, 11, 11, tzinfo=UTC),
)
BOARD = FLEET.model_copy(
    update={"id": uuid.uuid4(), "subject": "subject-board", "handle": "board"}
)


def _other(user: UserSchema, **values: Any) -> UserSchema:
    """Somebody else than `user`, with everything of theirs but these."""
    return user.model_copy(update={"id": uuid.uuid4(), **values})


@pytest.fixture
def copy(session: Session) -> PeopleCopy:
    """The copy, with Pilot, Ada and Ben in it."""
    copy = PeopleCopy(session)
    copy.take_all(PEOPLE)
    return copy


class TestTakeAll:
    def test_everybody_is_there_as_told(
        self, copy: PeopleCopy, session: Session
    ) -> None:
        renamed = ADA.model_copy(update={"name": "Ada B. Example", "alarms": False})

        copy.take_all([PILOT, renamed, BEN, FLEET, BOARD])

        session.expire_all()
        assert in_the_copy(session) == {
            "agent": PILOT,
            "ada": renamed,
            "ben": BEN,
            "fleet": FLEET,
            "board": BOARD,
        }

    def test_a_whole_of_many_is_written_with_no_long_statement(
        self, copy: PeopleCopy, session: Session
    ) -> None:
        """The statement cap, on every test, fails one that grows with the Users."""
        many = [
            _other(FLEET, handle=f"service-{n}", subject=f"subject-{n}")
            for n in range(60)
        ]

        copy.take_all([*PEOPLE, *many])

        assert len(in_the_copy(session)) == 63

    @pytest.mark.parametrize(
        ("told", "said"),
        [
            ([PILOT, BEN, FLEET], "Core doesn't have ada, whom this app has."),
            ([FLEET], "Core doesn't have ada, agent, ben, whom this app has."),
            (
                [_other(PILOT), ADA, BEN, FLEET],
                "Core doesn't have agent, whom this app has; Core's agent has the"
                " handle of this app's agent, who is another User.",
            ),
            (
                [*PEOPLE, FLEET, _other(FLEET, handle="eve", avatar_slot=2)],
                "Core's eve has the place in the colours of this app's ben, who is"
                " another User.",
            ),
        ],
        ids=["one-missing", "all-missing", "another-pilot", "a-place"],
    )
    def test_a_whole_that_does_not_fit_is_taken_in_no_part(
        self, copy: PeopleCopy, session: Session, told: list[UserSchema], said: str
    ) -> None:
        with pytest.raises(DoesNotFitError) as refused:
            copy.take_all(told)

        assert str(refused.value).startswith(f"{said} Nothing of it was taken")
        assert "put Core's Users back" in str(refused.value)
        session.expire_all()
        assert in_the_copy(session) == {"agent": PILOT, "ada": ADA, "ben": BEN}

    def test_it_says_the_same_whatever_order_core_has_them_in(
        self, copy: PeopleCopy
    ) -> None:
        """The log has a problem again where its words change."""
        others = [_other(ADA), _other(BEN)]

        said = set()
        for told in (others, others[::-1]):
            with pytest.raises(DoesNotFitError) as refused:
                copy.take_all(told)
            said.add(str(refused.value))

        assert len(said) == 1

    def test_a_kind_that_is_not_known_here_is_refused(
        self, copy: PeopleCopy, session: Session
    ) -> None:
        with pytest.raises(UnknownKindError, match="Core's rex is of the kind 'robot'"):
            copy.take_all([*PEOPLE, _other(FLEET, handle="rex", kind="robot")])

        assert in_the_copy(session).keys() == {"agent", "ada", "ben"}


class TestTake:
    @pytest.mark.parametrize(
        ("theirs", "called"),
        [
            ({"handle": "ada"}, "handle"),
            ({"subject": "example-ada"}, "sign-in"),
            ({"avatar_slot": 1}, "place in the colours"),
        ],
    )
    def test_one_with_what_is_another_ones_is_refused(
        self,
        copy: PeopleCopy,
        session: Session,
        theirs: dict[str, Any],
        called: str,
    ) -> None:
        cleo = _other(ADA, handle="cleo", subject="subject-cleo", avatar_slot=3)
        told = cleo.model_copy(update=theirs)

        with pytest.raises(
            DoesNotFitError,
            match=f"Core's {told.handle} has the {called} of this app's ada",
        ):
            copy.take(told)

        assert in_the_copy(session) == {"agent": PILOT, "ada": ADA, "ben": BEN}

    def test_two_who_both_lack_something_do_not_clash(
        self, copy: PeopleCopy, session: Session
    ) -> None:
        """Pilot and the service users have no place in the colours."""
        copy.take(FLEET)
        copy.take(BOARD)

        assert {"agent", "fleet", "board"} <= in_the_copy(session).keys()

    def test_one_who_is_as_told_is_not_written(
        self, copy: PeopleCopy, session: Session
    ) -> None:
        with writes(session) as wrote:
            copy.take(ADA)
            copy.take_all(PEOPLE)

        assert wrote == {}


class TestAdd:
    def test_one_who_is_there_stays_as_they_are(
        self, copy: PeopleCopy, session: Session
    ) -> None:
        """An event was quicker than the answer, and told of something later."""
        copy.take(FLEET.model_copy(update={"name": "The fleet"}))

        assert copy.add(FLEET).name == "The fleet"

        assert in_the_copy(session)["fleet"].name == "The fleet"

    def test_one_with_what_is_another_ones_is_refused(self, copy: PeopleCopy) -> None:
        with pytest.raises(DoesNotFitError, match="Core's ada has the handle of"):
            copy.add(_other(ADA, subject="subject-ada", avatar_slot=3))


class TestAtTheSameMoment:
    """The answer about somebody new and the event that tells of them."""

    def test_the_event_waits_for_the_answer_and_changes_its_row(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        newer = FLEET.model_copy(update={"name": "The fleet"})

        def take() -> None:
            with scoped_session(container) as session:
                PeopleCopy(session).take(newer)

        with scoped_session(container) as session:
            PeopleCopy(session).add(FLEET)
            event = in_thread(take)
            wait_until(lambda: lock_waits(container) == 1, "the event at the row")
        event.result()

        with scoped_session(container) as session:
            assert in_the_copy(session)["fleet"] == newer

    def test_the_answer_waits_for_the_event_and_leaves_its_row(
        self, committed_app: Flask
    ) -> None:
        container = committed_app.container
        newer = FLEET.model_copy(update={"name": "The fleet"})

        def add() -> str:
            with scoped_session(container) as session:
                added: User = PeopleCopy(session).add(FLEET)
                return added.name

        with scoped_session(container) as session:
            PeopleCopy(session).take(newer)
            answer = in_thread(add)
            wait_until(lambda: lock_waits(container) == 1, "the answer at the row")

        assert answer.result() == "The fleet"
        with scoped_session(container) as session:
            assert in_the_copy(session)["fleet"] == newer
