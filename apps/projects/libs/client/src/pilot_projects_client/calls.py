"""Projects, as another app's backend calls it."""

from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from pilot_projects_client.errors import NotLetInError, RefusedError, UnavailableError
from pilot_projects_client.items import ItemsQuerySchema, ItemsSchema
from pilot_projects_client.projects import (
    ProjectQuerySchema,
    ProjectSchema,
    ProjectsQuerySchema,
    ProjectsSchema,
    StartedProjectSchema,
    StartProjectSchema,
)
from pilot_projects_client.work import WorkItemQuerySchema, WorkItemSchema

ENVIRONMENT_HEADER = "X-Pilot-Environment"
SESSION_HEADER = "X-Pilot-Session"
"""The two headers by which a call says where it comes from."""

SECONDS = 300.0
"""How long Projects has for its answer, where the caller asks for no less."""

_CONNECT_SECONDS = 5.0

# How Projects answers whoever calls, where it doesn't let them in.
_NOT_LET_IN = (401, 403)


@dataclass(frozen=True)
class Call:
    """How a call is made: as whom, from where, and for how long at most."""

    token: str | None = field(repr=False)
    """The calling app's own, which Core gives it. None where nobody signs in, as in the
    dev stack."""
    environment: str | None = None
    """The id of the environment that the call comes from, where it comes from one."""
    session: str | None = None
    """The name of the session there that it comes from."""
    seconds: float = SECONDS
    """How long Projects has for its answer."""

    def headers(self) -> dict[str, str]:
        """What the call says of itself, without what it doesn't know."""
        said = {
            "Authorization": self.token and f"Bearer {self.token}",
            ENVIRONMENT_HEADER: self.environment,
            SESSION_HEADER: self.session,
        }
        return {name: value for name, value in said.items() if value}

    def timeout(self) -> httpx.Timeout:
        return httpx.Timeout(self.seconds, connect=min(self.seconds, _CONNECT_SECONDS))


class _RefusalSchema(BaseModel):
    """The words that Projects says no in."""

    error: str
    code: str | None = None


class Projects:
    """The calls of Projects' API, at the address of its backend or of Pilot's site,
    `https://pilot.example.com`. It may be called from any thread, and it blocks until
    Projects answers, so an app with an event loop calls it on a thread.

    Every call is sent once, since one without an answer may have been done.

    Raises, whichever is called:
        NotLetInError: the app isn't let in with the token.
        RefusedError: Projects refuses what it is asked, and says why.
        UnavailableError: Projects gave no answer that is of any use.
    """

    def __init__(self, url: str) -> None:
        self._http = httpx.Client(base_url=url)

    def projects(self, call: Call, *, archived: bool = False) -> ProjectsSchema:
        """Every project that Pilot manages but the archived ones, or those alone."""
        asked = ProjectsQuerySchema(archived=archived)
        return self._ask(
            call, "GET", "/api/projects/list", ProjectsSchema, params=_sent(asked)
        )

    # What Projects can refuse in what it is asked isn't checked here, so that it says so
    # in its own words: hence each `model_construct`.

    def project(self, call: Call, project: str) -> ProjectSchema:
        """One project as it stands now, with its open work, by its id, its folder or a
        link."""
        asked = ProjectQuerySchema.model_construct(project=project)
        return self._ask(
            call, "GET", "/api/projects/project", ProjectSchema, params=_sent(asked)
        )

    def items(
        self,
        call: Call,
        project: str,
        *,
        open_only: bool = True,
        kind: str | None = None,
    ) -> ItemsSchema:
        """The open items of a project, or every one, and those of one kind alone where
        one is given."""
        asked = ItemsQuerySchema.model_construct(
            project=project, open_only=open_only, kind=kind
        )
        return self._ask(
            call, "GET", "/api/projects/project-items", ItemsSchema, params=_sent(asked)
        )

    def start_project(
        self,
        call: Call,
        brief: str,
        *,
        title: str | None = None,
        person: str | None = None,
        autopilot: bool = False,
        unattended: bool = False,
    ) -> StartedProjectSchema:
        """Starts a project with its first message, as the service that calls. Without an
        answer it may have been started all the same."""
        asked = StartProjectSchema.model_construct(
            brief=brief,
            title=title,
            person=person,
            autopilot=autopilot,
            unattended=unattended,
        )
        return self._ask(
            call, "POST", "/api/projects/start", StartedProjectSchema, json=_sent(asked)
        )

    def work_item(
        self,
        call: Call,
        *,
        link: str | None = None,
        project: str | None = None,
        number: int | None = None,
    ) -> WorkItemSchema:
        """One work item as it stands now, by a link alone, or by its project and its
        number there."""
        asked = WorkItemQuerySchema.model_construct(
            link=link, project=project, number=number
        )
        return self._ask(
            call,
            "GET",
            "/api/projects/work-item",
            WorkItemSchema,
            params=_sent(asked),
        )

    def _ask[Answer: BaseModel](
        self,
        call: Call,
        method: str,
        address: str,
        shape: type[Answer],
        **sent: Any,
    ) -> Answer:
        """The good answer to a call, in its shape."""
        try:
            answer = self._http.request(
                method,
                address,
                headers=call.headers(),
                timeout=call.timeout(),
                **sent,
            )
        except httpx.HTTPError as error:
            raise UnavailableError(f"Projects didn't answer: {error!r}") from error
        if not answer.is_success:
            raise _said_no(answer)
        try:
            return shape.model_validate_json(answer.content)
        except ValidationError as error:
            raise UnavailableError(
                f"Projects' answer at {address} can't be read: {error}"
            ) from error


def _sent(asked: BaseModel) -> dict[str, Any]:
    """What a call is asked with, as it is sent: without what the caller leaves open."""
    return asked.model_dump(mode="json", by_alias=True, exclude_none=True)


def _said_no(answer: httpx.Response) -> Exception:
    """What an answer is that isn't a good one: a refusal where Projects has a code for
    it. An older Projects, which doesn't have the call yet, has none."""
    try:
        said = _RefusalSchema.model_validate_json(answer.content)
    except ValidationError:
        return UnavailableError(f"Projects answered {answer.status_code}")
    if said.code is None or answer.is_server_error:
        return UnavailableError(f"Projects answered {answer.status_code}: {said.error}")
    refusal = NotLetInError if answer.status_code in _NOT_LET_IN else RefusedError
    return refusal(answer.status_code, said.code, said.error)
