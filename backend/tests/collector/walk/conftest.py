"""The fixtures the walk's tests share."""

import threading
from collections.abc import Generator
from pathlib import Path

import pytest
from flask import Flask
from pilot_collector.pilot import Pilot
from pilot_collector.walk import Walker
from pilot_scenario import SCENARIO, Builder
from werkzeug.serving import make_server

from app.models import User
from app.models.reference import UserKind
from tests.collector.walk.support import UNTIL, _record, _settings
from tests.support.publications import COLLECTOR_TOKEN


@pytest.fixture
def pilot_url(committed_app: Flask) -> Generator[str]:
    """Pilot served over HTTP on a database of its own, where every call's
    commit is real, with the service user that makes the project of a group
    a publication first names (DB 338)."""
    with _record(committed_app) as record:
        record.add(
            User(
                kind_code=UserKind.SERVICE,
                subject="subject-fleet",
                handle="fleet",
                name="KubeCoder fleet",
            )
        )
        record.commit()
    server = make_server("127.0.0.1", 0, committed_app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A fleet's home that holds the scenario's transcripts."""
    Builder(SCENARIO, UNTIL).write(tmp_path)
    return tmp_path


@pytest.fixture
def stop() -> threading.Event:
    return threading.Event()


@pytest.fixture
def walker(pilot_url: str, home: Path, stop: threading.Event) -> Generator[Walker]:
    """The collector's walk of that home for that Pilot."""
    with Pilot(pilot_url, COLLECTOR_TOKEN) as pilot:
        yield Walker(pilot, _settings(pilot_url, home), stop)
