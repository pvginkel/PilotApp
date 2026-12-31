"""`pilot-store`'s attachments: `add_item`'s and `attach_file`'s (TD §4.5, F86)."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.engine.attachments import MAX_CALL_FILES, MAX_CALL_SIZE, copied
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Attachment, Environment, Item, ItemAttachment, Project, User
from app.models.reference import ChatKind, EffectKind
from app.services.container import ServiceContainer
from app.services.controller_transport import FILE_SIZE_CAP
from app.utils.after_commit import clear_after_commit_callbacks
from tests.services.pilot_store.support import (
    DECISION,
    ELSEWHERE,
    NOTICE,
    TOOL_USE_ID,
    _added,
    _admitted,
    _bear,
    _brain,
    _chat,
    _effect_record,
    _effects,
    _opened,
    _other_project,
    _service,
)
from tests.support.fake_controller import ControllerClient, ServedFakeController

DESIGN = "/work/Elsewhere/design"


def _attachments(db: DbSession, item: Item) -> list[Attachment]:
    return list(
        db.scalars(
            select(Attachment)
            .join(ItemAttachment, ItemAttachment.attachment_id == Attachment.id)
            .where(ItemAttachment.item_id == item.id)
            .order_by(ItemAttachment.position)
        )
    )


def _elsewhere(fake_controller: ServedFakeController) -> None:
    """The environment elsewhere, holding a design folder of two files."""
    fake_controller.add_environment(ELSEWHERE, name="Elsewhere-1")
    fake_controller.put_file(ELSEWHERE, f"{DESIGN}/README.md", b"# The design\n")
    fake_controller.put_file(ELSEWHERE, f"{DESIGN}/data/model.md", b"The model.\n")


class TestPilotStoreServiceAddItemAttachments:
    def test_attachments_made_and_outside_material_hang_in_their_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        sketch = _bear(container, project, run, "notice", "Sketches", NOTICE)
        [made] = container.attach_service().attach(
            sketch,
            run,
            [copied("sketch.md", "/work/PilotProjects/sketch.md", b"# Sketch\n")],
            environment_id=environment.id,
        )

        added = _service(container).add_item(
            _admitted(run),
            _added(
                kind="decision",
                markdown=DECISION,
                attachments=[f"{ELSEWHERE}:{DESIGN}/README.md", str(made.id)],
            ),
            TOOL_USE_ID,
        )
        clear_after_commit_callbacks()

        copy, again = _attachments(session, added.item)
        assert again.id == made.id
        assert (
            copy.title,
            copy.filename,
            copy.source_environment_id,
            copy.source_path,
            copy.created_by_session_id,
        ) == ("The design", "README.md", ELSEWHERE, f"{DESIGN}/README.md", run.id)
        assert session.get(Environment, ELSEWHERE) is not None
        assert [
            (e.kind_code, e.item_id, e.attachment_id) for e in _effects(session)
        ] == [
            (EffectKind.ADDED, added.item.id, None),
            (EffectKind.ATTACHED, None, copy.id),
            (EffectKind.ATTACHED, None, made.id),
        ]
        assert added.line.label == "Decision · Which tent?"

    def test_an_attachment_of_another_project_is_not_found_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs_run = _brain(session, other, environment, token="their-token")
        notice = _bear(container, other, theirs_run, "notice", "Theirs", NOTICE)
        [theirs] = container.attach_service().attach(
            notice,
            theirs_run,
            [copied("a.md", "/work/PilotProjects/a.md", b"A")],
            environment_id=environment.id,
        )
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(kind="notice", markdown=NOTICE, attachments=[str(theirs.id)]),
                TOOL_USE_ID,
            )

        assert refused.value.message == f"Attachment {theirs.id} was not found"
        assert (
            session.scalars(select(Item).where(Item.project_id == project.id)).all()
            == []
        )

    def test_material_that_cannot_be_copied_is_refused_and_nothing_minted(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice",
                    markdown=NOTICE,
                    attachments=[f"{ELSEWHERE}:{DESIGN}/gone.md"],
                ),
                TOOL_USE_ID,
            )

        assert refused.value.message == (
            "Cannot add a notice item because the controller answered 404"
            f" not-found: no such file or directory: '{DESIGN}/gone.md'"
        )
        assert session.scalars(select(Item)).all() == []
        assert session.scalars(select(Attachment)).all() == []


class TestPilotStoreServiceAddItemCaps:
    def test_sources_over_the_calls_cap_of_files_together_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE)
        for number in range(MAX_CALL_FILES):
            fake_controller.put_file(ELSEWHERE, f"{DESIGN}/{number}.md", b"x")
        fake_controller.put_file(ELSEWHERE, "/work/Elsewhere/one.md", b"x")
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice",
                    markdown=NOTICE,
                    attachments=[
                        f"{ELSEWHERE}:{DESIGN}",
                        f"{ELSEWHERE}:/work/Elsewhere/one.md",
                    ],
                ),
                TOOL_USE_ID,
            )

        assert refused.value.cause == (
            f"its material is {MAX_CALL_FILES + 1} files, over the"
            f" {MAX_CALL_FILES}-file cap of one call"
        )
        assert session.scalars(select(Item)).all() == []

    def test_sources_over_the_calls_cap_of_bytes_together_are_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        fake_controller.add_environment(ELSEWHERE)
        for number in range(MAX_CALL_SIZE // FILE_SIZE_CAP):
            fake_controller.put_file(
                ELSEWHERE, f"{DESIGN}/{number}.bin", bytes(FILE_SIZE_CAP)
            )
        fake_controller.put_file(ELSEWHERE, "/work/Elsewhere/one.md", b"x")
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).add_item(
                _admitted(run),
                _added(
                    kind="notice",
                    markdown=NOTICE,
                    attachments=[
                        f"{ELSEWHERE}:{DESIGN}",
                        f"{ELSEWHERE}:/work/Elsewhere/one.md",
                    ],
                ),
                TOOL_USE_ID,
            )

        assert refused.value.cause == (
            f"its material is over the {MAX_CALL_SIZE}-byte cap of one call"
        )
        assert session.scalars(select(Attachment)).all() == []


class TestPilotStoreServiceAttachFile:
    def test_a_file_is_copied_from_its_environment_and_hung_on_to(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        attached = _service(container).attach_file(
            _admitted(run), f"{ELSEWHERE}:{DESIGN}/README.md", item.id, TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        [attachment] = attached.attachments
        assert _attachments(session, item) == [attachment]
        assert (
            attachment.title,
            attachment.source_environment_id,
            attachment.source_path,
            attachment.created_by_session_id,
        ) == ("The design", ELSEWHERE, f"{DESIGN}/README.md", run.id)
        assert session.get_one(Environment, ELSEWHERE).name == "Elsewhere-1"
        assert (attached.line.verb, attached.line.label) == ("Attached", "The design")
        assert _effect_record(session, run)["effect"] == {
            "verb": "Attached",
            "label": "The design",
            "itemId": str(item.id),
        }
        [effect] = _effects(session)
        assert (effect.kind_code, effect.attachment_id) == (
            EffectKind.ATTACHED,
            attachment.id,
        )

    def test_a_folder_is_one_batch_one_attachment_per_file(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "decision", "Which tent?", DECISION)

        attached = _service(container).attach_file(
            _admitted(run), f"{ELSEWHERE}:{DESIGN}", item.id, TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert [
            (attachment.batch, attachment.filename)
            for attachment in attached.attachments
        ] == [(1, "README.md"), (1, "data/model.md")]
        assert attached.line.label == "design, 2 files"
        assert len(_effects(session)) == 2

    def test_without_to_it_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", None, TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot attach {ELSEWHERE}:{DESIGN} because it names no item to hang"
            " on: give `to`"
        )

    def test_without_to_in_a_drafts_definition_chat_it_hangs_on_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _chat(session, _brain(session, project, environment))

        attached = _service(container).attach_file(
            _admitted(run), f"{ELSEWHERE}:{DESIGN}", None, TOOL_USE_ID
        )
        clear_after_commit_callbacks()

        assert [
            (attachment.project_id, attachment.batch, attachment.filename)
            for attachment in attached.attachments
        ] == [(project.id, 1, "README.md"), (project.id, 1, "data/model.md")]
        assert session.scalars(select(ItemAttachment)).all() == []
        assert _effect_record(session, run)["effect"] == {
            "verb": "Attached",
            "label": "design, 2 files",
        }
        assert [
            (effect.kind_code, effect.attachment_id) for effect in _effects(session)
        ] == [
            (EffectKind.ATTACHED, attachment.id) for attachment in attached.attachments
        ]

    @pytest.mark.parametrize(
        "kind",
        [
            pytest.param(ChatKind.PROJECT, id="the project's chat"),
            pytest.param(ChatKind.DEFINITION, id="its definition chat past Create"),
        ],
    )
    def test_without_to_past_create_it_is_refused(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        kind: ChatKind,
    ) -> None:
        run = _chat(session, _brain(session, project, environment), kind)
        _opened(session, project)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", None, TOOL_USE_ID
            )

        assert refused.value.message.endswith("it names no item to hang on: give `to`")
        assert session.scalars(select(Attachment)).all() == []

    def test_a_to_of_another_project_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        project: Project,
        environment: Environment,
        person: User,
    ) -> None:
        other = _other_project(session, person)
        theirs = _bear(
            container,
            other,
            _brain(session, other, environment, token="their-token"),
            "notice",
            "Theirs",
            NOTICE,
        )
        run = _brain(session, project, environment)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", theirs.id, TOOL_USE_ID
            )

        assert refused.value.message == f"Item {theirs.id} was not found"

    def test_an_environment_the_controller_does_not_have_is_not_found(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        project: Project,
        environment: Environment,
    ) -> None:
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "notice", "The lake", NOTICE)

        with pytest.raises(RecordNotFoundException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:{DESIGN}", item.id, TOOL_USE_ID
            )

        assert refused.value.message == f"Environment {ELSEWHERE} was not found"
        assert session.get(Environment, ELSEWHERE) is None

    def test_a_file_the_controller_refuses_is_refused_and_nothing_attached(
        self,
        session: DbSession,
        container: ServiceContainer,
        controller_client: ControllerClient,
        fake_controller: ServedFakeController,
        project: Project,
        environment: Environment,
    ) -> None:
        _elsewhere(fake_controller)
        run = _brain(session, project, environment)
        item = _bear(container, project, run, "notice", "The lake", NOTICE)

        with pytest.raises(InvalidOperationException) as refused:
            _service(container).attach_file(
                _admitted(run), f"{ELSEWHERE}:/etc/passwd", item.id, TOOL_USE_ID
            )

        assert refused.value.message == (
            f"Cannot attach {ELSEWHERE}:/etc/passwd because the controller answered"
            " 403 path-outside-work: the path is outside the environment's /work;"
            " '/etc/passwd' leaves /work; only absolute paths under /work are"
            " reachable"
        )
        assert session.scalars(select(Attachment)).all() == []
        assert _effects(session) == []
