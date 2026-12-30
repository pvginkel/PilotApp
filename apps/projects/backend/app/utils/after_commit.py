"""Side effects that must wait until the request's transaction has committed.

Service code calls :func:`after_commit` to schedule a callback — an outbound
notification, a cache purge, a pipeline trigger — that must only happen once
the request's database writes are durable. The ``teardown_request`` handler in
``create_app()`` runs the callbacks after a successful commit and drops them on
rollback, then clears them either way. Off the request path,
``app.database.scoped_session`` (and ``BaseSessionTask``, which uses it) does
the same for its own commit.

The callbacks live in a ``ContextVar``, not Flask's ``g``, so service code
stays Flask-free. Registering the same callback twice in one request runs it
once, so many writes coalesce into a single side effect.

A callback that holds something until it runs is a :class:`Droppable`: it is
told when it won't.
"""

import contextvars
import logging
from collections.abc import Callable
from typing import Protocol, runtime_checkable

logger = logging.getLogger(__name__)


@runtime_checkable
class Droppable(Protocol):
    """A callback that is told when it won't run: one of the two is called, once."""

    def __call__(self) -> None: ...

    def dropped(self) -> None:
        """The callbacks were cleared before it ran: the transaction was rolled
        back, or its commit failed, or what stood between that and the run."""


_callbacks: contextvars.ContextVar[tuple[Callable[[], None], ...]] = (
    contextvars.ContextVar("after_commit_callbacks", default=())
)


def after_commit(callback: Callable[[], None]) -> None:
    """Run ``callback`` once the current transaction has committed.

    That is the request's, or the ``scoped_session`` block's off the request path.
    """
    callbacks = _callbacks.get()
    if callback not in callbacks:
        _callbacks.set((*callbacks, callback))


def run_after_commit_callbacks() -> None:
    """Run the registered callbacks. Failures are logged, never raised.

    They are taken off the list before the first runs, so that a callback
    whose own commit runs the callbacks — a ``scoped_session`` it opens —
    runs what that commit registered, and neither itself nor the others again.
    """
    callbacks = _callbacks.get()
    _callbacks.set(())
    for callback in callbacks:
        try:
            callback()
        except Exception:
            logger.exception("after_commit callback %r failed", callback)


def clear_after_commit_callbacks() -> None:
    """Forget the registered callbacks without running them.

    Each ``Droppable`` among them is told. Failures are logged, never raised.
    """
    callbacks = _callbacks.get()
    _callbacks.set(())
    for callback in callbacks:
        if isinstance(callback, Droppable):
            try:
                callback.dropped()
            except Exception:
                logger.exception("after_commit callback %r failed as dropped", callback)
