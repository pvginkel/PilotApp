"""The badges: a dot for one person at an entry of the navigation, for as long as a source
of an app's lists it. Core keeps what it is given, and clears none by itself."""

from collections import Counter
from collections.abc import Collection
from functools import partial
from uuid import UUID

from pilot_core_client.lists import BadgesSchema
from pilot_core_client.tokens import Caller
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import ValidationException
from app.models import Badge, User, UserKind
from app.services.sources_service import SourcesService
from app.services.sse_connection_manager import SSEConnectionManager, Target
from app.utils.after_commit import after_commit


class BadgesService:
    """Takes the lists of badges, and tells the pages of each person whose badges changed."""

    def __init__(
        self,
        db: Session,
        sources_service: SourcesService,
        sse_connection_manager: SSEConnectionManager,
    ) -> None:
        self.db = db
        self._sources = sources_service
        self._pages = sse_connection_manager

    def entries(self, caller: Caller) -> list[str]:
        """The entries that have a dot for whoever calls, each once. Somebody who hasn't
        chosen a handle yet has none."""
        asked = (
            select(Badge.entry)
            .join(User, User.id == Badge.user_id)
            .where(User.subject == caller.subject)
            .distinct()
            .order_by(Badge.entry)
        )
        return list(self.db.scalars(asked))

    def take(self, given: BadgesSchema, app: str, caller: Caller) -> None:
        """Have a source's badges be those of the list, or where it is about one person
        that person's.

        Raises:
            RecordNotFoundException: No app of Core's list has the name
            AuthorizationException: Whoever calls isn't that app
            ValidationException: The source isn't the app's, or the list has a badge twice,
                one for somebody else than the person it is about, or somebody whom Core
                doesn't know as a person
        """
        source = self._sources.take(given.source, app, caller)
        self._check(given)

        asked = select(Badge).where(Badge.source_id == source.id)
        if given.user_id is not None:
            asked = asked.where(Badge.user_id == given.user_id)
        kept = {(badge.user_id, badge.entry): badge for badge in self.db.scalars(asked)}
        listed = {(badge.user_id, badge.entry) for badge in given.badges}
        for each in kept.keys() - listed:
            self.db.delete(kept[each])
        for user_id, entry in listed - kept.keys():
            self.db.add(Badge(source_id=source.id, user_id=user_id, entry=entry))

        changed = {user_id for user_id, _ in kept.keys() ^ listed}
        for handle in self.db.scalars(select(User.handle).where(User.id.in_(changed))):
            after_commit(partial(self._tell, handle))

    def _check(self, given: BadgesSchema) -> None:
        """Refuse a list that can't be meant."""
        times = Counter((badge.user_id, badge.entry) for badge in given.badges)
        twice = [
            f"{entry!r} for {user_id}"
            for (user_id, entry), count in times.items()
            if count > 1
        ]
        if twice:
            raise _refusal(given, f"it has the same one twice: {', '.join(twice)}")
        named = {badge.user_id for badge in given.badges}
        if given.user_id is not None:
            if others := named - {given.user_id}:
                raise _refusal(
                    given,
                    f"it is the list of {given.user_id} alone, and has some for"
                    f" {_in_words(others)}",
                )
            named.add(given.user_id)

        found = {
            user.id: user
            for user in self.db.scalars(select(User).where(User.id.in_(named)))
        }
        if unknown := named - found.keys():
            raise _refusal(given, f"Core has no User {_in_words(unknown)}")
        no_person = {
            f"{user.id} ({user.handle})"
            for user in found.values()
            if user.kind_code is not UserKind.PERSON
        }
        if no_person:
            raise _refusal(given, f"it names who is no person: {_in_words(no_person)}")

    def _tell(self, handle: str) -> None:
        self._pages.send_event(
            Target.channel(f"core/badges/{handle}"), {}, "badges_changed", "channel"
        )


def _refusal(given: BadgesSchema, why: str) -> ValidationException:
    return ValidationException(
        f"Cannot take the badges of the source {given.source!r} because {why}"
    )


def _in_words(named: Collection[UUID | str]) -> str:
    return ", ".join(sorted(map(str, named)))
