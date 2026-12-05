"""A person's alarms switch on their profile (F142.1), read by the alarms'
next reconcile (`AlarmService`)."""

from app.models import User


class NotificationSettingsService:
    """Turns a person's alarms switch."""

    def switch_alarms(self, person: User, on: bool) -> None:
        """Turn `person`'s alarms switch, which writes nothing else: off
        pushes them no alarm, and on again alarms, at the alarms' next
        reconcile, a condition begun after their last alarm (DB 238)."""
        person.alarms = on
