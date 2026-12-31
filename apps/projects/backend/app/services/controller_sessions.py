"""Pilot's client of the KubeCoder controller, its half on sessions (design 2 §2,
§14): a headless session's calls, and its response stream on `format=raw`, an
iterator of frames. The half on environments and on the files in them is Agents'
(`app/agents/controller_environments.py`)."""

from __future__ import annotations

from app.services.controller_problems import ControllerProblem, ControllerProblemType
from app.services.controller_session_shapes import (
    HeadlessCreateRequest,
    RawFrame,
    ResponseFrame,
    SessionLog,
    SessionSnapshot,
    response_frame,
)
from app.services.controller_stream import ControllerStream
from app.services.controller_transport import (
    STREAM_READ_TIMEOUT_SECONDS,
    ControllerTransport,
    parse_answer,
    path_segment,
)


class ControllerSessions:
    """The controller's calls on sessions, each failing as the transport says."""

    def __init__(self, transport: ControllerTransport) -> None:
        self._transport = transport

    def create_headless_session(
        self, env_id: str, request: HeadlessCreateRequest
    ) -> SessionSnapshot:
        operation = f"create a headless session in environment {env_id}"
        response = self._transport.call(
            "POST",
            f"/environments/{path_segment(env_id)}/sessions/headless",
            operation,
            expect=(200,),
            json_body=request.model_dump(by_alias=True, exclude_none=True),
        )
        return parse_answer(SessionSnapshot, response.text, operation)

    def send_message(self, env_id: str, name: str, message: str) -> None:
        """Send a turn: on return, the session is `busy` with it."""
        self._transport.call(
            "POST",
            f"{_headless(env_id, name)}/messages",
            f"send a turn to session {name} in environment {env_id}",
            expect=(202,),
            json_body={"message": message},
        )

    def interrupt(self, env_id: str, name: str) -> None:
        self._transport.call(
            "POST",
            f"{_headless(env_id, name)}/interrupt",
            f"interrupt session {name} in environment {env_id}",
            expect=(204,),
        )

    def end_session(self, env_id: str, name: str) -> None:
        """End the session, deleting its files; ending one already gone is a no-op."""
        self._transport.call(
            "DELETE",
            _session(env_id, name),
            f"end session {name} in environment {env_id}",
            expect=(204,),
        )

    def get_session(self, env_id: str, name: str) -> SessionSnapshot:
        operation = f"read session {name} in environment {env_id}"
        response = self._transport.call(
            "GET", _session(env_id, name), operation, expect=(200,)
        )
        return parse_answer(SessionSnapshot, response.text, operation)

    def get_session_holding(
        self, env_id: str, name: str, conversation_id: str | None
    ) -> SessionSnapshot:
        """The headless session `name` while it holds the conversation
        `conversation_id`; any headless one for None, a Session whose first
        turn has named none yet.

        KubeCoder gives a name an end or a restart freed to the next create,
        and a send names no conversation, so a name holding another
        conversation, or an interactive session, is the controller session
        gone, as a `404` is.

        Raises:
            ControllerProblem: `not-found` for a session gone, or one holding
                another conversation or none
        """
        snapshot = self.get_session(env_id, name)
        if snapshot.mode == "headless" and (
            conversation_id is None or snapshot.session_id == conversation_id
        ):
            return snapshot
        if snapshot.mode != "headless":
            cause = f"session {name} is an interactive session"
        else:
            held = snapshot.session_id or None
            cause = (
                f"session {name} holds conversation {held or 'none'}, "
                f"not {conversation_id}"
            )
        raise ControllerProblem(
            f"read session {name} in environment {env_id}",
            ControllerProblemType.NOT_FOUND,
            f"session {name} holds another conversation",
            cause=cause,
        )

    def read_log(
        self, env_id: str, name: str, head: int | None = None, tail: int | None = None
    ) -> list[str]:
        """The session's condensed log lines: the first `head`, the last `tail`."""
        operation = f"read the log of session {name} in environment {env_id}"
        params: dict[str, str | int] = {
            key: value
            for key, value in (("head", head), ("tail", tail))
            if value is not None
        }
        response = self._transport.call(
            "GET",
            f"{_headless(env_id, name)}/log",
            operation,
            expect=(200,),
            params=params,
        )
        return parse_answer(SessionLog, response.text, operation).lines

    def open_response_stream(
        self, env_id: str, name: str, offset: int, wait_ms: int | None = None
    ) -> ControllerStream[ResponseFrame]:
        """The turn's raw lines from `offset` on, then its result: open it after
        the send's `202`, or it delivers the previous turn's buffered result.
        With `wait_ms` it ends at that bound with an `incomplete` frame."""
        operation = (
            f"read the response stream of session {name} in environment {env_id}"
        )
        params: dict[str, str | int] = {"format": "raw", "offset": offset}
        if wait_ms is not None:
            params["waitMs"] = wait_ms
        response = self._transport.call(
            "GET",
            f"{_headless(env_id, name)}/response",
            operation,
            expect=(200,),
            params=params,
            timeout=STREAM_READ_TIMEOUT_SECONDS,
            stream=True,
        )
        return ControllerStream(
            response,
            operation,
            lambda event: response_frame(event, operation),
            lambda frame: not isinstance(frame, RawFrame),
            "the stream ended before the turn's result",
        )


def _session(env_id: str, name: str) -> str:
    return f"/environments/{path_segment(env_id)}/sessions/{path_segment(name)}"


def _headless(env_id: str, name: str) -> str:
    return (
        f"/environments/{path_segment(env_id)}/sessions/headless/{path_segment(name)}"
    )
