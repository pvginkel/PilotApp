"""The tiny app that Core's own tests have to test with: a harbour, which writes a log, has
messages for people and tells everyone of its weather. Its backend is on Core's client
package, as every app's is, and its page asks Core for the channel of the log.

It stands in for no app of Pilot's, and none has its name. A test puts it on the list of its
own Core."""

import threading
import time
from collections.abc import Callable
from contextlib import suppress
from functools import partial
from typing import Any, Self
from uuid import UUID

import httpx
from pilot_core_client.channel_sender import ChannelSender
from pilot_core_client.core import Core
from pilot_core_client.kept import KeptToken
from pilot_core_client.list_sender import badges_sender, conditions_sender
from pilot_core_client.lists import BadgeSchema, ConditionSchema

from app.app_config import AppSettings
from tests.support.channels import EndedBeforeReady, Json, Site
from tests.support.signing_core import SigningCore

HARBOUR = "harbour"

CLIENT = ("example-harbour", "the-secret-of-the-harbour")
"""The name and the secret that it signs in to Core with."""

LOG = "harbour/log"
"""The channel of its log."""

ENTRY = "harbour"
"""Its entry of the navigation, where a message for somebody shows as a dot."""

_ITS_LIST = AppSettings.load(
    {"HARBOUR_CLIENT_ID": CLIENT[0]}, apps={HARBOUR: "HARBOUR_CLIENT_ID"}
)


class ItsCore:
    """A Core that has the tiny app on its list, and which a test ends and has come back: a
    new one, at the same address and on the same database, as behind a roll."""

    def __init__(
        self, make: Callable[..., SigningCore], database_url: str, **other: Any
    ) -> None:
        self._make = partial(make, _ITS_LIST, database_url=database_url, **other)
        self._is(self._make())

    def end(self) -> None:
        self.core.container.lifecycle_coordinator().shutdown()
        self.core.stop()

    def come_back(self) -> None:
        self._is(self._make(in_place_of=self.core))

    def _is(self, core: SigningCore) -> None:
        self.core = core
        signs_in = core.settings.oidc_enabled
        if signs_in:
            core.container.auth_service().read_at_first()
            core.keycloak.add_service(*CLIENT, ["editor"])
        self.site = Site(core.url, core.app, core if signs_in else None)


class TinyApp:
    """Its backend, from `start()` to `stop()`, or for as long as a `with` lasts."""

    def __init__(
        self,
        url: str,
        *,
        signs_in: bool = True,
        token: Callable[[], str] | None = None,
        source: str = HARBOUR,
        every: float = 60,
        **channels: Any,
    ) -> None:
        """
        Args:
            url: Where Core is.
            signs_in: Whether it has a token of its own, which is by its name and secret.
            token: What gives it another one than that.
            source: What the names of its sources begin with.
            every: How long after a whole list the next one is sent.
            channels: What `ChannelSender` takes, in place of the pauses of a test.
        """
        self.core = Core(url)
        if signs_in and token is None:
            token = KeptToken(lambda: self.core.app_token(*CLIENT)).token

        self.log: list[str] = []
        """What it has saved, before Core or a page hears of it."""
        self.messages: set[UUID] = set()
        """Those who have one to read."""
        self.weather: list[ConditionSchema] = []

        self.channels = ChannelSender(
            self.core,
            HARBOUR,
            token=token,
            **{"retry": 0.05, "first_pause": 0.05} | channels,
        )
        self.badges = badges_sender(
            self.core,
            HARBOUR,
            f"{source}/messages",
            self._badges,
            token=token,
            every=every,
            retry=0.05,
        )
        self.conditions = conditions_sender(
            self.core,
            HARBOUR,
            f"{source}/weather",
            lambda: self.weather,
            token=token,
            every=every,
            retry=0.05,
        )
        self._parts = (self.channels, self.badges, self.conditions)

    def start(self) -> None:
        for part in self._parts:
            part.start()

    def stop(self) -> None:
        for part in self._parts:
            part.stop()
        # As its process ends. A server of a test's waits for the end of each connection.
        self.core._http.close()

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()

    def write(self, line: str) -> None:
        """Writes a line in the log, and tells the pages how far it goes now."""
        self.log.append(line)
        self.channels.send(LOG, "log_grew", {"up_to": len(self.log)})

    def leave_a_message(self, user_id: UUID) -> None:
        self.messages.add(user_id)
        self.badges.changed(user_id)

    def take_a_message(self, user_id: UUID) -> None:
        self.messages.remove(user_id)
        self.badges.changed(user_id)

    def have_weather(self, *weather: Json) -> None:
        self.weather = [ConditionSchema.model_validate(each) for each in weather]
        self.conditions.changed()

    def _badges(self, user_id: UUID | None) -> list[BadgeSchema]:
        asked = self.messages if user_id is None else self.messages & {user_id}
        return [BadgeSchema(user_id=each, entry=ENTRY) for each in asked]


def log_grew(up_to: int) -> Json:
    """The event of a log of so many lines, as a page gets it."""
    return {"type": "log_grew", "payload": {"up_to": up_to}, "channel": LOG}


class TinyPage:
    """Its page, which shows how long the log is. It does what every page does: it asks for
    the channel, reads what the app has once that is confirmed, and follows from there. Each
    time its stream ends it does so again."""

    def __init__(self, site: Site, app: TinyApp) -> None:
        self._site = site
        self._app = app
        self.shown = -1
        self.reads = 0
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def open(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._closed.set()
        self._thread.join(10)

    def _run(self) -> None:
        while not self._closed.is_set():
            # Its stream ends, or Core is away.
            with suppress(httpx.HTTPError, StopIteration, EndedBeforeReady):
                self._follow()
            time.sleep(0.01)

    def _follow(self) -> None:
        with self._site.page(LOG, request_id="tiny") as page:
            self.shown = len(self._app.log)
            self.reads += 1
            while not self._closed.is_set():
                name, event = page.frame()
                if name == "message":
                    # One of before the read can come behind it.
                    self.shown = max(self.shown, event["payload"]["up_to"])
