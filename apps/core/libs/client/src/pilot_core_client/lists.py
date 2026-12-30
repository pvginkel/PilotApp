"""What stands now, as an app's backend tells Core of it: the badges, which are the dots at
the entries of Pilot's navigation, and the conditions, which the gold bar shows to everyone.

An app tells of each source of its own by a list of all that this source has now, after
every change, at its start and every few minutes. Core has that in place of what it had of
the source, and touches no other one's. A list may be empty. What stays from one list to
the next stays the same badge or condition: a badge by its person and its entry, a condition
by its key."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field

_Words = Annotated[str, Field(pattern=r"\S")]
"""A text that isn't blank."""

_Source = Annotated[
    _Words,
    Field(
        description=(
            "The source whose list it is. Its name begins with the app's own and a slash,"
            " and what stands behind them is the app's to say"
        ),
        examples=["example/replies"],
    ),
]


class BadgeSchema(BaseModel):
    """A dot for one person, at one entry of the navigation."""

    user_id: UUID = Field(description="The person, by the id of their User")
    entry: _Words = Field(
        description=(
            "The entry that gets the dot, by the word that the navigation has for it. Core"
            " keeps the word and doesn't check it"
        ),
        examples=["example"],
    )


class BadgesSchema(BaseModel):
    """All the badges that a source has now, or all that it has for one person."""

    source: _Source
    user_id: UUID | None = Field(
        description=(
            "The one person whom the list is about, by the id of their User. It then"
            " replaces that person's badges alone. None where it is about everybody"
        )
    )
    badges: list[BadgeSchema] = Field(description="Each of them once")


class ConditionIcon(StrEnum):
    """The pictures that a condition can have, by Lucide's names."""

    SERVER_OFF = "server-off"
    REFRESH_CW = "refresh-cw"
    OCTAGON_PAUSE = "octagon-pause"
    HOURGLASS = "hourglass"


class MomentSchema(BaseModel):
    """A moment among words. The page writes it, in the clock of whoever reads it, and with
    the date where it isn't of today."""

    at: AwareDatetime = Field(examples=["2026-12-30T14:20:00+01:00"])


class ConditionButtonSchema(BaseModel):
    """The button of a condition. None of its texts says what a press did: that is said by
    the app's answer to the press, since things can have moved since the list was sent.

    A press is a `POST` to the address with no body, with the sign-in of whoever presses.
    The app answers one that it took with a `2xx` and `{"done": "<what it did>"}`, finished
    words that the page shows, and one that it refused as any call of a screen, with its
    words in `error`."""

    words: _Words = Field(
        description="What the button says", examples=["Go on without it"]
    )
    does: _Words = Field(
        description=(
            "What a press would do, in a sentence, as the app knows it when it sends the"
            " list. It is the button's tooltip and nothing else"
        ),
        examples=["Example goes on without its archive."],
    )
    address: _Words = Field(
        description=(
            "What a press calls, a path in the API of the app whose list it is. It has to"
            " say everything, since the call has no body"
        ),
        examples=["/api/example/ui/archive/skip"],
    )


class ConditionSchema(BaseModel):
    """A state of affairs that everyone in Pilot is told of for as long as it holds. Its
    words are finished, but for the moments, which the page writes."""

    key: _Words = Field(
        description=(
            "The app's own name for it, which stays the same from one list to the next and"
            " which the source has once"
        ),
        examples=["archive_full"],
    )
    weight: int = Field(
        description=(
            "How heavy it is, the larger the heavier. The heaviest stands first, and of two"
            " alike the one that has stood longest"
        ),
        examples=[20],
    )
    icon: ConditionIcon
    words: _Words = Field(
        description=(
            "What holds, in a few words. The page can write since when behind them"
        ),
        examples=["Example's archive is full"],
    )
    title: _Words = Field(
        description=(
            "What holds, as the begin of the whole line. The page writes since when behind"
            " it, and a full stop"
        ),
        examples=["Example's archive has been full"],
    )
    detail: list[Annotated[str, Field(min_length=1)] | MomentSchema] = Field(
        min_length=1,
        description=(
            "The rest of the line, what it means for people. The parts are written one"
            " behind the other as they are, each a text or a moment"
        ),
        examples=[
            [
                "It had no room as of ",
                {"at": "2026-12-30T14:20:00+01:00"},
                ". Nothing is put into it until there is some.",
            ]
        ],
    )
    since: AwareDatetime = Field(
        description="When it began", examples=["2026-12-30T09:12:00+01:00"]
    )
    button: ConditionButtonSchema | None = Field(
        description="The one thing that can be done about it here, or None"
    )


class ConditionsSchema(BaseModel):
    """All the conditions that a source has now."""

    source: _Source
    conditions: list[ConditionSchema] = Field(
        description="Each of them once, in any order"
    )
