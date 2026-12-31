"""Core, as this app calls it: at one address, and signed in as itself."""

from collections.abc import Callable, Iterable
from uuid import UUID

from pilot_core_client.apps import AppSchema
from pilot_core_client.channel_sender import ChannelSender
from pilot_core_client.core import Core
from pilot_core_client.kept import KeptToken
from pilot_core_client.list_sender import (
    ListSender,
    badges_sender,
    conditions_sender,
)
from pilot_core_client.lists import (
    BadgeSchema,
    BadgesSchema,
    ConditionSchema,
    ConditionsSchema,
)
from pilot_core_client.people import UserSchema, UsersSchema

_THIS_APP = "projects"
"""This app in Core's list of the apps."""


class CoreService:
    """Gives what Core has of the Users, what this app needs to follow its events, and
    what sends this app's own to the pages and what stands now to Core, tells Core how
    this app is, and gives how all of them are. It may be called from any thread."""

    def __init__(
        self,
        url: str | None,
        sign_in_enabled: bool,
        client_id: str,
        client_secret: str,
    ) -> None:
        """
        Args:
            url: Where Core answers. Without it there is no Core, and nothing of it
                may be asked for
            sign_in_enabled: Whether Core signs people in. Where it doesn't it gives
                an app no token either, and takes its calls without one
            client_id: This app's own name there
            client_secret: The secret that goes with it
        """
        self._core = None if url is None else Core(url)
        self._token: Callable[[], str] | None = None
        if self._core is not None and sign_in_enabled:
            core = self._core
            self._token = KeptToken(
                lambda: core.app_token(client_id, client_secret)
            ).token

    @property
    def there_is_one(self) -> bool:
        return self._core is not None

    @property
    def token(self) -> Callable[[], str] | None:
        """What gives the token that this app signs in with, asked for at each call,
        and None where nobody signs in. It raises as the calls below do."""
        return self._token

    @property
    def events_url(self) -> str:
        """Where Core's events are."""
        return self._there().events_url

    def channel_sender(
        self,
        *,
        report_problem: Callable[[str, str], None],
        end_problem: Callable[[str], None],
        retry: float,
        first_pause: float,
    ) -> ChannelSender:
        """What sends this app's events on Core's channels, which is made once and not
        started here. Its arguments are `ChannelSender`'s."""
        return ChannelSender(
            self._there(),
            _THIS_APP,
            token=self._token,
            report_problem=report_problem,
            end_problem=end_problem,
            retry=retry,
            first_pause=first_pause,
        )

    def badges_sender(
        self,
        source: str,
        read: Callable[[UUID | None], Iterable[BadgeSchema]],
        *,
        every: float,
        retry: float,
    ) -> ListSender[BadgesSchema]:
        """What sends the badges of a source of this app's, which is made once for each and
        not started here. Its arguments are those of the client package's function."""
        return badges_sender(
            self._there(),
            _THIS_APP,
            source,
            read,
            token=self._token,
            every=every,
            retry=retry,
        )

    def conditions_sender(
        self,
        source: str,
        read: Callable[[], Iterable[ConditionSchema]],
        *,
        every: float,
        retry: float,
    ) -> ListSender[ConditionsSchema]:
        """What sends the conditions of a source of this app's, which is made once for each
        and not started here. Its arguments are those of the client package's function."""
        return conditions_sender(
            self._there(),
            _THIS_APP,
            source,
            read,
            token=self._token,
            every=every,
            retry=retry,
        )

    def users(self) -> UsersSchema:
        """Every User, and up to which event they are current.

        Raises:
            RefusedError: Core doesn't let this app in.
            UnavailableError: Core didn't answer.
        """
        return self._there().users(self._token and self._token())

    def user(self, subject: str) -> UserSchema | None:
        """The User who signs in with `subject`, and None where Core has nobody who
        does.

        Raises:
            RefusedError: Core doesn't let this app in.
            UnavailableError: Core didn't answer.
        """
        return self._there().user(subject, self._token and self._token())

    def apps(self) -> list[AppSchema]:
        """How Pilot's apps are, as each last told Core.

        Raises:
            RefusedError: Core doesn't let this app in.
            UnavailableError: Core didn't answer.
        """
        return self._there().apps(self._token and self._token())

    def tell(self, without_trouble_seconds: float) -> None:
        """Tell for how long this app has been without trouble.

        Raises:
            RefusedError: Core doesn't let this app in, or takes it for another one.
            UnavailableError: Core didn't answer.
        """
        self._there().tell(
            _THIS_APP, without_trouble_seconds, self._token and self._token()
        )

    def _there(self) -> Core:
        assert self._core is not None, "There is no Core: CORE_URL is empty"
        return self._core
