"""The transport of Pilot's client of the KubeCoder controller (design 2 §14,
D10): one synchronous way to it, on which both halves of the client stand, and
what an answer is read with. The contract is KubeCoder's
`docs/api/controller-api.md` and `docs/api/worker-api.md`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic.alias_generators import to_camel

from app.core_exceptions import ExternalServiceException
from app.services.controller_outage import ControllerOutage
from app.services.controller_problems import (
    PROBLEM_STATUS,
    ControllerProblem,
    ControllerUnreachable,
    problem_reason,
)
from app.services.health_service import CheckResult, CheckStatus, HealthService

STREAM_READ_TIMEOUT_SECONDS = 60
"""A stream silent this long has dropped; the controller's keepalive is every 20 s."""

WAIT_MS_CAP = 3_600_000
"""The longest `waitMs` the controller holds a call for; it clamps a longer one."""

FILE_SIZE_CAP = 16 * 1024 * 1024
"""The most bytes a file route reads or writes: `413 file-too-large` past it."""

CONTENT_SHA256_HEADER = "KubeCoder-Content-Sha256"
"""The header a file read or write answers with: the bytes' lowercase hex SHA-256."""

WAIT_HEADER = "KubeCoder-Wait"
"""The header a held call of an op route answers with: `answered` when the
environment it carries satisfies the wait, `not-answered` when the wait ran out
first."""

LISTING_PAGE_CAP = 1000
"""The most entries a page of a folder's listing holds: its `limit`'s bound."""

CALL_TIMEOUT_SECONDS = 30
"""How long a call waits for its answer, beside the wait it asks for."""

_CONNECT_TIMEOUT_SECONDS = 10
_READINESS_TIMEOUT_SECONDS = 2


class ControllerModel(BaseModel):
    """A shape of the controller's: camelCase on the wire, fields Pilot reads."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="ignore", frozen=True
    )


class _ProblemData(ControllerModel):
    type: str | None = None
    title: str | None = None
    detail: str | None = None


class ControllerTransport:
    """The way to the KubeCoder controller, under Pilot's named client credential:
    what each call of the client's two halves goes by, Agents' on environments and
    files (`ControllerEnvironments`) and the one on sessions
    (`ControllerSessions`).

    A call the controller answers with a problem its callers switch on raises
    ControllerProblem; a call it does not answer raises ControllerUnreachable
    and turns the outage on; any other failure raises ExternalServiceException.
    A stream that drops once its call was answered turns nothing on.
    """

    def __init__(
        self,
        base_url: str,
        token: str,
        health_service: HealthService,
        outage: ControllerOutage,
        ca_file: Path | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._outage = outage
        self._headers = {"Authorization": f"Bearer {token}"}
        self._verify: str | bool = str(ca_file) if ca_file is not None else True
        # Not critical: Pilot serves its record without the controller.
        health_service.register_check(
            "controller", self.check_readiness, critical=False
        )

    def check_readiness(self) -> CheckResult:
        """Readiness check: the controller answers its own `/readyz`."""
        response = requests.get(
            f"{self._base_url}/readyz",
            timeout=_READINESS_TIMEOUT_SECONDS,
            verify=self._verify,
        )
        if response.status_code != 200:
            return CheckResult(
                CheckStatus.ERROR, f"the controller answered {response.status_code}"
            )
        return CheckResult(CheckStatus.OK)

    def probe(self) -> None:
        """The gate's probe (design 2 §13.4): returns once the controller
        answers its own `/readyz` with `200`."""
        self.call(
            "GET",
            "/readyz",
            "probe the controller",
            expect=(200,),
            timeout=_READINESS_TIMEOUT_SECONDS,
        )

    def call(
        self,
        method: str,
        path: str,
        operation: str,
        *,
        expect: tuple[int, ...],
        params: dict[str, str | int] | None = None,
        json_body: dict[str, Any] | None = None,
        content: bytes | None = None,
        timeout: float = CALL_TIMEOUT_SECONDS,
        stream: bool = False,
    ) -> requests.Response:
        """The controller's answer to one call, its status one of `expect`: its
        body unread with `stream`, for a ControllerStream.

        Raises:
            ControllerProblem: The controller refused it with a problem its
                callers switch on
            ControllerUnreachable: The controller did not answer
            ExternalServiceException: The controller failed otherwise
        """
        headers = self._headers
        if content is not None:
            headers = {**headers, "Content-Type": "application/octet-stream"}
        try:
            response = requests.request(
                method,
                f"{self._base_url}{path}",
                params=params,
                json=json_body,
                data=content,
                headers=headers,
                timeout=(_CONNECT_TIMEOUT_SECONDS, timeout),
                stream=stream,
                verify=self._verify,
            )
        except requests.RequestException as error:
            self._outage.call_unanswered()
            raise ControllerUnreachable(
                operation, f"the controller did not answer: {error}"
            ) from error
        if response.status_code in expect:
            return response
        failure = _failure(operation, response)
        response.close()
        if isinstance(failure, ControllerUnreachable):
            self._outage.call_unanswered()
        raise failure


def parse_answer[ModelT: BaseModel](
    model: type[ModelT], data: str, operation: str
) -> ModelT:
    """`data`, the controller's answer to `operation`, as a `model`.

    Raises:
        ExternalServiceException: It is none
    """
    try:
        return model.model_validate_json(data)
    except ValidationError as error:
        raise ExternalServiceException(
            operation, f"the controller's answer does not parse: {error}"
        ) from error


def path_segment(value: str) -> str:
    """`value` as one segment of a call's path."""
    return quote(value, safe="")


def _failure(operation: str, response: requests.Response) -> ExternalServiceException:
    """What a status the call did not expect means: a 5xx without the
    controller's own problem+json is not the controller's answer."""
    problem = _ProblemData()
    if response.headers.get("Content-Type", "").startswith("application/problem+json"):
        problem = parse_answer(_ProblemData, response.text, operation)
    elif response.status_code >= 500:
        return ControllerUnreachable(
            operation,
            f"the controller did not answer: {response.status_code} "
            f"{response.reason}, not the controller's own",
        )
    title = problem.title or response.reason
    for known, status in PROBLEM_STATUS.items():
        if problem.type == known and response.status_code == status:
            return ControllerProblem(operation, known, title, problem.detail)
    answer = " ".join(
        str(part) for part in (response.status_code, problem.type) if part
    )
    return ExternalServiceException(
        operation,
        f"the controller answered {answer}: {problem_reason(title, problem.detail)}",
    )
