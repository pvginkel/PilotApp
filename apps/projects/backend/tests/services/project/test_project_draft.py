"""A draft made from the plus (F46.1, F47.1) or by a call (F150.9), and Create project (F48): the draft opened, the handbook and the opening born, the material hung on it, the definition chat closed."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.attachments import Copy
from app.engine.bus import EngineEvent, ManifestChanged, ProjectChanged
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import (
    Attachment,
    Block,
    Chat,
    Document,
    Environment,
    Item,
    ItemAttachment,
    Project,
    ProjectMember,
    ProjectTransition,
    User,
)
from app.models.reference import (
    AttachmentSource,
    CloseCause,
    DocumentRole,
    ProjectState,
    RecordKind,
    TransitionKind,
)
from app.services.chat_close_service import CLOSED
from app.services.container import ServiceContainer
from app.services.session_start_service import SessionStartService
from tests.services.project.support import (
    ADA,
    BRIEF,
    DRAFTED,
    FIRST_WORDS,
    NEWCOMER,
    _ben,
    _create,
    _definition_chat,
    _draft_document,
    _drafted,
    _last_record,
    _members,
    _memberships,
    _opening,
    _pilot,
    _transitions,
)
from tests.support.people import put_person

pytestmark = pytest.mark.usefixtures("store")


@pytest.mark.usefixtures("person")
class TestCreate:
    def test_the_plus_makes_a_draft_its_creator_a_member_its_draft_born_empty(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        draft = container.project_service().create(ADA)

        assert (
            draft.state_code,
            draft.slug,
            draft.name,
            draft.archived,
            draft.autopilot,
            draft.paused,
            draft.created_by_user_id,
        ) == (ProjectState.DRAFT, None, None, False, False, False, person.id)
        assert [
            membership.left_at for membership in _memberships(session, draft, person)
        ] == [None]
        assert _transitions(session, draft) == []
        (document,) = session.scalars(
            select(Document).where(Document.project_id == draft.id)
        )
        assert (document.role_code, document.path, document.published_text) == (
            DocumentRole.DRAFT,
            "project.md",
            "",
        )

    def test_it_is_in_the_project_list_as_a_draft_the_creators(
        self, container: ServiceContainer
    ) -> None:
        draft = container.project_service().create(ADA)

        (tab,) = container.project_service().tabs(ADA, archived=False)
        assert (tab.project.id, tab.project.state_code, tab.status, tab.member) == (
            draft.id,
            ProjectState.DRAFT,
            None,
            True,
        )

    def test_once_committed_its_folder_is_announced_to_the_store(
        self, container: ServiceContainer, engine_events: list[EngineEvent]
    ) -> None:
        with scoped_session(container):
            draft_id = container.project_service().create(ADA).id
            assert engine_events == []

        assert ProjectChanged(draft_id) in engine_events
        assert ManifestChanged() in engine_events

    def test_a_caller_without_a_handle_is_refused(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        with pytest.raises(InvalidOperationException) as raised:
            container.project_service().create(NEWCOMER)

        assert raised.value.message == (
            "Cannot start a new project because you have not chosen your handle yet"
        )
        assert session.scalars(select(Project)).all() == []


class TestCreateByCall:
    """A call's draft (F150.9; DB 339, 155, 156; V18, V19, V21)."""

    def test_the_service_user_is_its_creator_and_no_member(
        self, session: DbSession, container: ServiceContainer, service_user: User
    ) -> None:
        draft = container.project_service().create_by_call(service_user, None, None)

        assert (
            draft.state_code,
            draft.slug,
            draft.name,
            draft.archived,
            draft.autopilot,
            draft.paused,
            draft.unattended,
            draft.created_by_user_id,
        ) == (
            ProjectState.DRAFT,
            None,
            None,
            False,
            False,
            False,
            False,
            service_user.id,
        )
        assert _members(session, draft) == []
        assert _transitions(session, draft) == []
        assert _draft_document(session, draft).published_text == ""

    def test_its_members_are_the_person_for_names_and_everyone_whose_switch_is_on(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
    ) -> None:
        people = container.people_service()
        ben = _ben(container)
        people.switch_join_calls(ben, False)
        cy = put_person(container, "cy", "Cy Example")
        people.switch_join_calls(cy, False)
        put_person(container, "dee", "Dee Example")
        started = datetime.now(UTC)

        draft = container.project_service().create_by_call(service_user, None, "cy")

        assert _members(session, draft) == [("ada", None), ("cy", None), ("dee", None)]
        assert {
            membership.joined_at
            for membership in session.scalars(
                select(ProjectMember).where(ProjectMember.project_id == draft.id)
            )
        } == {draft.created_at}
        assert started <= draft.created_at <= datetime.now(UTC)

    def test_pilot_and_a_service_user_join_none_though_their_switch_reads_on(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
    ) -> None:
        assert (_pilot(session).join_calls, service_user.join_calls) == (True, True)

        draft = container.project_service().create_by_call(service_user, None, None)

        assert _members(session, draft) == [("ada", None)]

    def test_a_switch_turned_on_joins_the_drafts_started_after_it_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
    ) -> None:
        people = container.people_service()
        people.switch_join_calls(person, False)
        while_off = container.project_service().create_by_call(service_user, None, None)
        people.switch_join_calls(person, True)

        after = container.project_service().create_by_call(service_user, None, None)

        assert _members(session, while_off) == []
        assert _members(session, after) == [("ada", None)]

    def test_the_person_for_names_is_a_member_once(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
    ) -> None:
        draft = container.project_service().create_by_call(service_user, None, "ada")

        assert _members(session, draft) == [("ada", None)]

    @pytest.mark.parametrize("handle", ["nobody", "fleet", "agent"])
    def test_a_for_that_names_no_person_is_refused_and_no_draft_made(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
        handle: str,
    ) -> None:
        with pytest.raises(RecordNotFoundException) as raised:
            container.project_service().create_by_call(service_user, None, handle)

        assert raised.value.message == f"Person {handle} was not found"
        assert session.scalars(select(Project)).all() == []

    @pytest.mark.parametrize(
        ("autopilot", "unattended", "kinds"),
        [
            (True, False, [TransitionKind.AUTOPILOT_ON]),
            (False, True, [TransitionKind.UNATTENDED_ON]),
            (True, True, [TransitionKind.AUTOPILOT_ON, TransitionKind.UNATTENDED_ON]),
        ],
        ids=["autopilot", "unattended", "both"],
    )
    def test_its_switches_are_written_at_its_birth_by_the_service_user(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
        autopilot: bool,
        unattended: bool,
        kinds: list[TransitionKind],
    ) -> None:
        """F4, F151; DB 340: `autopilot_on` and `unattended_on` at the draft's
        `created_at`, by the service user, the draft's caches with them."""
        draft = container.project_service().create_by_call(
            service_user, None, "ada", autopilot=autopilot, unattended=unattended
        )

        assert _transitions(session, draft) == [
            (kind, draft.created_at, service_user.id) for kind in kinds
        ]
        assert (
            draft.state_code,
            draft.autopilot,
            draft.unattended,
            draft.paused,
        ) == (ProjectState.DRAFT, autopilot, unattended, False)

    def test_unattended_with_nobody_to_reach_is_refused_and_nothing_written(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
    ) -> None:
        """F151.6; DB 341."""
        container.people_service().switch_join_calls(person, False)

        with pytest.raises(InvalidOperationException) as refused:
            container.project_service().create_by_call(
                service_user, None, None, autopilot=True, unattended=True
            )

        assert refused.value.message == (
            "Cannot start an unattended project because it has nobody to reach:"
            " name a person for it, or start it attended"
        )
        assert session.scalars(select(Project)).all() == []
        assert session.scalars(select(ProjectTransition)).all() == []

    @pytest.mark.parametrize(
        ("join_calls", "for_handle"),
        [(False, "ada"), (True, None)],
        ids=["for", "switch"],
    )
    def test_unattended_with_someone_to_reach_starts_its_draft(
        self,
        session: DbSession,
        container: ServiceContainer,
        service_user: User,
        person: User,
        join_calls: bool,
        for_handle: str | None,
    ) -> None:
        container.people_service().switch_join_calls(person, join_calls)

        draft = container.project_service().create_by_call(
            service_user, None, for_handle, unattended=True
        )

        assert _members(session, draft) == [("ada", None)]
        assert draft.unattended is True

    def test_a_persons_draft_is_born_attended_with_auto_pilot_off(
        self, session: DbSession, container: ServiceContainer, person: User
    ) -> None:
        draft = container.project_service().create(ADA)

        assert (draft.autopilot, draft.unattended) == (False, False)
        assert _transitions(session, draft) == []

    def test_a_title_names_the_draft_in_its_front_matter(
        self, session: DbSession, container: ServiceContainer, service_user: User
    ) -> None:
        draft = container.project_service().create_by_call(
            service_user, "Sort: the inbox #12", None
        )

        assert draft.name == "Sort: the inbox #12"
        text = _draft_document(session, draft).published_text
        assert text == "---\ntitle: 'Sort: the inbox #12'\n---\n"

    def test_it_is_in_the_project_list_as_a_draft_and_announced_to_the_store(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        service_user: User,
        person: User,
    ) -> None:
        with scoped_session(container):
            draft_id = (
                container.project_service().create_by_call(service_user, None, None).id
            )
            assert engine_events == []

        assert ProjectChanged(draft_id) in engine_events
        assert ManifestChanged() in engine_events
        (tab,) = container.project_service().tabs(ADA, archived=False)
        assert (tab.project.id, tab.project.state_code, tab.member) == (
            draft_id,
            ProjectState.DRAFT,
            True,
        )

    def test_at_create_project_its_opening_is_the_service_users_its_words_the_brief(
        self,
        container: ServiceContainer,
        session: DbSession,
        starts: SessionStartService,
        service_user: User,
        person: User,
    ) -> None:
        draft = container.project_service().create_by_call(
            service_user, "Sort the inbox", "ada"
        )
        _definition_chat(session, draft, service_user, BRIEF)
        container.document_service().publish(_draft_document(session, draft), DRAFTED)

        _create(container, draft.id)

        opening = _opening(session, draft)
        assert (
            opening.seq,
            opening.title,
            opening.created_by_user_id,
            opening.created_by_session_id,
        ) == (1, "KubeCoder fleet started this project", service_user.id, None)
        assert session.get_one(Document, opening.id).published_text == BRIEF
        ((kind, _, by), _) = _transitions(session, draft)
        assert (kind, by) == (TransitionKind.OPENED, person.id)
        assert _members(session, draft) == [("ada", None)]


