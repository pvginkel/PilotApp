"""A person's overrules of the week's usage halt (F135.2, F135.11; DB Quota
Overrule, decisions 66 and 101, assertions 179, 267, 710 to 712).

An overrule is made only while the week's halt holds, which no holding
overrule allows, and only as the halt offers it: the allowance under the
second limit, its target written when made; run-out at or over it, short of
the wall, where none is offered (D101). Once made, the watcher lifts the halt
and tells of it.

One is made ahead of the week's next halt, a pre-approval, only while the
week's halt does not hold, the quota is not being run out and the latest
reading shows the week's share as it stands. It names the halt it is for by
the share that halt would come at, and is refused where the next halt is
another. One waits at a time: making another ends it. Whoever wants takes back
the one that waits, by its id, until it takes hold.

The server ends an overrule, and has one made ahead take hold
(`UsageHalts.decide`). A press decides the latest reading so first, in its own
transaction, and so meets each overrule as that reading leaves it, also where
the watcher has not come to that reading yet.
"""

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import QuotaOverrule, User
from app.models.reference import OverruleKind, UsageWindow
from app.services.auth_service import AuthContext
from app.services.people_service import PeopleService
from app.services.usage_halts import (
    Offer,
    UsageHalts,
    UsageWatcher,
    lock_overrules,
    overrule,
)
from app.utils.after_commit import after_commit

_OPERATIONS = {
    OverruleKind.ALLOWANCE: "add the week's allowance",
    OverruleKind.RUN_OUT: "run out the week's quota",
}

_AHEAD_OPERATIONS = {
    OverruleKind.ALLOWANCE: "pre-approve the week's allowance",
    OverruleKind.RUN_OUT: "pre-approve running out the week's quota",
}

_TAKE_BACK = "take back the pre-approval"

_NOT_OFFERED = {
    OverruleKind.ALLOWANCE: (
        "the week's share is at the second limit, where only run-out is offered"
    ),
    OverruleKind.RUN_OUT: (
        "the week's share is under the second limit, where the allowance is offered"
    ),
}


class QuotaOverruleService:
    """The overrules people make, and take back."""

    def __init__(
        self,
        db: Session,
        people_service: PeopleService,
        usage_halts: UsageHalts,
        usage_watcher: UsageWatcher,
    ) -> None:
        self.db = db
        self.people_service = people_service
        self.usage_halts = usage_halts
        self.usage_watcher = usage_watcher

    def make(self, auth: AuthContext, kind: OverruleKind) -> QuotaOverrule:
        """The caller's overrule of the week's halt, of the kind it offers
        now; once committed, the halt lifts and the conditions are told.

        Raises:
            InvalidOperationException: the caller has not chosen a handle, an
                overrule holds already, the week's halt does not hold, the
                week's share is at the wall, where it offers none (D101), or it
                offers the other kind.
        """
        operation = _OPERATIONS[kind]
        person = self.people_service.require_person(auth, operation)
        self._decide_first()
        if overrule(self.db) is not None:
            raise InvalidOperationException(operation, "an overrule holds already")
        offer = self.usage_halts.offer(self.db)
        if offer is None:
            raise InvalidOperationException(
                operation,
                "the week's share is at the wall, where no overrule is offered"
                if UsageWindow.SEVEN_DAY in self.usage_halts.holding(self.db)
                else "the week's halt does not hold",
            )
        if offer.kind is not kind:
            raise InvalidOperationException(operation, _NOT_OFFERED[kind])
        now = datetime.now(UTC)
        made = self._made(person, offer, now, took_hold_at=now)
        after_commit(self.usage_watcher.overruled)
        return made

    def make_ahead(
        self, auth: AuthContext, kind: OverruleKind, halt: float
    ) -> QuotaOverrule:
        """The caller's overrule of `kind`, made ahead of the week's next halt,
        the one that would come at the week's share `halt`, in the place of the
        one that waits, if one does; once committed, the conditions are told.

        Raises:
            InvalidOperationException: the caller has not chosen a handle, the
                week's halt holds, the quota is being run out, no reading shows
                the week's share as it stands, the next halt is another, or it
                is at the second limit, where the allowance is not offered.
        """
        operation = _AHEAD_OPERATIONS[kind]
        person = self.people_service.require_person(auth, operation)
        self._decide_first()
        ahead = self.usage_halts.ahead(self.db)
        if ahead is None:
            raise InvalidOperationException(operation, self._none_ahead())
        if ahead.share != halt:
            raise InvalidOperationException(
                operation,
                f"the week's next halt is at {_percent(ahead.share)}, not at "
                f"{_percent(halt)}",
            )
        offer = next((offer for offer in ahead.offers if offer.kind is kind), None)
        if offer is None:
            raise InvalidOperationException(
                operation,
                "the week's next halt is at the second limit, where only run-out "
                "is offered",
            )
        now = datetime.now(UTC)
        if ahead.given is not None:
            ahead.given.ended_at = now
            # Before the insert: at most one waits (DB 711).
            self.db.flush()
        made = self._made(person, offer, now, took_hold_at=None)
        after_commit(self.usage_watcher.preapproved)
        return made

    def take_back(self, auth: AuthContext, overrule_id: int) -> None:
        """The caller takes back the overrule made ahead that waits, whoever
        made it: it ends unused (DB 712); once committed, the conditions are
        told.

        Raises:
            RecordNotFoundException: no overrule has the id.
            InvalidOperationException: the caller has not chosen a handle, or
                the overrule waits no longer: it took hold, or it ended.
        """
        self.people_service.require_person(auth, _TAKE_BACK)
        self._decide_first()
        made = self.db.get(QuotaOverrule, overrule_id, populate_existing=True)
        if made is None:
            raise RecordNotFoundException("Quota overrule", overrule_id)
        if made.took_hold_at is not None:
            raise InvalidOperationException(_TAKE_BACK, "it has taken hold")
        if made.ended_at is not None:
            raise InvalidOperationException(_TAKE_BACK, "it waits no longer")
        made.ended_at = datetime.now(UTC)
        self.db.flush()
        after_commit(self.usage_watcher.preapproved)

    def _decide_first(self) -> None:
        """One press at a time, and no reading recorded from here to its
        commit (DB 267, 711; `UsageHalts._turned`), the latest one decided."""
        lock_overrules(self.db)
        self.db.execute(text("LOCK TABLE usage_readings IN SHARE MODE"))
        self.usage_halts.decide(self.db)

    def _none_ahead(self) -> str:
        """Why nothing may be made ahead now (`UsageHalts.ahead`)."""
        if UsageWindow.SEVEN_DAY in self.usage_halts.holding(self.db):
            return "the week's halt holds"
        holding = overrule(self.db)
        if holding is not None and holding.kind_code is OverruleKind.RUN_OUT:
            return "the week's quota is being run out already"
        return "no reading shows the week's share as it stands"

    def _made(
        self, person: User, offer: Offer, at: datetime, *, took_hold_at: datetime | None
    ) -> QuotaOverrule:
        made = QuotaOverrule(
            kind_code=offer.kind,
            made_by_user_id=person.id,
            made_at=at,
            took_hold_at=took_hold_at,
            target=offer.target,
        )
        self.db.add(made)
        self.db.flush()
        return made


def _percent(share: float) -> str:
    return f"{share * 100:g}%"
