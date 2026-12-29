"""Two apps made of the library, each with a database of its own: the lamps, whose changes
its events tell of, and a board, which follows them and keeps a copy."""

import os
import threading
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from typing import Any

import httpx
from sqlalchemy import Engine, Identity, event, make_url, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from werkzeug import Request, Response
from werkzeug.exceptions import NotFound

from pilot_platform.events.following import FollowedApps, Follower, Whole
from pilot_platform.events.saved import Events
from pilot_platform.events.stream import EventStream
from tests import databases
from tests.conftest import Lamp
from tests.following import listening

LAMPS = "lamps"
CONNECTION = "lamps_connection"
EVENT = "lamps_event"

DIED = 3
"""The exit of the process that dies."""

THE_WHOLE = "the whole"
"""What the board notes when it took it."""


class Lamps:
    """The app that is followed. It can stop and start again at its address."""

    def __init__(self, engine: Engine, events: Events) -> None:
        self.asked: list[str] = []
        """The numbers that its stream was asked with, and `all` for the whole."""
        self.signed_in_with: str | None = None
        """What the last call had for its Authorization."""
        self.behind_the_whole: Callable[[], None] = lambda: None
        """Comes between the reading of the whole and its way to whoever asked."""
        self.signs_of_life_every = 0.05
        self._engine = engine
        self._events = events
        self._transactions = sessionmaker(engine)
        self._stream: EventStream | None = None
        self._server: AbstractContextManager[str] | None = None
        self.address = ""
        self.start()

    def start(self) -> None:
        self._stream = EventStream(
            self._engine,
            self._events,
            look_every=0.02,
            sign_of_life_after=self.signs_of_life_every,
        )
        self._server = listening(
            Request.application(self._answer), httpx.URL(self.address).port or 0
        )
        self.address = self._server.__enter__()

    def stop(self) -> None:
        if self._server is None or self._stream is None:
            return
        self._stream.end()
        self._server.__exit__(None, None, None)
        self._server = None

    def turn(self, name: str, state: str) -> None:
        with self._transactions.begin() as session:
            session.merge(Lamp(name=name, state=state))
            self.tell(session, "lamp_turned", {"name": name, "state": state})

    def tell(self, session: Session, kind: str, data: Mapping[str, Any]) -> None:
        self._events.save(session, kind, data)

    def tell_only(self, kind: str) -> None:
        with self._transactions.begin() as session:
            self.tell(session, kind, {})

    def is_made_anew(self) -> None:
        """Its database is as on its first day."""
        with self._engine.begin() as connection:
            connection.execute(text("TRUNCATE app_events, lamps RESTART IDENTITY"))

    def _answer(self, request: Request) -> Response:
        self.signed_in_with = request.headers.get("Authorization")
        if request.path == "/events" and self._stream is not None:
            self.asked.append(request.args["after"])
            return self._stream.answer(int(request.args["after"]))
        if request.path == "/lamps":
            self.asked.append("all")
            with self._transactions() as session:
                up_to = self._events.up_to(session)
                lamps = {
                    each.name: each.state for each in session.scalars(select(Lamp))
                }
            self.behind_the_whole()
            return Response(
                f"{up_to}\n" + "".join(f"{k}={v}\n" for k, v in lamps.items())
            )
        raise NotFound


class BoardModel(DeclarativeBase):
    pass


class Copy(BoardModel):
    __tablename__ = "copies"

    name: Mapped[str] = mapped_column(primary_key=True)
    state: Mapped[str]


class Act(BoardModel):
    """What the board did, a row for each time that it did it."""

    __tablename__ = "acts"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    what: Mapped[str]


FOLLOWED_APPS = FollowedApps(BoardModel.metadata)


class CannotError(Exception):
    pass


class Board:
    """The app that follows, as one process of it. It is the health service too that its
    follower reports to."""

    def __init__(self, engine: Engine, address: str, **how: Any) -> None:
        self.problems: dict[str, str] = {}
        """Those that there are."""
        self.reported: list[str] = []
        """The name of each that came, in their order."""
        self.cannot: set[str] = set()
        """The names of the lamps that it can't handle, and `THE_WHOLE`."""
        self.behind_an_act: Callable[[], None] = lambda: None
        """Comes behind what it does about an event or the whole, in that transaction."""
        self._address = address
        self._transactions = sessionmaker(engine)
        settings: dict[str, Any] = {
            "report_problem": self._report_problem,
            "end_problem": self._end_problem,
            "first_pause": 0.01,
            "longest_pause": 0.05,
        }
        self.follower = Follower(
            LAMPS,
            f"{address}/events",
            followed_apps=FOLLOWED_APPS,
            transaction=self._transactions.begin,
            ask_for_all=self._ask_for_all,
            take_all=self._take_all,
            handle={"lamp_turned": self._turned},
            **settings | how,
        )
        self._thread = threading.Thread(target=self.follower.run, daemon=True)

    def start(self) -> "Board":
        self._thread.start()
        return self

    def stop(self) -> None:
        self.follower.close()
        if self._thread.ident is not None:
            self._thread.join(5)
        assert not self._thread.is_alive()

    def _report_problem(self, name: str, detail: str) -> None:
        if name not in self.problems:
            self.reported.append(name)
        self.problems[name] = detail

    def _end_problem(self, name: str) -> None:
        self.problems.pop(name, None)

    @property
    def lamps(self) -> dict[str, str]:
        with self._transactions() as session:
            return {each.name: each.state for each in session.scalars(select(Copy))}

    @property
    def acts(self) -> list[str]:
        with self._transactions() as session:
            return list(session.scalars(select(Act.what).order_by(Act.id)))

    @property
    def last_event(self) -> int | None:
        with self._transactions() as session:
            return session.scalar(select(FOLLOWED_APPS.table.c.last_event))

    def is_at(self, number: int) -> bool:
        return self.last_event == number

    def stands_at(self, number: int) -> None:
        """As another process of the app would set it."""
        with self._transactions.begin() as session:
            session.execute(FOLLOWED_APPS.table.update().values(last_event=number))

    def _ask_for_all(self) -> Whole[dict[str, str]]:
        answer = httpx.get(f"{self._address}/lamps")
        up_to, *lamps = answer.text.splitlines()
        return Whole(int(up_to), dict(each.split("=") for each in lamps))

    def _take_all(self, session: Session, whole: Whole[dict[str, str]]) -> None:
        session.execute(text("DELETE FROM copies"))
        session.add_all(Copy(name=k, state=v) for k, v in whole.content.items())
        self._has_done(session, THE_WHOLE, THE_WHOLE)

    def _turned(self, session: Session, data: dict[str, Any]) -> None:
        session.merge(Copy(name=data["name"], state=data["state"]))
        self._has_done(session, data["name"], f"{data['name']} {data['state']}")

    def _has_done(self, session: Session, name: str, what: str) -> None:
        session.add(Act(what=what))
        session.flush()
        self.behind_an_act()
        if name in self.cannot:
            raise CannotError(f"no room for {name}")


def follow_and_die(database: str, address: str, at: str) -> None:
    """The board, in a process that dies with its first event: at the end of the `act`,
    or as the `number` is about to be saved."""
    engine = databases.as_behind_the_pooler(make_url(database))
    board = Board(engine, address)
    if at == "act":
        board.behind_an_act = lambda: os._exit(DIED)

    def before_a_statement(_: Any, __: Any, statement: str, *___: Any) -> None:
        if at == "number" and statement.startswith("UPDATE followed_apps"):
            os._exit(DIED)

    event.listen(engine, "before_cursor_execute", before_a_statement)
    board.follower.run()
