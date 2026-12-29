"""How Pilot's apps are: for how long each had been without trouble when it last told Core
so, and when that was. Core keeps it and hands it on as it is, and draws no conclusion from
it.
"""

from pilot_core_client.apps import AppSchema, AppToldSchema
from pilot_core_client.tokens import Caller
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.exceptions import AuthorizationException, RecordNotFoundException
from app.models import PilotApp
from app.services.auth_service import LOCAL_ADMIN


class AppsService:
    """Keeps what each app last told of itself, for the apps of Core's list alone."""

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

    def tell(self, name: str, without_trouble_seconds: int, caller: Caller) -> None:
        """Keep what an app tells of itself.

        Raises:
            RecordNotFoundException: No app of the list has the name
            AuthorizationException: Whoever calls isn't that app
        """
        if name not in self._clients:
            raise RecordNotFoundException("App", name)
        # While sign-in is off nobody has a client that they could be held to.
        if caller is not LOCAL_ADMIN and caller.app != self._clients[name]:
            raise AuthorizationException(f"Only {name} itself may tell how it is")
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
