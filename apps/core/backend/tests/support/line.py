"""The line between an app and Core, on which a test has go wrong what does on a network: it
is cut without a word, or nothing comes over it any more, in either direction or in one."""

import socket
import threading
from contextlib import suppress

import httpx


class _Connection:
    def __init__(
        self, app: socket.socket, core: socket.socket, *, answers: bool
    ) -> None:
        self._ends = (app, core)
        self.passes_to_core = threading.Event()
        self.passes_to_app = threading.Event()
        self.pass_on()
        if not answers:
            self.passes_to_app.clear()
        for source, target, passes in (
            (app, core, self.passes_to_core),
            (core, app, self.passes_to_app),
        ):
            threading.Thread(
                target=self._carry, args=(source, target, passes), daemon=True
            ).start()

    def pass_on(self) -> None:
        self.passes_to_core.set()
        self.passes_to_app.set()

    def cut(self) -> None:
        for end in self._ends:
            with suppress(OSError):
                end.shutdown(socket.SHUT_RDWR)
        self.pass_on()

    def _carry(
        self, source: socket.socket, target: socket.socket, passes: threading.Event
    ) -> None:
        with suppress(OSError):
            while data := source.recv(65536):
                passes.wait()
                target.sendall(data)
        self.cut()


class Line:
    """Core at another address, `url`, over a line of the test's own."""

    def __init__(self, url: str) -> None:
        core = httpx.URL(url)
        self._core = (core.host, core.port)
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self._listener.getsockname()[1]}"
        self._connections: list[_Connection] = []
        self._answers = True
        threading.Thread(target=self._listen, daemon=True).start()

    def cut(self) -> None:
        """Every connection is gone, and neither side was told."""
        for connection in self._connections:
            connection.cut()

    def fall_silent(self) -> None:
        """Nothing comes over a connection that there is, and neither side is told. One that
        is made after this is as good as ever."""
        for connection in self._connections:
            connection.passes_to_core.clear()
            connection.passes_to_app.clear()

    def hold_back_answers(self) -> None:
        """What the app says on a connection that it makes from here on gets to Core, and what
        Core answers waits until `let_go()`."""
        self._answers = False

    def let_go(self) -> None:
        self._answers = True
        for connection in self._connections:
            connection.pass_on()

    def close(self) -> None:
        self._listener.close()
        self.cut()

    def _listen(self) -> None:
        with suppress(OSError):
            while True:
                app, _ = self._listener.accept()
                try:
                    core = socket.create_connection(self._core)
                except OSError:
                    app.close()
                    continue
                self._connections.append(_Connection(app, core, answers=self._answers))
