"""The week's usage as the usage ring shows it, with what its popover and its
buttons hold (F196, F135.11): the week's share and where the work next stops, the
plan's limits and the week by product off the usage endpoint's answer, and what
may be made ahead of the next halt.

It is read once and then told as it moves, to every person's connections, as one
event carrying it as it stands then (SSE-2): the usage watcher tells it at each
reading with figures, at each overrule made, taken back, taking hold or ended, and
at the tick that finds a stale week a minute past its reset. Only the process that
holds a connection delivers to it.

Nothing else of the endpoint's answer leaves the server: it holds what the
subscription spends.
"""

import threading
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.models.reference import UsageWindow
from app.schemas.usage import (
    UsageAheadSchema,
    UsageGivenSchema,
    UsageLimitKind,
    UsageLimitSchema,
    UsageOfferSchema,
    UsageProductSchema,
    UsageSchema,
)
from app.services.every_person import tell_every_person
from app.services.sse_connection_manager import SSEConnectionManager
from app.services.usage_answer import plan_limits, week_by_product
from app.services.usage_halts import Ahead, UsageHalts
from app.services.usage_service import Usage, answer_with

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

EVENT_NAME = "usage_changed"
"""The SSE event the week's usage travels as, `UsageSchema`'s shape."""


class WeekUsageService:
    """The week's usage, read and told."""

    def __init__(
        self,
        container: "ServiceContainer",
        usage_halts: UsageHalts,
        sse_connection_manager: SSEConnectionManager,
    ) -> None:
        """Read the usage by the halts' rules.

        Args:
            container: Gives each read its database session
            usage_halts: Says how the week stands
            sse_connection_manager: Every person's connections
        """
        self._container = container
        self._halts = usage_halts
        self._manager = sse_connection_manager
        self._telling = threading.Lock()

    def usage(self) -> UsageSchema:
        """The week's usage as it stands now."""
        # Not `scoped_session`: a request reads it, whose session is the same
        # provider.
        with self._container.session_maker()() as db:
            return self._usage(db)

    def tell(self) -> None:
        """Send the week's usage as it stands now to every person's
        connections."""
        # One at a time, a reading's and a press's: the last sent is the last
        # read.
        with self._telling:
            payload = self.usage().model_dump(mode="json")
            tell_every_person(
                self._container, self._manager, payload, EVENT_NAME, "usage"
            )

    def _usage(self, db: Session) -> UsageSchema:
        week = self._halts.week(db)
        limits, products = (
            ([], []) if week.usage is None else _plan_and_products(db, week.usage)
        )
        return UsageSchema(
            share=week.share,
            stops_at=week.stops_at,
            as_of=week.usage.taken_at if week.usage and week.usage.stale else None,
            limits=limits,
            products=products,
            ahead=None if week.ahead is None else _ahead(week.ahead),
        )


def _plan_and_products(
    db: Session, usage: Usage
) -> tuple[list[UsageLimitSchema], list[UsageProductSchema]]:
    """The plan's limits and the week by product, off the answer that came with
    the figures; the week's limit alone, from the reading's own share, where none
    came or it lists no limit Pilot can read (F196.4)."""
    answer = answer_with(db, usage)
    limits = [] if answer is None else plan_limits(answer)
    if answer is not None and limits:
        return limits, week_by_product(answer)
    figure = usage.windows.get(UsageWindow.SEVEN_DAY)
    if figure is None:
        return [], []
    week = UsageLimitSchema(
        kind=UsageLimitKind.WEEK,
        name=None,
        model=None,
        share=figure.share,
        resets_at=figure.resets_at,
    )
    return [week], []


def _ahead(ahead: Ahead) -> UsageAheadSchema:
    given = ahead.given
    return UsageAheadSchema(
        ahead_of=ahead.share,
        offers=[
            UsageOfferSchema(kind=offer.kind, target=offer.target)
            for offer in ahead.offers
        ],
        given=None
        if given is None
        else UsageGivenSchema(id=given.id, kind=given.kind_code),
    )
