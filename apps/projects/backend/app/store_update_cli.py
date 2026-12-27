"""`update-store`: the operator's update of the store while Pilot runs (F144.1,
F170.3; design 5 D1, D2, D7; DB 647).

The command writes the Store Update row and nothing else, and reads it and the
jobs the update stopped. The CLI builds the app without its background
services and fires no STARTUP, so it tells no listener: the server takes the
row up from the record, runs the update, retries the jobs it stopped and lifts
it, and the command prints each phase as the server writes it, as the
update's act has them: a reset of the store the record names, or the create
of the store where it names none. Both clone PilotProjects again, and the line
of the tree written down names the commit the clone stands on, which the row
does not hold: the command reads it off the store, through the controller.
"""

import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import click
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.app import App
from app.core_exceptions import ExternalServiceException
from app.database import scoped_session
from app.exceptions import InvalidOperationException
from app.models import Item, Project, StoreUpdate, Work
from app.models import Session as AgentSession
from app.models.reference import StoreUpdateAct
from app.services.container import ServiceContainer
from app.services.environment_store import EnvironmentStore, recorded_store
from app.services.job_service import retry_refusal
from app.services.project_draft import project_name
from app.services.session_scope import STORE_REPO
from app.services.store_update_service import stopped_by, utc_time

POLL_SECONDS = 2.0
"""How often a waiting command reads the row again."""

_MADE = {
    StoreUpdateAct.RESET: "a reset of the store",
    StoreUpdateAct.CREATE: "the store's create, Pilot having none",
    StoreUpdateAct.RESTART: "the server's restart of the store onto current images",
}
"""What the update is, by its act, as its first line says."""

_REFLOG = f"{STORE_REPO}/.git/logs/HEAD"
"""The reflog of the store's checkout of PilotProjects: one line for each move
of its HEAD, the clone the first."""

_MOVE = re.compile(rb"\S+ ([0-9a-f]{40}) ")
"""A line of a reflog, up to the commit HEAD moved to."""


@click.command()
@click.option(
    "--no-wait", is_flag=True, help="Return once the hold is set, or the lift asked."
)
@click.option(
    "--lift",
    is_flag=True,
    help=(
        "Ask the server to skip what remains of the update under way, retry "
        "what it stopped and lift the hold."
    ),
)
@click.pass_context
def update_store(ctx: click.Context, no_wait: bool, lift: bool) -> None:
    """Hold Pilot's chats and jobs while the server resets the store, or
    creates it where Pilot has none, and wait for the server to lift the
    hold."""
    handle_update_store(ctx.obj["app"], lift=lift, wait=not no_wait)


@dataclass(frozen=True)
class _Line:
    """A line of the update's."""

    text: str
    clone: str | None = None
    """The store whose checkout's commit the line names once printed; None for
    a line that names none."""


@dataclass(frozen=True)
class _Read:
    """What one read of the row tells."""

    update_id: int
    lines: list[_Line]
    error: str | None
    lifted: bool

    @classmethod
    def of(cls, db: Session, update: StoreUpdate, stores: EnvironmentStore) -> "_Read":
        lines = [
            _Line(
                f"Update made at {utc_time(update.made_at)}, "
                f"{_MADE[update.act_code]}: Pilot's chats and jobs are held."
            )
        ]
        # A restart clones nothing.
        restart = update.act_code == StoreUpdateAct.RESTART
        clone = None if restart else stores.store_id(db)
        for at, words, named in (
            (update.stopped_at, "The store's chats and jobs stopped at {}.", None),
            (update.acted_at, _acted(db, update, stores), None),
            (update.reconciled_at, "The store's tree written down again at {}.", clone),
            (
                update.lift_requested_at,
                "Lift asked at {}: the server skips what remains, retries "
                "what the update stopped and lifts the hold.",
                None,
            ),
        ):
            if at is not None:
                lines.append(_Line(words.format(utc_time(at)), named))
        if update.lifted_at is not None:
            retries = _retries(db, update, update.lifted_at)
            if retries is not None:
                lines.append(_Line(retries))
            lines.append(
                _Line(
                    f"Lifted at {utc_time(update.lifted_at)}: "
                    "Pilot's chats and jobs go on."
                )
            )
        return cls(update.id, lines, update.error, update.lifted_at is not None)


