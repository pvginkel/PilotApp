"""Pilot's apps, by Core's list of them: which of them calls, and how each is. That is for
how long it had been without trouble when it last told Core so, and when that was. Core
keeps it and hands it on as it is, and draws no conclusion from it.
"""

from pilot_core_client.apps import AppSchema, AppToldSchema
from pilot_core_client.tokens import Caller
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.exceptions import AuthorizationException, RecordNotFoundException
from app.models import PilotApp
from app.services.auth_service import LOCAL_ADMIN


def is_name_of(app: str, name: str) -> bool:
    """Whether a name that an app gives is one of its own, as that of a channel: it begins
    with the app's name and a slash, and goes on behind them. Core reads nothing else in
    it."""
    return name.startswith(f"{app}/") and name != f"{app}/"


class AppsService:
    """Knows the apps of Core's list, and keeps what each last told of itself."""

    def __init__(self, db: Session, clients: dict[str, str | None]) -> None:
        """`clients` are the apps of the list, each with the client that it signs in with."""
        self.db = db
        self._clients = clients

    def apps(self) -> list[AppSchema]:
        """Every app of the list, in its order, one that never told anything too."""
        told = {
            app.name: AppToldSchema(
                at=app.told_at, without_trouble_seconds=app.without_trouble_seconds
            )
            for app in self.db.scalars(select(PilotApp))
        }
        return [AppSchema(name=name, told=told.get(name)) for name in self._clients]

    def require_itself(self, name: str, caller: Caller) -> None:
        """Have only the app of this name go on, by its own client.

        Raises:
            RecordNotFoundException: No app of the list has the name
            AuthorizationException: Whoever calls isn't that app
        """
        if name not in self._clients:
            raise RecordNotFoundException("App", name)
        # While sign-in is off nobody has a client that they could be held to.
        if caller is not LOCAL_ADMIN and caller.app != self._clients[name]:
            raise AuthorizationException(f"Only {name} itself may call this")

    def tell(self, name: str, without_trouble_seconds: int, caller: Caller) -> None:
        """Keep what an app tells of itself.

        Raises:
            RecordNotFoundException: No app of the list has the name
            AuthorizationException: Whoever calls isn't that app
        """
        self.require_itself(name, caller)
        self.keep(name, without_trouble_seconds)

    def keep(self, name: str, without_trouble_seconds: int) -> None:
        """Have it that an app was without trouble for so long at this moment, in place of
        what it told before."""
        # The moment is by the clock of the database, which the events have theirs by: the
        # clean-up compares the two.
        told = {
            "without_trouble_seconds": without_trouble_seconds,
            "told_at": func.clock_timestamp(),
        }
        self.db.execute(
            insert(PilotApp)
            .values(name=name, **told)
            .on_conflict_do_update(index_elements=[PilotApp.name], set_=told)
        )
