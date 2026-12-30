"""The conditions that the gold bar shows to everyone, each in the words of its app, for as
long as a source of that app's lists it."""

import re
from collections import Counter
from typing import Any
from urllib.parse import unquote

from pilot_core_client.lists import ConditionSchema, ConditionsSchema
from pilot_core_client.tokens import Caller
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import ValidationException
from app.models import Condition
from app.services.sources_service import SourcesService
from app.services.sse_connection_manager import SSEConnectionManager, Target
from app.utils.after_commit import after_commit


class ConditionsService:
    """Takes the lists of conditions, and tells the pages of a change."""

    def __init__(
        self,
        db: Session,
        sources_service: SourcesService,
        sse_connection_manager: SSEConnectionManager,
    ) -> None:
        self.db = db
        self._sources = sources_service
        self._pages = sse_connection_manager

    def conditions(self) -> list[Condition]:
        """Those of every source, the heaviest first, and of two alike the one that has
        stood longest."""
        asked = select(Condition).order_by(
            Condition.weight.desc(), Condition.since, Condition.id
        )
        return list(self.db.scalars(asked))

    def take(self, given: ConditionsSchema, app: str, caller: Caller) -> None:
        """Have a source's conditions be those of the list.

        Raises:
            RecordNotFoundException: No app of Core's list has the name
            AuthorizationException: Whoever calls isn't that app
            ValidationException: The source isn't the app's, or the list has a condition
                twice, or a button whose address isn't in the app's own API
        """
        source = self._sources.take(given.source, app, caller)
        _check(given, app)

        asked = select(Condition).where(Condition.source_id == source.id)
        kept = {condition.key: condition for condition in self.db.scalars(asked)}
        listed = {condition.key: condition for condition in given.conditions}
        changed = [
            condition
            for key, condition in listed.items()
            if key not in kept or as_given(kept[key]) != condition
        ]
        gone = kept.keys() - listed.keys()
        for key in gone:
            self.db.delete(kept[key])
        for condition in changed:
            row = kept.get(condition.key)
            if row is None:
                row = Condition(source_id=source.id, key=condition.key)
                self.db.add(row)
            for column, value in _columns(condition).items():
                setattr(row, column, value)
        if gone or changed:
            after_commit(self._tell)

    def _tell(self) -> None:
        self._pages.send_event(
            Target.channel("core/conditions"), {}, "conditions_changed", "channel"
        )


def as_given(condition: Condition) -> ConditionSchema:
    """A condition as its app gave it."""
    button = {
        "words": condition.button_words,
        "does": condition.button_does,
        "address": condition.button_address,
    }
    return ConditionSchema.model_validate(
        {
            "key": condition.key,
            "weight": condition.weight,
            "icon": condition.icon_code,
            "words": condition.words,
            "title": condition.title,
            "detail": condition.detail,
            "since": condition.since,
            "button": None if condition.button_words is None else button,
        }
    )


def _columns(given: ConditionSchema) -> dict[str, Any]:
    """What a condition has in each column but for whose it is."""
    button = given.button
    return {
        "weight": given.weight,
        "icon_code": given.icon,
        "words": given.words,
        "title": given.title,
        "detail": given.model_dump(mode="json")["detail"],
        "since": given.since,
        "button_words": button and button.words,
        "button_does": button and button.does,
        "button_address": button and button.address,
    }


def _check(given: ConditionsSchema, app: str) -> None:
    """Refuse a list that can't be meant."""
    times = Counter(condition.key for condition in given.conditions)
    if twice := [repr(key) for key, count in times.items() if count > 1]:
        raise _refusal(given, f"it has the same one twice: {', '.join(twice)}")
    for condition in given.conditions:
        button = condition.button
        if button is not None and not _is_in_the_api_of(app, button.address):
            raise _refusal(
                given,
                f"the button of {condition.key!r} calls {button.address!r}, which isn't in"
                f" the app's own API, /api/{app}/",
            )


def _is_in_the_api_of(app: str, address: str) -> bool:
    """Whether a page that calls the address gets to the API of the app. A browser goes up
    at a `..` in it, also where that is written with escapes, takes a backslash for a slash
    and passes over the end of a line."""
    path = unquote(re.split("[?#]", address)[0])
    return (
        address.startswith(f"/api/{app}/")
        and address.isprintable()
        and "\\" not in address
        and ".." not in path.split("/")
    )


def _refusal(given: ConditionsSchema, why: str) -> ValidationException:
    return ValidationException(
        f"Cannot take the conditions of the source {given.source!r} because {why}"
    )
