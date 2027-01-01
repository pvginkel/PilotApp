"""A call to Agents that gets no answer, or something that happens before its caller has the
answer, as a test causes it at the call. The real Agents runs, and nothing stands in for it
(D426)."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from app.agents.calls import Agents
from app.core_exceptions import ExternalServiceException
from app.services.container import ServiceContainer
from app.services.controller_problems import ControllerUnreachable

no_answer = pytest.mark.parametrize(
    "arrived",
    [pytest.param(False, id="never-arrived"), pytest.param(True, id="answer-lost")],
)
"""The two ways in which a call gets no answer, a test's `arrived`."""


@contextmanager
def unanswered(
    container: ServiceContainer, call: str, *, arrived: bool, after: int = 0
) -> Iterator[list[tuple[Any, ...]]]:
    """While it is open, no `call`, a method's name, that is made of
    ``container``'s Agents gets an answer, but for the first `after`: with
    `arrived` Agents does what it is asked and the answer is lost, whatever it was,
    else Agents never hears of it. Whoever calls meets what `Agents` says of no
    answer at all. What each such call was given, in the list it yields."""
    agents: Agents = container.agents()
    made = getattr(agents, call)
    outage = container.controller_outage()
    lost: list[tuple[Any, ...]] = []
    answered = 0

    def silent(*args: Any, **kwargs: Any) -> Any:
        nonlocal answered
        if answered < after:
            answered += 1
            return made(*args, **kwargs)
        lost.append(args)
        if arrived:
            try:
                made(*args, **kwargs)
            except ExternalServiceException:
                pass  # a refusal, which is lost as any other answer is
        outage.call_unanswered()
        raise ControllerUnreachable(f"have {call} of Agents", "Agents did not answer")

    # On this container's Agents alone, in place of the class's own.
    setattr(agents, call, silent)
    try:
        yield lost
    finally:
        delattr(agents, call)


@contextmanager
def behind(
    container: ServiceContainer, call: str, act: Callable[[], None]
) -> Iterator[None]:
    """While it is open, `act` is done once behind the first `call`, a method's name, that
    ``container``'s Agents answers, before whoever made it goes on."""
    agents: Agents = container.agents()
    made = getattr(agents, call)
    pending = [act]

    def answered(*args: Any, **kwargs: Any) -> Any:
        answer = made(*args, **kwargs)
        if pending:
            pending.pop()()
        return answer

    setattr(agents, call, answered)
    try:
        yield
    finally:
        delattr(agents, call)
    assert not pending, f"{call} was never made"
