"""The events of Core's, by which the apps that follow it learn of a change. They come as
one stream, from a number on (`Core.events_url`), and how one is followed is
pilot-platform's (`pilot_platform.events.following`)."""

from pydantic import BaseModel, Field

PERSON_CHANGED = "person_changed"
"""The kind of the event for a new User, and for another name, email or setting for the
alarms of one. Its data is the User whole, a `UserSchema`."""


class EventsQuerySchema(BaseModel):
    """From where on the events are asked for."""

    after: int = Field(
        ge=0,
        description=(
            "The number of the last event that the caller handled, or up to which what it"
            " has is current. 0 is before the first"
        ),
        examples=[41],
    )
