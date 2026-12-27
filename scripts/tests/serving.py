"""A WSGI application served over real HTTP, for as long as a test needs it."""

import threading
from typing import Any

from werkzeug.serving import make_server

_POLL_SECONDS = 0.01
"""How often the server looks for its shutdown, which waits out the rest of
the interval: werkzeug's own half a second would be added to every test that
serves something."""


class Serving:
    """`application`, served on a free port of 127.0.0.1 by a thread of its
    own from its construction to `close`; `url` is its base URL."""

    def __init__(self, application: Any) -> None:
        self._server = make_server("127.0.0.1", 0, application, threaded=True)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(_POLL_SECONDS,), daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
