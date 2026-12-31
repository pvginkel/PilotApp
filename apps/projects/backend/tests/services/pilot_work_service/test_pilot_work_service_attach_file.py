"""`pilot-work`'s `attach_file` (F85.2, F36.1), against the fake controller, and each call's Effects (R18, F41)."""

import uuid

import pytest
from dependency_injector import providers
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.agents.controller_shapes import FileContent
from app.engine.attachments import MAX_CALL_FILES, MAX_CALL_SIZE
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Attachment, Effect, Environment, Item, ItemAttachment, Project
from app.models.reference import EffectKind, RecordKind
from app.services.container import ServiceContainer
from app.services.controller_problems import (
    ControllerProblem,
    ControllerProblemType,
    ControllerUnreachable,
)
from app.services.controller_transport import FILE_SIZE_CAP
from app.services.session_record_service import read_records
from tests.services.pilot_work_service.support import (
    PATH,
    TEXT,
    _effect_records,
    _effects,
    _session,
    _turn_in_flight,
    _worker,
)
from tests.support.agents import no_answer, unanswered
from tests.support.fake_controller import ControllerClient, ServedFakeController

FOLDER = "/work/Example/docs/survey"


class _Refusing:
    """A controller client whose read refuses with `read`, and its listing
    with `listing`: what the fake, which holds no links and no FIFOs, never
    answers."""

    def __init__(
        self, read: ControllerProblem, listing: ControllerProblem | None
    ) -> None:
        self._read = read
        self._listing = listing

    def read_file(self, env_id: str, path: str) -> FileContent:
        raise self._read

    def list_folder_files(self, env_id: str, path: str) -> list[str]:
        assert self._listing is not None
        raise self._listing


def _attached(session: DbSession, item: Item) -> list[tuple[int, int, str, str]]:
    """The item's attachments in order: position, batch, filename and source."""
    return [
        (position, batch, filename, f"{environment_id}:{source_path}")
        for position, batch, filename, environment_id, source_path in session.execute(
            select(
                ItemAttachment.position,
                Attachment.batch,
                Attachment.filename,
                Attachment.source_environment_id,
                Attachment.source_path,
            )
            .join(Attachment, Attachment.id == ItemAttachment.attachment_id)
            .where(ItemAttachment.item_id == item.id)
            .order_by(ItemAttachment.position)
        )
    ]


def _attachments(session: DbSession) -> int:
    return session.scalar(select(func.count()).select_from(Attachment)) or 0


