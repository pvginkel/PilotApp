"""How Core takes a list of badges, and where somebody has a dot by them. Whom the pages of
are told is in `tests/api/test_badges.py`, and whose a source is in
`test_sources_service.py`."""

from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from pilot_core_client.lists import BadgesSchema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import ValidationException
from app.models import Badge, Source, User, UserKind
from app.services.auth_service import LOCAL_ADMIN
from app.services.badges_service import BadgesService
from app.services.container import ServiceContainer
from app.utils.after_commit import clear_after_commit_callbacks
from tests.support.lists import badges
from tests.support.people import a_caller, a_person, a_service_user

CREW = "projects/crew"
CARGO = "projects/cargo"


@pytest.fixture
def badges_service(container: ServiceContainer) -> Iterator[BadgesService]:
    yield container.badges_service()
    clear_after_commit_callbacks()


def _made(session: Session, user: User) -> UUID:
    session.add(user)
    session.flush()
    return user.id


@pytest.fixture
def ada(session: Session) -> UUID:
    return _made(session, a_person("ada", 1))


@pytest.fixture
def ben(session: Session) -> UUID:
    return _made(session, a_person("ben", 2))


def _take(service: BadgesService, given: BadgesSchema) -> None:
    service.take(given, "projects", LOCAL_ADMIN)
    service.db.flush()


def _standing(session: Session, source: str = CREW) -> dict[tuple[UUID, str], int]:
    """The badges of a source, each with its id."""
    asked = select(Badge).join(Source).where(Source.name == source)
    return {(badge.user_id, badge.entry): badge.id for badge in session.scalars(asked)}


class TestTakeAWholeList:
    def test_what_is_new_is_there_what_is_gone_is_gone_and_the_rest_is_as_it_was(
        self, badges_service: BadgesService, session: Session, ada: UUID, ben: UUID
    ) -> None:
        _take(badges_service, badges(CREW, (ada, "ships"), (ben, "ships")))
        before = _standing(session)

        _take(badges_service, badges(CREW, (ben, "harbour"), (ada, "ships")))

        after = _standing(session)
        assert after.keys() == {(ada, "ships"), (ben, "harbour")}
        assert after[ada, "ships"] == before[ada, "ships"]

    def test_an_empty_one_takes_all_of_the_source_and_none_of_another(
        self, badges_service: BadgesService, session: Session, ada: UUID
    ) -> None:
        for source in (CREW, CARGO):
            _take(badges_service, badges(source, (ada, "ships")))
        cargo = _standing(session, CARGO)

        _take(badges_service, badges(CREW))

        assert _standing(session) == {}
        assert _standing(session, CARGO) == cargo != {}
        assert len(session.scalars(select(Source)).all()) == 2


class TestTakeTheListOfOnePerson:
    def test_it_takes_the_place_of_theirs_from_that_source_alone(
        self, badges_service: BadgesService, session: Session, ada: UUID, ben: UUID
    ) -> None:
        both = [(ada, "ships"), (ada, "harbour"), (ben, "ships")]
        for source in (CREW, CARGO):
            _take(badges_service, badges(source, *both))
        before, cargo = _standing(session), _standing(session, CARGO)

        _take(badges_service, badges(CREW, (ada, "harbour"), (ada, "sea"), of=ada))

        after = _standing(session)
        assert after.keys() == {(ada, "harbour"), (ada, "sea"), (ben, "ships")}
        for each in ((ada, "harbour"), (ben, "ships")):
            assert after[each] == before[each]
        assert _standing(session, CARGO) == cargo

    def test_an_empty_one_takes_all_of_theirs(
        self, badges_service: BadgesService, session: Session, ada: UUID, ben: UUID
    ) -> None:
        _take(badges_service, badges(CREW, (ada, "ships"), (ben, "ships")))

        _take(badges_service, badges(CREW, of=ada))

        assert _standing(session).keys() == {(ben, "ships")}


class TestAListThatIsRefused:
    def _why(self, service: BadgesService, given: BadgesSchema) -> str:
        """Core's words, where the list changed nothing."""
        before = _standing(service.db)
        with pytest.raises(ValidationException) as refused:
            _take(service, given)
        assert _standing(service.db) == before
        begin = f"Cannot take the badges of the source '{CREW}' because "
        assert refused.value.message.startswith(begin)
        return refused.value.message.removeprefix(begin)

    @pytest.fixture(autouse=True)
    def standing(self, badges_service: BadgesService, ada: UUID) -> None:
        _take(badges_service, badges(CREW, (ada, "ships")))

    def test_one_with_the_same_badge_twice(
        self, badges_service: BadgesService, ada: UUID, ben: UUID
    ) -> None:
        given = badges(CREW, (ada, "sea"), (ben, "sea"), (ada, "sea"), (ada, "ships"))

        assert self._why(badges_service, given) == (
            f"it has the same one twice: 'sea' for {ada}"
        )

    def test_one_with_somebody_whom_core_doesnt_know(
        self, badges_service: BadgesService, ada: UUID
    ) -> None:
        nobody = uuid4()

        assert self._why(
            badges_service, badges(CREW, (ada, "sea"), (nobody, "sea"))
        ) == (f"Core has no User {nobody}")
        assert self._why(badges_service, badges(CREW, of=nobody)) == (
            f"Core has no User {nobody}"
        )

    def test_one_with_a_user_who_is_no_person(
        self, badges_service: BadgesService, session: Session, ada: UUID
    ) -> None:
        ferry = _made(session, a_service_user("ferry"))
        asked = select(User.id).where(User.kind_code == UserKind.AGENT)
        pilot = session.scalars(asked).one()

        assert self._why(
            badges_service, badges(CREW, (ada, "sea"), (ferry, "sea"))
        ) == (f"it names who is no person: {ferry} (ferry)")
        assert self._why(badges_service, badges(CREW, of=pilot)) == (
            f"it names who is no person: {pilot} (agent)"
        )

    def test_that_of_one_person_with_one_for_somebody_else(
        self, badges_service: BadgesService, ada: UUID, ben: UUID
    ) -> None:
        given = badges(CREW, (ada, "sea"), (ben, "sea"), of=ada)

        assert self._why(badges_service, given) == (
            f"it is the list of {ada} alone, and has some for {ben}"
        )


class TestEntries:
    def test_an_entry_has_its_dot_until_the_last_source_took_it_away(
        self, badges_service: BadgesService, ada: UUID, ben: UUID
    ) -> None:
        caller = a_caller("ada")
        _take(badges_service, badges(CREW, (ada, "ships"), (ada, "harbour")))
        _take(badges_service, badges(CARGO, (ada, "ships"), (ben, "sea")))
        assert badges_service.entries(caller) == ["harbour", "ships"]

        _take(badges_service, badges(CREW))
        assert badges_service.entries(caller) == ["ships"]

        _take(badges_service, badges(CARGO, (ben, "sea")))
        assert badges_service.entries(caller) == []
        assert badges_service.entries(a_caller("ben")) == ["sea"]

    def test_somebody_without_a_handle_has_none(
        self, badges_service: BadgesService, ada: UUID
    ) -> None:
        _take(badges_service, badges(CREW, (ada, "ships")))

        assert badges_service.entries(a_caller("cleo")) == []
