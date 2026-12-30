"""The sources, for each of which an app sends whole lists of what stands now."""

from pilot_core_client.tokens import Caller
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.exceptions import ValidationException
from app.models import Source
from app.services.apps_service import AppsService, is_name_of


class SourcesService:
    """Has the lists of a source taken from its own app alone, and one after the other."""

    def __init__(self, db: Session, apps_service: AppsService) -> None:
        self.db = db
        self._apps = apps_service

    def take(self, name: str, app: str, caller: Caller) -> Source:
        """The source that an app sends a list of, which comes into being with its first.

        Whoever sends another list of it waits here until this one is committed. So what is
        read of the source from here on is what the list before it left.

        Raises:
            RecordNotFoundException: No app of the list has the name
            AuthorizationException: Whoever calls isn't that app
            ValidationException: The source isn't the app's
        """
        self._apps.require_itself(app, caller)
        if not is_name_of(app, name):
            raise ValidationException(
                f"Cannot take a list of the source {name!r} because the name of a source"
                f" of {app} begins with {app}/ and goes on behind it"
            )
        asked = select(Source).where(Source.name == name).with_for_update()
        source = self.db.scalars(asked).first()
        if source is None:
            # Another first list of it can be there by now.
            self.db.execute(insert(Source).values(name=name).on_conflict_do_nothing())
            source = self.db.scalars(asked).one()
        return source