class TestPilotWorkServiceAttachFile:
    def test_a_file_is_copied_onto_the_work_item_with_its_source(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())

        [attachment] = container.pilot_work_service().attach_file(
            _worker(run), PATH, None, None
        )

        assert (
            attachment.title,
            attachment.filename,
            attachment.content_type,
            attachment.created_by_session_id,
            container.attachment_store().get(attachment),
        ) == ("refinement.md", "refinement.md", "text/markdown", run.id, TEXT.encode())
        assert _attached(session, session.get_one(Item, run.id)) == [
            (1, 1, "refinement.md", f"{environment.id}:{PATH}")
        ]

    def test_a_folder_is_every_file_under_it_in_one_batch_by_relative_name(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        for name in ("summary.md", "data/answers.json", "data/raw/b.csv"):
            fake_controller.put_file(environment.id, f"{FOLDER}/{name}", b"x")
        fake_controller.put_file(environment.id, PATH, TEXT.encode())

        attachments = container.pilot_work_service().attach_file(
            _worker(run), f"{FOLDER}/", None, None
        )

        source = environment.id
        assert _attached(session, session.get_one(Item, run.id)) == [
            (1, 1, "data/answers.json", f"{source}:{FOLDER}/data/answers.json"),
            (2, 1, "data/raw/b.csv", f"{source}:{FOLDER}/data/raw/b.csv"),
            (3, 1, "summary.md", f"{source}:{FOLDER}/summary.md"),
        ]
        assert [attachment.filename for attachment in attachments] == [
            "data/answers.json",
            "data/raw/b.csv",
            "summary.md",
        ]

    def test_to_hangs_them_on_an_item_of_the_project(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())
        fake_controller.put_file(environment.id, f"{FOLDER}/a.md", b"# A\n")
        pilot_work = container.pilot_work_service()
        document = pilot_work.register_document(_worker(run), PATH, None).item

        [attachment] = pilot_work.attach_file(_worker(run), FOLDER, document.id, None)

        assert attachment.title == "A"
        assert _attached(session, document) == [
            (1, 1, "a.md", f"{environment.id}:{FOLDER}/a.md")
        ]
        assert _attached(session, session.get_one(Item, run.id)) == []

    def test_an_item_of_another_project_or_none_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        person: models.User,
    ) -> None:
        run = _session(session, container, project, environment)
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        elsewhere = _session(
            session, container, other, environment, token="another-token"
        )
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())
        pilot_work = container.pilot_work_service()

        for to in (elsewhere.id, uuid.uuid4()):
            with pytest.raises(RecordNotFoundException) as refused:
                pilot_work.attach_file(_worker(run), PATH, to, None)

            assert refused.value.message == f"Item {to} was not found"
        assert _attachments(session) == 0

    @pytest.mark.parametrize(
        ("path", "cause"),
        [
            (
                "/work/Example/docs/missing.md",
                "the controller answered 404 not-found: no such file or directory:"
                " '/work/Example/docs/missing.md'",
            ),
            (
                "/etc/passwd",
                "the controller answered 403 path-outside-work: the path is outside"
                " the environment's /work; '/etc/passwd' leaves /work; only absolute"
                " paths under /work are reachable",
            ),
            (
                f"{FOLDER}/big.bin",
                "the controller answered 413 file-too-large:"
                f" '{FOLDER}/big.bin' is too large; the file surface reads and"
                f" writes files of at most {FILE_SIZE_CAP} bytes",
            ),
            (
                FOLDER,
                "the controller answered 413 file-too-large:"
                f" '{FOLDER}/big.bin' is too large; the file surface reads and"
                f" writes files of at most {FILE_SIZE_CAP} bytes",
            ),
        ],
    )
    def test_a_file_that_cannot_be_copied_attaches_nothing_with_its_reason(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        path: str,
        cause: str,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, f"{FOLDER}/a.md", b"# A\n")
        fake_controller.put_file(
            environment.id, f"{FOLDER}/big.bin", bytes(FILE_SIZE_CAP + 1)
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.pilot_work_service().attach_file(_worker(run), path, None, None)

        assert refused.value.operation == f"attach {path}"
        assert refused.value.cause == cause
        assert _attachments(session) == 0

    @pytest.mark.parametrize(
        ("read", "listing"),
        [
            # A link loop at the path.
            (ControllerProblemType.CONFLICT, None),
            # A FIFO at the path: neither a file nor a folder.
            (ControllerProblemType.NOT_A_FILE, ControllerProblemType.NOT_A_DIRECTORY),
        ],
        ids=["link-loop", "fifo"],
    )
    def test_a_link_loop_or_a_fifo_at_the_path_attaches_nothing_with_the_reads_reason(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        read: ControllerProblemType,
        listing: ControllerProblemType | None,
    ) -> None:
        run = _session(session, container, project, environment)
        problem = ControllerProblem(
            f"read {PATH} in environment {environment.id}", read, "a scripted refusal"
        )
        container.controller_environments.override(
            providers.Object(
                _Refusing(
                    problem,
                    None
                    if listing is None
                    else ControllerProblem(
                        f"list {PATH} in environment {environment.id}",
                        listing,
                        "a scripted listing refusal",
                    ),
                )
            )
        )

        with pytest.raises(InvalidOperationException) as refused:
            container.pilot_work_service().attach_file(_worker(run), PATH, None, None)

        assert refused.value.operation == f"attach {PATH}"
        assert refused.value.cause == problem.cause
        assert _attachments(session) == 0

    def test_a_folder_over_the_calls_cap_of_files_reads_none(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        # The first file in path order a read would refuse.
        fake_controller.put_file(
            environment.id, f"{FOLDER}/0.md", bytes(FILE_SIZE_CAP + 1)
        )
        for number in range(1, MAX_CALL_FILES + 1):
            fake_controller.put_file(environment.id, f"{FOLDER}/{number}.md", b"x")

        with pytest.raises(InvalidOperationException) as refused:
            container.pilot_work_service().attach_file(_worker(run), FOLDER, None, None)

        assert refused.value.cause == (
            f"the folder holds {MAX_CALL_FILES + 1} files, over the"
            f" {MAX_CALL_FILES}-file cap of one call"
        )
        assert _attachments(session) == 0

    def test_a_folder_over_the_calls_cap_of_bytes_attaches_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        for number in range(MAX_CALL_SIZE // FILE_SIZE_CAP):
            fake_controller.put_file(
                environment.id, f"{FOLDER}/{number}.bin", bytes(FILE_SIZE_CAP)
            )
        fake_controller.put_file(environment.id, f"{FOLDER}/last.bin", b"x")

        with pytest.raises(InvalidOperationException) as refused:
            container.pilot_work_service().attach_file(_worker(run), FOLDER, None, None)

        assert refused.value.cause == (
            f"the folder's files are over the {MAX_CALL_SIZE}-byte cap of one call"
        )
        assert _attachments(session) == 0

    def test_an_unreadable_environment_is_the_controllers_failure(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())
        fake_controller.unreadable(environment.id)

        with pytest.raises(ControllerProblem) as failed:
            container.pilot_work_service().attach_file(_worker(run), PATH, None, None)

        assert failed.value.problem_type is ControllerProblemType.ENVIRONMENT_UNREADABLE
        assert _attachments(session) == 0

    def test_an_unanswered_read_attaches_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())
        fake_controller.outage()

        with pytest.raises(ControllerUnreachable):
            container.pilot_work_service().attach_file(_worker(run), PATH, None, None)

        assert _attachments(session) == 0

    @no_answer
    @pytest.mark.parametrize(
        ("path", "call", "after", "asked"),
        [
            pytest.param(PATH, "read_file", 0, PATH, id="a file"),
            pytest.param(FOLDER, "list_folder_files", 0, FOLDER, id="a folder"),
            # Its first read says that the path is no file.
            pytest.param(FOLDER, "read_file", 2, f"{FOLDER}/b.md", id="a file of it"),
        ],
    )
    def test_a_call_that_agents_does_not_answer_attaches_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
        path: str,
        call: str,
        after: int,
        asked: str,
        arrived: bool,
    ) -> None:
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        for file in (PATH, f"{FOLDER}/a.md", f"{FOLDER}/b.md"):
            fake_controller.put_file(environment.id, file, TEXT.encode())
        service = container.pilot_work_service()

        with (
            unanswered(container, call, arrived=arrived, after=after) as lost,
            pytest.raises(ControllerUnreachable),
        ):
            service.attach_file(_worker(run), path, None, None)
        attached = _attachments(session)
        again = service.attach_file(_worker(run), path, None, None)

        assert lost == [(environment.id, asked)]
        assert attached == 0
        assert len(again) == (1 if path == PATH else 2)


TOOL_USE_ID = "toolu_01ABC"


class TestPilotWorkServiceEffects:
    """Each call that changed the record writes its Effects, placed by one
    `server` record of the worker's turn (R18, F41)."""

    def test_a_registration_is_registered_naming_its_place(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        turn = _turn_in_flight(session, run)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())

        item = (
            container.pilot_work_service()
            .register_document(_worker(run), PATH, TOOL_USE_ID)
            .item
        )

        [record] = read_records(session, run.id, limit=10)
        assert (record.record.kind_code, record.turn) == (RecordKind.SERVER, 1)
        assert record.record.payload == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Registered",
                "label": "inbox/2",
                "itemId": str(item.id),
            },
        }
        assert _effects(session) == [
            (turn.id, record.record.id, EffectKind.REGISTERED, item.id)
        ]

    def test_the_path_registered_again_changes_nothing_and_records_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _turn_in_flight(session, run)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())
        pilot_work = container.pilot_work_service()
        pilot_work.register_document(_worker(run), PATH, TOOL_USE_ID)

        pilot_work.register_document(_worker(run), PATH, "toolu_02")

        assert [payload["toolUseId"] for payload in _effect_records(session, run)] == [
            TOOL_USE_ID
        ]
        assert len(_effects(session)) == 1

    def test_a_refused_registration_records_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _turn_in_flight(session, run)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, b"```question id=Q1\n")

        with pytest.raises(InvalidOperationException):
            container.pilot_work_service().register_document(
                _worker(run), PATH, TOOL_USE_ID
            )

        assert _effect_records(session, run) == []
        assert _effects(session) == []

    def test_a_file_attached_is_attached_by_its_title_on_its_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        turn = _turn_in_flight(session, run)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(
            environment.id, PATH, b"---\ntitle: Diagnosis of the 401s\n---\n"
        )

        [attachment] = container.pilot_work_service().attach_file(
            _worker(run), PATH, None, TOOL_USE_ID
        )

        [record] = read_records(session, run.id, limit=10)
        assert record.record.payload == {
            "type": "effect",
            "toolUseId": TOOL_USE_ID,
            "effect": {
                "verb": "Attached",
                "label": "Diagnosis of the 401s",
                "itemId": str(run.id),
            },
        }
        [effect] = session.scalars(select(Effect)).all()
        assert (
            effect.turn_id,
            effect.record_id,
            effect.kind_code,
            effect.attachment_id,
        ) == (turn.id, record.record.id, EffectKind.ATTACHED, attachment.id)

    def test_a_folder_attached_is_one_line_for_an_effect_per_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _turn_in_flight(session, run)
        fake_controller.add_environment(environment.id)
        for name in ("summary.md", "data/answers.json", "data/raw/b.csv"):
            fake_controller.put_file(environment.id, f"{FOLDER}/{name}", b"x")
        fake_controller.put_file(environment.id, PATH, TEXT.encode())
        pilot_work = container.pilot_work_service()
        document = pilot_work.register_document(_worker(run), PATH, "toolu_01").item

        attachments = pilot_work.attach_file(
            _worker(run), f"{FOLDER}/", document.id, "toolu_02"
        )

        registered, attached = read_records(session, run.id, limit=10)
        assert attached.record.payload == {
            "type": "effect",
            "toolUseId": "toolu_02",
            "effect": {
                "verb": "Attached",
                "label": "survey, 3 files",
                "itemId": str(document.id),
            },
        }
        assert [
            (effect.record_id, effect.kind_code, effect.attachment_id)
            for effect in session.scalars(
                select(Effect)
                .where(Effect.record_id == attached.record.id)
                .order_by(Effect.id)
            )
        ] == [
            (attached.record.id, EffectKind.ATTACHED, attachment.id)
            for attachment in attachments
        ]
        assert registered.record.payload["effect"]["verb"] == "Registered"

    def test_a_refused_attachment_records_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _session(session, container, project, environment)
        _turn_in_flight(session, run)
        fake_controller.add_environment(environment.id)

        with pytest.raises(InvalidOperationException):
            container.pilot_work_service().attach_file(
                _worker(run), "/work/Example/missing.md", None, TOOL_USE_ID
            )

        assert _effect_records(session, run) == []
        assert _effects(session) == []

    def test_a_call_outside_a_turn_changes_the_record_and_records_no_effect(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        """A running Session's call that finds no Turn in flight stands, with
        no Turn to record its Effects under."""
        run = _session(session, container, project, environment)
        fake_controller.add_environment(environment.id)
        fake_controller.put_file(environment.id, PATH, TEXT.encode())
        pilot_work = container.pilot_work_service()

        registration = pilot_work.register_document(_worker(run), PATH, TOOL_USE_ID)
        [attachment] = pilot_work.attach_file(_worker(run), PATH, None, TOOL_USE_ID)

        assert registration.minted
        assert attachment.id is not None
        assert _effect_records(session, run) == []
        assert _effects(session) == []