def _hung_on(db: DbSession, item: Item) -> list[tuple[int, int, str, AttachmentSource]]:
    """The item's attachments in order: position, batch, file name, source."""
    return [
        (position, batch, filename, source)
        for position, batch, filename, source in db.execute(
            select(
                ItemAttachment.position,
                Attachment.batch,
                Attachment.filename,
                Attachment.source_code,
            )
            .join(Attachment, Attachment.id == ItemAttachment.attachment_id)
            .where(ItemAttachment.item_id == item.id)
            .order_by(ItemAttachment.position)
        )
    ]


def _material(
    container: ServiceContainer,
    run: models.Session,
    environment: Environment,
    *filenames: str,
) -> None:
    """Files Pilot attached in the definition chat, one batch, on nothing."""
    container.attach_service().attach(
        None,
        run,
        [
            Copy("A file", name, "text/markdown", b"A", f"/work/Notes/{name}")
            for name in filenames
        ],
        environment_id=environment.id,
    )


@pytest.mark.usefixtures("person", "starts")
class TestCreateProject:
    """Create project (F48): the draft opened, the handbook and the opening
    born, the material hung on it, the definition chat closed."""

    def test_it_opens_the_draft_by_its_person_its_slug_the_drafts(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)
        started = datetime.now(UTC)

        _create(container, draft.id)

        ((kind, at, by), _) = _transitions(session, draft)
        assert (kind, by) == (TransitionKind.OPENED, person.id)
        assert started <= at <= datetime.now(UTC)
        assert (draft.state_code, draft.slug, draft.name) == (
            ProjectState.OPEN,
            "camp-site",
            "Camp site",
        )

    def test_the_handbook_and_the_journal_are_born_empty_beside_the_draft(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        _create(container, draft.id)

        assert [
            (document.role_code, document.path, document.published_text)
            for document in session.scalars(
                select(Document)
                .where(Document.project_id == draft.id)
                .order_by(Document.path)
            )
        ] == [
            (DocumentRole.HANDBOOK, "handbook.md", ""),
            (DocumentRole.JOURNAL, "journal.md", ""),
            (DocumentRole.DRAFT, "project.md", DRAFTED),
        ]

    def test_the_opening_is_the_first_message_verbatim_by_its_author(
        self, container: ServiceContainer, session: DbSession
    ) -> None:
        ben = _ben(container)
        draft = _drafted(container, session, ben)

        _create(container, draft.id)

        opening = _opening(session, draft)
        assert (
            opening.seq,
            opening.title,
            opening.created_by_user_id,
            opening.created_by_session_id,
        ) == (1, "Ben Example started this project", ben.id, None)
        assert session.get_one(Document, opening.id).published_text == FIRST_WORDS

    def test_the_first_message_of_its_first_definition_chat_is_the_opening(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        """A draft archived and brought back has a definition chat of each
        (F130.2); the first message is the first one's."""
        draft = _drafted(container, session, person, words=(FIRST_WORDS,))
        container.project_service().transition(ADA, draft.id, TransitionKind.ARCHIVED)
        container.project_service().transition(
            ADA, draft.id, TransitionKind.BROUGHT_BACK
        )
        _definition_chat(session, draft, _ben(container), "Somewhere else.")

        _create(container, draft.id)

        opening = _opening(session, draft)
        assert opening.created_by_user_id == person.id
        assert session.get_one(Document, opening.id).published_text == FIRST_WORDS

    def test_the_drafts_copy_then_its_material_hang_on_the_opening(
        self,
        container: ServiceContainer,
        session: DbSession,
        person: User,
        environment: Environment,
    ) -> None:
        draft = container.project_service().create(ADA)
        run = _definition_chat(session, draft, person, FIRST_WORDS)
        _material(container, run, environment, "b.md", "a.md")
        _material(container, run, environment, "c.md")
        container.document_service().publish(_draft_document(session, draft), DRAFTED)

        _create(container, draft.id)

        opening = _opening(session, draft)
        assert _hung_on(session, opening) == [
            (1, 3, "project.md", AttachmentSource.DRAFT),
            (2, 1, "a.md", AttachmentSource.FILE),
            (3, 1, "b.md", AttachmentSource.FILE),
            (4, 2, "c.md", AttachmentSource.FILE),
        ]
        copy = session.scalars(
            select(Attachment).where(
                Attachment.project_id == draft.id,
                Attachment.source_code == AttachmentSource.DRAFT,
            )
        ).one()
        assert (copy.title, copy.content_type, copy.size) == (
            "Camp site",
            "text/markdown",
            len(DRAFTED.encode()),
        )
        assert container.attachment_store().get(copy) == DRAFTED.encode()
        assert container.timeline_service().timeline(draft.id).unhung_attachments == []

    def test_the_definition_chat_closes_created_its_close_its_last_record(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)
        (chat,) = session.scalars(select(Chat).where(Chat.project_id == draft.id))

        _create(container, draft.id)

        session.refresh(chat)
        ((_, at, _), _) = _transitions(session, draft)
        assert (chat.close_cause_code, chat.closed_at) == (CloseCause.CREATED, at)
        assert _last_record(session, session.get_one(models.Session, chat.id)) == (
            RecordKind.SERVER,
            {"type": CLOSED, "cause": "created"},
        )

    def test_an_ask_the_draft_leaves_open_stays_open(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        draft = _drafted(container, session, person)

        _create(container, draft.id)

        (block,) = session.scalars(
            select(Block).where(Block.document_id == _draft_document(session, draft).id)
        )
        assert (block.local_id, block.answer, block.answered_by_user_id) == (
            "D1",
            None,
            None,
        )

    def test_once_committed_its_folder_is_the_slugs(
        self,
        container: ServiceContainer,
        engine_events: list[EngineEvent],
        person: User,
    ) -> None:
        with scoped_session(container) as db:
            draft = _drafted(container, db, person)
            draft_id, folder = draft.id, f"draft-{draft.number}"
        engine_events.clear()

        with scoped_session(container):
            _create(container, draft_id)
            assert engine_events == []

        assert ManifestChanged() in engine_events
        assert ProjectChanged(draft_id) in engine_events
        with scoped_session(container):
            paths = [entry.path for entry in container.tree_service().manifest()]
        assert "camp-site/project.md" in paths
        assert "camp-site/handbook.md" in paths
        assert "camp-site/journal.md" in paths
        assert not any(path.startswith(f"{folder}/") for path in paths)
