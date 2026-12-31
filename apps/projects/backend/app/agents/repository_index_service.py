"""Where each repository of the fleet sits (F173): every repository an
environment holds, its own or an extra its `.kubecoder/config.yaml` clones,
with the environments that hold it, read off the controller's list of
environments at each call and kept nowhere (F173.2).

Its repository is `owner/Name`, as GitHub names it: never the record's
Repository, a checkout's folder name.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.agents.controller_environments import ControllerEnvironments
from app.agents.controller_shapes import DeclaredRepo, ReportedEnvironment
from app.exceptions import InvalidOperationException

_GITHUB_URL = re.compile(
    r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"(?P<repo>[^/]+/[^/]+?)(?:\.git)?/?",
    re.IGNORECASE,
)
"""A GitHub repository's HTTPS or SSH address, with or without `.git` and a
trailing `/`."""


@dataclass(frozen=True)
class RepositoryHolder:
    """An environment holding a repository, and its checkout of it."""

    env_id: str
    name: str | None
    status: str
    """In the controller's words, a status Pilot does not know included."""
    managed_by: str | None
    dir: str
    shared: bool


@dataclass(frozen=True)
class HolderGroup:
    """The environments of one repository that hold a repository."""

    repo: str
    """Their own repository, `owner/Name`."""
    own: bool
    """The repository they hold is their own."""
    environments: tuple[RepositoryHolder, ...]
    """In the controller's order."""


@dataclass(frozen=True)
class IndexedRepository:
    repo: str
    """`owner/Name`, in the case of the environment that has it as its own,
    else of the first that holds it; a URL that is not GitHub's, as written."""
    holders: tuple[HolderGroup, ...]
    """Its own environments' group first, where it has any, then the others
    by their repository, case-blind."""


@dataclass(frozen=True)
class RepositoryIndex:
    repositories: tuple[IndexedRepository, ...]
    """By name, case-blind."""
    unprojectable: tuple[str, ...]
    """The environments the controller could not describe: a repository the
    index does not answer may sit in one of them."""


_Holding = tuple[ReportedEnvironment, DeclaredRepo]


class RepositoryIndexService:
    def __init__(
        self,
        controller_environments: Callable[[], ControllerEnvironments],
        controller_configured: bool,
    ) -> None:
        """
        Args:
            controller_environments: Builds the controller's client, at the call
            controller_configured: False refuses every read
        """
        self._controller_environments = controller_environments
        self._controller_configured = controller_configured

    def index(self, text: str | None = None) -> RepositoryIndex:
        """The index, from one read of the controller's list of environments,
        whatever their status: with `text`, the repositories whose name holds
        it, case-blind, each with all its holders.

        Raises:
            InvalidOperationException: No controller is configured
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        if not self._controller_configured:
            raise InvalidOperationException(
                "read the index of the fleet's repositories",
                "no controller is configured",
            )
        listing = self._controller_environments().list_environments()
        names: dict[str, str] = {}
        for environment in listing.items:
            names.setdefault(environment.repo.casefold(), environment.repo)
        own_names = dict(names)
        holdings: dict[str, list[_Holding]] = {}
        for environment in listing.items:
            primary, *extras = environment.repos
            holdings.setdefault(environment.repo.casefold(), []).append(
                (environment, primary)
            )
            for extra in extras:
                repo = _repository(extra.url)
                names.setdefault(repo.casefold(), repo)
                holdings.setdefault(repo.casefold(), []).append((environment, extra))
        wanted = None if text is None else text.casefold()
        repositories = [
            IndexedRepository(names[key], _groups(key, held, own_names))
            for key, held in holdings.items()
            if wanted is None or wanted in key
        ]
        repositories.sort(key=lambda entry: (entry.repo.casefold(), entry.repo))
        return RepositoryIndex(tuple(repositories), tuple(listing.unprojectable))


def _repository(url: str) -> str:
    """The repository an extra's URL names: `owner/Name` for GitHub's, else
    the URL as written."""
    match = _GITHUB_URL.fullmatch(url)
    return url if match is None else match["repo"]


def _groups(
    key: str, held: list[_Holding], own_names: dict[str, str]
) -> tuple[HolderGroup, ...]:
    """The holdings of the repository `key`, grouped by their environment's
    own repository, each group in the controller's order."""
    grouped: dict[str, list[RepositoryHolder]] = {}
    for environment, declared in held:
        grouped.setdefault(environment.repo.casefold(), []).append(
            RepositoryHolder(
                env_id=environment.env_id,
                name=environment.name,
                status=environment.status,
                managed_by=environment.managed_by,
                dir=declared.dir,
                shared=declared.shared,
            )
        )
    groups = [
        HolderGroup(own_names[owner], owner == key, tuple(environments))
        for owner, environments in grouped.items()
    ]
    groups.sort(key=lambda group: (not group.own, group.repo.casefold(), group.repo))
    return tuple(groups)
