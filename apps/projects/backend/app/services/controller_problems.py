"""The problems the KubeCoder controller answers a call with, and its silence:
what both halves of its client raise (`ControllerTransport`)."""

from enum import StrEnum

from app.core_exceptions import ExternalServiceException


class ControllerProblemType(StrEnum):
    """The controller's problem types its callers switch on."""

    NOT_FOUND = "not-found"
    CONFLICT = "conflict"
    NAME_CONFLICT = "name-conflict"
    SESSION_BUSY = "session-busy"
    ADMISSION_BLOCKED = "admission-blocked"
    NAMESPACE_NOT_WHITELISTED = "namespace-not-whitelisted"
    VALIDATION_ERROR = "validation-error"
    CAPABILITY_UNAVAILABLE = "capability-unavailable"
    WORKER_UNREACHABLE = "worker-unreachable"
    ENVIRONMENT_UNREADABLE = "environment-unreadable"
    PATH_OUTSIDE_WORK = "path-outside-work"
    NOT_A_FILE = "not-a-file"
    NOT_A_DIRECTORY = "not-a-directory"
    FILE_TOO_LARGE = "file-too-large"
    GITHUB_UNREACHABLE = "github-unreachable"


PROBLEM_STATUS = {
    ControllerProblemType.NOT_FOUND: 404,
    ControllerProblemType.CONFLICT: 409,
    ControllerProblemType.NAME_CONFLICT: 409,
    ControllerProblemType.SESSION_BUSY: 409,
    ControllerProblemType.ADMISSION_BLOCKED: 409,
    ControllerProblemType.NAMESPACE_NOT_WHITELISTED: 403,
    ControllerProblemType.VALIDATION_ERROR: 422,
    ControllerProblemType.CAPABILITY_UNAVAILABLE: 409,
    ControllerProblemType.WORKER_UNREACHABLE: 502,
    ControllerProblemType.ENVIRONMENT_UNREADABLE: 503,
    ControllerProblemType.PATH_OUTSIDE_WORK: 403,
    ControllerProblemType.NOT_A_FILE: 409,
    ControllerProblemType.NOT_A_DIRECTORY: 409,
    ControllerProblemType.FILE_TOO_LARGE: 413,
    ControllerProblemType.GITHUB_UNREACHABLE: 502,
}
"""The status each comes with: another one's is no such problem."""


class ControllerProblem(ExternalServiceException):
    """The controller answered with a problem its callers switch on.

    A request that lets it through is answered 502, as for any failing upstream.
    """

    def __init__(
        self,
        operation: str,
        problem_type: ControllerProblemType,
        title: str,
        detail: str | None = None,
        *,
        cause: str | None = None,
    ) -> None:
        """`cause` replaces the controller's answer as what went wrong, for a
        problem Pilot reads from an answer that is no problem."""
        self.problem_type = problem_type
        self.title = title
        self.detail = detail
        super().__init__(
            operation,
            cause
            or f"the controller answered {PROBLEM_STATUS[problem_type]} "
            f"{problem_type}: {problem_reason(title, detail)}",
        )


class ControllerUnreachable(ExternalServiceException):
    """The controller did not answer: a connection error, a timeout, or a 5xx
    without its own problem+json, which an ingress in front of it writes. The
    call turned the outage on (review O2)."""


def problem_reason(title: str, detail: str | None) -> str:
    """What a problem says went wrong, in the controller's words."""
    return title if detail is None else f"{title}; {detail}"
