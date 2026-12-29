"""The sync routes (design 1 §5.1): the store's tree whole and its change stream."""

import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from dependency_injector import providers
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.bus import (
    DocumentModified,
    EngineEvent,
    ErrorsResolved,
    ManifestChanged,
    TreeHashMoved,
)
from app.engine.paths import sha256_hex
from app.models import Document, Project, SaveError, User
from app.models.reference import ProjectState
from app.services.container import ServiceContainer
from app.services.sync_service import SYNC_PROTOCOL_MAX, SYNC_PROTOCOL_MIN
from app.services.sync_stream_service import (
    STREAM_CONNECTED,
    STREAM_CONNECTS_TOTAL,
    SyncStreamService,
)
from app.utils.lifecycle_coordinator import LifecycleCoordinator
from tests.api.sync.support import (
    ANSWERED,
    BROKEN,
    EVENTS,
    HASH,
    MISSPELT_PLAN,
    _bear_item,
    _sample,
)
from tests.support.fake_sidecar import STRAY, FakeSidecar, sync_headers

pytestmark = pytest.mark.usefixtures("store")


DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```
"""


DRAFT = "---\ntitle: Badge colours\n---\n\nWhich colours for the badges?\n"


RETITLED = "---\ntitle: Badge palette\n---\n\nWhich colours for the badges?\n"


HEARTBEAT = ": heartbeat\n\n"


MANIFEST = "event: manifest\ndata: {}\n\n"


def _hello(manifest_hash: str) -> str:
    return (
        'event: hello\ndata: {"protocol": {"min": 2, "max": 2}, '
        f'"manifest_hash": "{manifest_hash}"}}\n\n'
    )


def _change(path: str, hash: str) -> str:
    return f'event: change\ndata: {{"path": "{path}", "hash": "{hash}"}}\n\n'


@contextmanager
def _stream(client: FlaskClient) -> Iterator[Iterator[str]]:
    """The change stream as the sidecar opens it, a frame at a time; leaving
    the block is the sidecar going."""
    response = client.get(EVENTS, headers=sync_headers(), buffered=False)
    assert response.status_code == 200
    assert response.mimetype == "text/event-stream"
    assert response.headers["Cache-Control"] == "no-cache"
    try:
        yield (chunk.decode() for chunk in response.response)
    finally:
        response.close()


def _stream_counts() -> tuple[float, float]:
    return (
        _sample(STREAM_CONNECTS_TOTAL, "pilot_sync_stream_connects_total"),
        _sample(STREAM_CONNECTED, "pilot_sync_stream_connected"),
    )


def _own_streams(
    container: ServiceContainer, coordinator: LifecycleCoordinator, **options: int
) -> None:
    """The stream route's streams, for this test, on a service of their own
    whose shutdown is not the app's."""
    streams = SyncStreamService(container.engine_bus(), coordinator, **options)
    container.sync_stream_service.override(providers.Object(streams))


def _bear_draft(container: ServiceContainer, project: Project) -> str:
    with scoped_session(container):
        container.document_service().bear_draft(project, DRAFT)
    return f"draft-{project.number}/project.md"


def _assert_in_step(container: ServiceContainer, sidecar: FakeSidecar) -> None:
    """The sidecar's tree holds what the record says every path of the
    manifest must hold, beside the files the record never bore."""
    tree = container.tree_service()
    manifest = tree.manifest()
    assert sidecar.shadow == {entry.path: entry.hash for entry in manifest}
    assert {
        path: content
        for path, content in sidecar.tree.items()
        if path not in sidecar.notes
    } == {entry.path: tree.read(entry.path).content for entry in manifest}


class TestManifest:
    """`POST /api/projects/sync/manifest` (design 1 §5.1, §5.5)."""

    def test_the_answer_is_the_manifest_and_the_three_lists(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        path = _bear_item(container, project, project_session, ANSWERED)
        folder = f"draft-{project.number}"
        plan = container.plan_service().render(project).hash
        timeline = container.view_service().timeline(project).hash
        chat = container.view_service().chat(project).hash
        reference = container.view_service().reference().hash
        shadow = {
            path: sha256_hex(ANSWERED),
            "old-project/project.md": HASH,
            "reference.json": reference,
        }

        response = fake_sidecar.post_manifest(
            {path: HASH, "reference.json": reference}, shadow
        )

        assert response.status_code == 200
        assert response.json == {
            "manifest": [
                {"path": f"{folder}/chat.md", "hash": chat, "readonly": True},
                {"path": path, "hash": sha256_hex(ANSWERED), "readonly": False},
                {"path": f"{folder}/plan.json", "hash": plan, "readonly": False},
                {"path": f"{folder}/timeline.json", "hash": timeline, "readonly": True},
                {"path": "reference.json", "hash": reference, "readonly": True},
            ],
            "send_up": [path],
            "write_down": [
                {"path": f"{folder}/chat.md", "hash": chat, "readonly": True},
                {"path": path, "hash": sha256_hex(ANSWERED), "readonly": False},
                {"path": f"{folder}/plan.json", "hash": plan, "readonly": False},
                {"path": f"{folder}/timeline.json", "hash": timeline, "readonly": True},
            ],
            "delete": ["old-project/project.md"],
        }

    @pytest.mark.parametrize(
        "body",
        [
            {"tree": {}},
            {"shadow": {}},
            {"tree": [], "shadow": {}},
            {"tree": {"reference.json": HASH.upper()}, "shadow": {}},
            {"tree": {}, "shadow": {"reference.json": "none"}},
        ],
    )
    def test_a_body_that_is_not_the_two_maps_of_hashes_is_400(
        self, client: FlaskClient, body: dict[str, object]
    ) -> None:
        response = client.post(
            "/api/projects/sync/manifest", json=body, headers=sync_headers()
        )

        assert response.status_code == 400

    def test_a_body_that_is_not_json_is_400(self, client: FlaskClient) -> None:
        response = client.post(
            "/api/projects/sync/manifest", data=b"tree", headers=sync_headers()
        )

        assert response.status_code == 400


class TestManifestSequences:
    """Design 1 §5.8's (re)connect and overflow, through the fake sidecar."""

    def test_a_first_connect_writes_every_path_down(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        draft = _bear_draft(container, project)
        folder = f"draft-{project.number}"

        answer = fake_sidecar.connect()

        assert set(fake_sidecar.tree) == {
            draft,
            item,
            f"{folder}/chat.md",
            f"{folder}/plan.json",
            f"{folder}/timeline.json",
            "reference.json",
        }
        assert answer["write_down"] == answer["manifest"]
        assert (answer["send_up"], answer["delete"]) == ([], [])
        _assert_in_step(container, fake_sidecar)

    def test_a_reconnect_sends_up_the_agents_saves_and_writes_down_the_records(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
        person: User,
    ) -> None:
        item = _bear_item(container, project, project_session, DECISION)
        draft = _bear_draft(container, project)
        fake_sidecar.connect()
        # The stream drops: the agent edits the draft, the operator answers
        # the decision, and the sidecar hears of neither.
        fake_sidecar.write(draft, RETITLED)
        with scoped_session(container):
            document = session.scalars(
                select(Document).where(Document.path == "items/1-which-tent.md")
            ).one()
            container.record_service().answer(document, "D1", person, "Tunnel")

        answer = fake_sidecar.connect()

        assert (
            session.scalars(
                select(Document.published_text).where(Document.path == "project.md")
            ).one()
            == RETITLED
        )
        assert fake_sidecar.text(draft) == RETITLED
        assert "answer: Tunnel" in fake_sidecar.text(item)
        written = [entry["path"] for entry in answer["write_down"]]
        assert item in written
        assert draft not in written
        assert (answer["send_up"], answer["delete"]) == ([], [])
        _assert_in_step(container, fake_sidecar)

    def test_an_archived_projects_folder_is_deleted_and_a_stray_file_kept(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _bear_draft(container, project)
        _bear_draft(container, other)
        fake_sidecar.connect()
        archived = f"draft-{other.number}"
        synced = sorted(
            path for path in fake_sidecar.shadow if path.startswith(archived)
        )
        stray = f"{archived}/notes.md"
        fake_sidecar.write(stray, "# Notes\n")
        with scoped_session(container):
            other.archived = True

        answer = fake_sidecar.connect()

        assert answer["delete"] == synced
        assert [path for path in fake_sidecar.tree if path.startswith(archived)] == [
            stray
        ]
        assert fake_sidecar.notes == {stray: STRAY}
        _assert_in_step(container, fake_sidecar)

    def test_a_folder_that_takes_its_slug_moves_whole(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
    ) -> None:
        draft = _bear_draft(container, project)
        fake_sidecar.connect()
        folder = f"draft-{project.number}"
        with scoped_session(container):
            project.slug = "badge-colours"
            project.state_code = ProjectState.OPEN

        answer = fake_sidecar.connect()

        assert answer["delete"] == [
            f"{folder}/chat.md",
            f"{folder}/plan.json",
            draft,
            f"{folder}/timeline.json",
        ]
        assert [entry["path"] for entry in answer["write_down"]] == [
            "badge-colours/chat.md",
            "badge-colours/plan.json",
            "badge-colours/project.md",
            "badge-colours/timeline.json",
        ]
        assert fake_sidecar.text("badge-colours/project.md") == DRAFT
        _assert_in_step(container, fake_sidecar)

    def test_a_file_the_record_never_bore_stays_with_a_note(
        self,
        session: DbSession,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
    ) -> None:
        _bear_draft(container, project)
        fake_sidecar.connect()
        stray = f"draft-{project.number}/notes.md"
        fake_sidecar.write(stray, "# Notes\n")

        answers = [fake_sidecar.connect(), fake_sidecar.connect()]

        assert fake_sidecar.text(stray) == "# Notes\n"
        assert stray not in fake_sidecar.shadow
        assert fake_sidecar.notes == {stray: STRAY}
        assert [
            (answer["send_up"], answer["write_down"], answer["delete"])
            for answer in answers
        ] == [([], [], []), ([], [], [])]
        assert session.scalars(select(SaveError)).all() == []

    def test_a_file_the_agent_deleted_is_written_back(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
    ) -> None:
        draft = _bear_draft(container, project)
        fake_sidecar.connect()
        fake_sidecar.remove(draft)

        answer = fake_sidecar.connect()

        assert [entry["path"] for entry in answer["write_down"]] == [draft]
        assert fake_sidecar.text(draft) == DRAFT
        _assert_in_step(container, fake_sidecar)

    def test_a_held_document_stays_as_the_agent_left_it(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        fake_sidecar.connect()
        fake_sidecar.save(item, BROKEN)

        answer = fake_sidecar.connect()

        assert answer["write_down"] == []
        assert fake_sidecar.text(item) == BROKEN
        assert container.tree_service().held_path(item)
        _assert_in_step(container, fake_sidecar)

    def test_a_held_plan_comes_back_canonical_and_resolved(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        engine_events: list[EngineEvent],
    ) -> None:
        path = f"draft-{project.number}/plan.json"
        _bear_draft(container, project)
        fake_sidecar.connect()
        assert fake_sidecar.save(path, MISSPELT_PLAN).faults == 1

        answer = fake_sidecar.connect()

        rendering = container.plan_service().render(project)
        assert [entry["path"] for entry in answer["write_down"]] == [path]
        assert fake_sidecar.text(path) == rendering.text
        assert not container.tree_service().held_path(path)
        assert engine_events[-1] == ErrorsResolved(project.id, path)
        _assert_in_step(container, fake_sidecar)

    def test_an_overflow_sends_up_every_change_and_reconciles(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
        project_session: models.Session,
    ) -> None:
        item = _bear_item(container, project, project_session, ANSWERED)
        draft = _bear_draft(container, project)
        fake_sidecar.connect()
        edited = ANSWERED.replace("# Which tent?", "# Which tent for the lake?")
        # The watch overflows: these writes reach the sidecar as no event.
        fake_sidecar.write(item, edited)
        fake_sidecar.write(draft, RETITLED)

        answer = fake_sidecar.overflow()

        assert container.tree_service().read(item).content == edited.encode()
        assert container.tree_service().read(draft).content == RETITLED.encode()
        # The item's new title moved the timeline.
        assert [entry["path"] for entry in answer["write_down"]] == [
            f"draft-{project.number}/timeline.json"
        ]
        assert answer["send_up"] == []
        _assert_in_step(container, fake_sidecar)


class TestEvents:
    """`GET /api/projects/sync/events` (design 1 §5.4)."""

    def test_hello_comes_first_with_the_range_and_the_manifest_hash(
        self, container: ServiceContainer, client: FlaskClient, project: Project
    ) -> None:
        _bear_draft(container, project)
        manifest_hash = container.sync_service().manifest_hash()

        with _stream(client) as frames:
            assert next(frames) == _hello(manifest_hash)
            assert next(frames) == HEARTBEAT

    def test_a_change_follows_every_tree_hash_moved_once_committed(
        self,
        container: ServiceContainer,
        client: FlaskClient,
        project: Project,
        project_session: models.Session,
        engine_events: list[EngineEvent],
    ) -> None:
        with _stream(client) as frames:
            next(frames)
            path = _bear_item(container, project, project_session, ANSWERED)
            moved = [
                event for event in engine_events if isinstance(event, TreeHashMoved)
            ]

            assert [event.path for event in moved] == [
                path,
                f"draft-{project.number}/timeline.json",
            ]
            assert [next(frames) for _ in moved] == [
                _change(event.path, event.hash) for event in moved
            ]
            assert next(frames) == HEARTBEAT

    def test_a_rolled_back_transaction_sends_nothing(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        with _stream(client) as frames:
            next(frames)
            with pytest.raises(RuntimeError), scoped_session(container):
                container.engine_bus().emit(TreeHashMoved("draft-1/project.md", HASH))
                raise RuntimeError("the transaction fails")

            assert next(frames) == HEARTBEAT

    def test_the_manifest_event_is_a_manifest(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        with _stream(client) as frames:
            next(frames)
            with scoped_session(container):
                container.engine_bus().emit(ManifestChanged())

            assert next(frames) == MANIFEST
            assert next(frames) == HEARTBEAT

    def test_the_document_events_are_not_the_streams(
        self, container: ServiceContainer, client: FlaskClient, project: Project
    ) -> None:
        with _stream(client) as frames:
            next(frames)
            with scoped_session(container):
                container.engine_bus().emit(
                    DocumentModified(project.id, "draft-1/project.md")
                )

            assert next(frames) == HEARTBEAT

    def test_an_idle_stream_writes_a_heartbeat_comment(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        heartbeat = container.app_config().sync_heartbeat_seconds

        with _stream(client) as frames:
            next(frames)
            started = time.perf_counter()

            assert next(frames) == HEARTBEAT
            assert time.perf_counter() - started >= heartbeat
            assert next(frames) == HEARTBEAT

    def test_the_stream_ends_on_prepare_shutdown_and_lets_no_new_one_in(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        coordinator = LifecycleCoordinator(graceful_shutdown_timeout=1)
        _own_streams(container, coordinator)

        with _stream(client) as frames:
            assert next(frames).startswith("event: hello\n")
            coordinator.shutdown()

            assert next(frames, None) is None
        with _stream(client) as frames:
            assert next(frames, None) is None

    def test_a_stream_that_falls_behind_ends_and_never_blocks_the_commit(
        self, container: ServiceContainer, client: FlaskClient
    ) -> None:
        coordinator = LifecycleCoordinator(graceful_shutdown_timeout=1)
        _own_streams(container, coordinator, queue_max_events=2)

        with _stream(client) as frames:
            next(frames)
            with scoped_session(container):
                for number in range(3):
                    container.engine_bus().emit(
                        TreeHashMoved(f"draft-{number + 1}/project.md", HASH)
                    )

            assert next(frames, None) is None

    def test_connects_and_the_open_stream_are_observed(
        self, client: FlaskClient
    ) -> None:
        connects, connected = _stream_counts()

        with _stream(client) as frames:
            next(frames)
            assert _stream_counts() == (connects + 1, connected + 1)

        assert _stream_counts() == (connects + 1, connected)

    def test_a_head_of_the_stream_leaves_no_stream_open(
        self, client: FlaskClient
    ) -> None:
        connects, connected = _stream_counts()

        response = client.head(EVENTS, headers=sync_headers())
        # Closed as the server closes it once sent: its body never started,
        # so the generator's `finally` never runs.
        response.close()

        assert response.status_code == 200
        assert _stream_counts() == (connects + 1, connected)

    def test_a_refused_stream_is_the_status_itself(self, client: FlaskClient) -> None:
        headers = {**sync_headers()}
        del headers["Authorization"]
        connects = _stream_counts()

        response = client.get(EVENTS, headers=headers)

        assert response.status_code == 401
        assert response.mimetype == "application/json"
        assert _stream_counts() == connects


class TestEventsSequences:
    """Design 1 §5.8, the change stream through the fake sidecar."""

    def test_a_connect_takes_hello_then_reconciles(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
    ) -> None:
        _bear_draft(container, project)
        manifest_hash = container.sync_service().manifest_hash()

        fake_sidecar.connect()

        assert fake_sidecar.hello == {
            "protocol": {"min": SYNC_PROTOCOL_MIN, "max": SYNC_PROTOCOL_MAX},
            "manifest_hash": manifest_hash,
        }
        assert fake_sidecar.drain() == []
        _assert_in_step(container, fake_sidecar)

    def test_the_sidecars_own_write_echoes_back_ignored(
        self,
        container: ServiceContainer,
        fake_sidecar: FakeSidecar,
        project: Project,
    ) -> None:
        draft = _bear_draft(container, project)
        fake_sidecar.connect()

        fake_sidecar.save(draft, RETITLED)

        assert fake_sidecar.drain() == [f"draft-{project.number}/timeline.json"]
        _assert_in_step(container, fake_sidecar)

    def test_a_manifest_event_reconciles(
        self,
        session: DbSession,
        container: ServiceContainer,
        client: FlaskClient,
        fake_sidecar: FakeSidecar,
        project: Project,
        person: User,
    ) -> None:
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        _bear_draft(container, project)
        _bear_draft(container, other)
        fake_sidecar.connect()
        fake_sidecar.drain()
        with scoped_session(container):
            other.archived = True
        assert fake_sidecar.drain() == []

        assert client.post("/api/projects/testing/sync/manifest").status_code == 204
        fake_sidecar.drain()

        archived = f"draft-{other.number}/"
        assert not [path for path in fake_sidecar.tree if path.startswith(archived)]
        _assert_in_step(container, fake_sidecar)