def _acted(db: Session, update: StoreUpdate, stores: EnvironmentStore) -> str:
    """The line of the act's return, its time a `{}`: a create's names the
    store it created, which the record names while the command waits, and
    the one it replaced."""
    match update.act_code:
        case StoreUpdateAct.RESET:
            return "The store reset and running again at {}."
        case StoreUpdateAct.CREATE:
            store = recorded_store(db)
            replaced = None if store is None else stores.replaced(store)
            return f"The store {store} created and running at {{}}; " + (
                "it replaces none."
                if replaced is None
                else f"{replaced}, which it replaces, stopped."
            )
        case StoreUpdateAct.RESTART:
            return "The store restarted onto current images at {}."


def _retries(db: Session, update: StoreUpdate, lifted_at: datetime) -> str | None:
    """What the lift did with the jobs the update stopped, as the record has
    them at `lifted_at`: how many a Retry placed before it, and each it left,
    its item open then and no retry placed, with why Retry refuses it now;
    None when it stopped neither kind."""
    retry = aliased(AgentSession)
    retried = 0
    left: list[str] = []
    for job, work, line, retried_at in db.execute(
        select(AgentSession, Work, Item, retry.created_at)
        .join(Work, Work.id == AgentSession.id)
        .join(Item, Item.id == AgentSession.id)
        .outerjoin(retry, retry.id == Work.retried_by_id)
        .where(stopped_by(update))
        .order_by(AgentSession.created_at, AgentSession.id)
    ):
        if retried_at is not None and retried_at <= lifted_at:
            retried += 1
        elif line.done_at is None or line.done_at > lifted_at:
            project = db.get_one(Project, job.project_id)
            refusal = retry_refusal(db, project, job, work, line)
            left.append(
                f"{line.title} in {project_name(project)}"
                + ("" if refusal is None else f" ({refusal})")
            )
    if not retried and not left:
        return None
    jobs = "no job" if not retried else "1 job" if retried == 1 else f"{retried} jobs"
    if not left:
        return f"Retried {jobs}."
    return f"Retried {jobs}; {len(left)} left to a person's Retry: {', '.join(left)}."


def _checkout_commit(container: ServiceContainer, store: str) -> str | None:
    """The commit the checkout of PilotProjects in `store` stands on, the last
    its HEAD moved to; None with no controller configured, one that does not
    give the reflog, and a reflog that names none. The controller's client
    bounds the read, so the command waits less than a minute for it."""
    if container.app_config().controller_url is None:
        return None
    try:
        reflog = container.controller_client().read_file(store, _REFLOG).data
    except (ExternalServiceException, OSError):  # OSError: no CA file to read
        return None
    moves = reflog.splitlines()
    last = _MOVE.match(moves[-1]) if moves else None
    return None if last is None else last[1].decode()


class _Report:
    """Prints each line once, as it first appears, and the row's `error`
    each time it appears anew. The commit a line names is read as the line is
    printed, so once, and never in a database session."""

    def __init__(self, container: ServiceContainer) -> None:
        self._container = container
        self._printed: set[str] = set()
        self._error: str | None = None

    def show(self, read: _Read) -> None:
        for line in read.lines:
            if line.text not in self._printed:
                print(self._worded(line), flush=True)
                self._printed.add(line.text)
        if read.error is not None and read.error != self._error:
            print(
                f"The update's last attempt failed, the server tries again: {read.error}",
                flush=True,
            )
        self._error = read.error

    def _worded(self, line: _Line) -> str:
        """The line as it prints, with the commit it names where that reads."""
        if line.clone is None:
            return line.text
        commit = _checkout_commit(self._container, line.clone)
        if commit is None:
            return line.text
        return f"{line.text.removesuffix('.')}, on PilotProjects {commit}."


def handle_update_store(
    app: App,
    *,
    lift: bool,
    wait: bool,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Make an update, or ask the lift of the one under way, and, waiting,
    print each phase until the lift; exits 1 at a refusal."""
    container = app.container
    with app.app_context():
        try:
            with scoped_session(container) as db:
                service = container.store_update_service()
                read = _Read.of(
                    db,
                    service.request_lift() if lift else service.make(),
                    container.environment_store(),
                )
        except InvalidOperationException as refused:
            print(refused.message, file=sys.stderr)
            if not lift:
                print(
                    "`update-store --lift` asks the server to lift it.",
                    file=sys.stderr,
                )
            sys.exit(1)
        report = _Report(container)
        report.show(read)
        while wait and not read.lifted:
            sleep(POLL_SECONDS)
            with scoped_session(container) as db:
                read = _Read.of(
                    db,
                    container.store_update_service().get(read.update_id),
                    container.environment_store(),
                )
            report.show(read)
