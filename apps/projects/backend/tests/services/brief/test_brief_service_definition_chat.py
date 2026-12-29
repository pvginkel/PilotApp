"""A conversation's brief (design 3 §5.3, "A conversation"; F150.12; DB 334, 336), and the
definition chat's first Turn, from the plus and by a call (design 3 §5.3; F150.9; V20)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Document, Environment, Project, ProjectMember, Turn, User
from app.models.reference import (
    ChatKind,
    CloseCause,
    ProjectState,
    SessionState,
    TransitionKind,
    TurnCause,
)
from app.services.auth_service import AuthContext
from app.services.brief_service import (
    CONVERSATION_KIND_LINE,
    BriefService,
    Call,
    conversation_kind,
    create_refused,
)
from app.services.container import ServiceContainer
from tests.services.brief.support import (
    AT,
    CHANGED,
    CHORE,
    CONVERSATION_HEAD,
    DEFERRED,
    FINISH,
    HANDBOOK,
    HOMELESS,
    PLAN,
    PLAN_NOTES,
    PLANNED,
    QUOTED,
    _attached,
    _closed_chat,
    _dated,
    _transition,
)
from tests.support.chats import close_chat, open_chat
from tests.support.people import put_person


def _link(draft: Project) -> str:
    """The line with the project's link of a brief of the draft `draft`."""
    return f"The project's link: http://localhost:3500/projects/draft-{draft.number}/"


class TestConversation:
    """Design 3 §5.3, "A conversation"; F150.12; DB 334, 336."""

    def test_an_open_projects_brief_with_nothing_more_is_the_switch_and_the_message(
        self, briefs: BriefService, opened: Project, caller: Environment
    ) -> None:
        assert briefs.conversation(
            opened, caller, "ui-sweep-triage", "How is the fix going?", AT
        ) == (
            f"{CONVERSATION_HEAD}\n\n"
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md).\n\n"
            "The message, from the session in RecipeBox-2:\n"
            "How is the fix going?"
        )

    def test_it_carries_neither_what_changed_nor_a_quoted_item(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        caller: Environment,
        project_session: models.Session,
    ) -> None:
        """A caller reads its own conversations alone: no chat's close is its
        previous, and its words' quote tags are its own."""
        chore = container.document_service().bear_item(
            opened, "action", "Stir the pot", project_session, CHORE
        )
        _dated(session, opened, datetime(2026, 10, 26, 8, tzinfo=UTC))
        _closed_chat(session, opened, datetime(2026, 10, 25, 17, 10, tzinfo=UTC))
        words = f'<quoted_item id="{chore.id}">Old chore</quoted_item id="{chore.id}"> Done?'

        brief = briefs.conversation(opened, caller, "triage", words, AT)

        assert CHANGED not in brief and QUOTED not in brief
        assert brief.endswith(f"The message, from the session in RecipeBox-2:\n{words}")

    def test_a_call_that_named_no_session_names_its_environment_alone(
        self, briefs: BriefService, opened: Project, caller: Environment
    ) -> None:
        brief = briefs.conversation(opened, caller, None, "How is it going?", AT)

        assert brief.splitlines()[2] == (
            "Pilot's brief · a conversation with a session in RecipeBox-2"
            ' (example-recipebox-1a2b3c) · project "Soup club" ·'
            " /work/Projects/soup-club · 2026-10-26T09:30:15Z"
        )

    def test_an_environment_named_by_its_id_is_named_so(
        self, session: DbSession, briefs: BriefService, opened: Project
    ) -> None:
        """One the controller could not report on."""
        unknown = Environment(
            id="example-unknown-9z8y", name="example-unknown-9z8y", exempt=False
        )
        session.add(unknown)
        session.flush()

        brief = briefs.conversation(opened, unknown, "night-run", "Hello", AT)

        assert (
            "a conversation with a session in example-unknown-9z8y"
            " (example-unknown-9z8y, session night-run) ·"
        ) in brief
        assert brief.endswith(
            "The message, from the session in example-unknown-9z8y:\nHello"
        )

    def test_every_line_that_holds_is_in_the_frames_order_and_no_earlier_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        caller: Environment,
        project_session: models.Session,
    ) -> None:
        opened.autopilot = opened.paused = True
        _transition(
            session,
            opened,
            person,
            TransitionKind.PAUSED,
            datetime(2026, 10, 26, 8, tzinfo=UTC),
        )
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        item = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)
        _closed_chat(session, opened, datetime(2026, 10, 25, 17, 10, tzinfo=UTC))

        brief = briefs.conversation(
            opened, caller, "ui-sweep-triage", "Start triage here.", AT
        )

        path = f"soup-club/{session.get_one(models.Document, item.id).path}"
        assert brief == (
            f"{CONVERSATION_HEAD}\n\n"
            "Auto pilot: on — the granted column holds for this session"
            " (rules/grants.md).\n"
            "The project is paused since 2026-10-26T08:00:00Z: anything you start"
            " is held until it resumes — say so.\n\n"
            f"{PLANNED}\n\n"
            f"{PLAN_NOTES}\n"
            f"{HOMELESS}\n"
            f"- {item.id}/D1 in {path} (Soup chores), to: fix\n"
            f"- {item.id}/Q1 in {path} (Soup chores), to: plan\n\n"
            "The message, from the session in RecipeBox-2:\n"
            "Start triage here."
        )

    def test_a_finished_projects_has_the_finish_line_and_no_switch_or_deferrals(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        caller: Environment,
        project_session: models.Session,
    ) -> None:
        """DB 334: it reads only, as the project's chat does, so it carries
        the state and the handbook but no deferral without a home, whose
        line asks for a write."""
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        item = container.document_service().bear_item(
            opened, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(item, person)
        container.document_service().bear_handbook(opened, "# Handbook\n")
        _transition(
            session,
            opened,
            person,
            TransitionKind.FINISHED,
            datetime(2026, 10, 25, 18, tzinfo=UTC),
        )
        opened.state_code = ProjectState.FINISHED

        brief = briefs.conversation(
            opened, caller, "ui-sweep-triage", "What was settled?", AT
        )

        assert brief == (
            f"{CONVERSATION_HEAD}\n\n"
            f"{FINISH}\n\n"
            f"{PLANNED}\n\n"
            f"{PLAN_NOTES}\n\n"
            f"{HANDBOOK}\n"
            "# Handbook\n\n"
            "The message, from the session in RecipeBox-2:\n"
            "What was settled?"
        )

    def test_the_kind_line_opens_as_the_stores_map_reads_it(
        self, caller: Environment
    ) -> None:
        assert conversation_kind(caller, "ui-sweep-triage").startswith(
            f"{CONVERSATION_KIND_LINE} RecipeBox-2 ("
        )
        assert CONVERSATION_KIND_LINE == "a conversation with a session in"


class TestMessageFrom:
    def test_it_names_the_person_and_whether_they_are_a_member(
        self, session: DbSession, briefs: BriefService, opened: Project, person: User
    ) -> None:
        stranger = briefs.message_from(opened, person)
        session.add(
            ProjectMember(project_id=opened.id, user_id=person.id, joined_at=AT)
        )
        session.flush()

        assert (stranger, briefs.message_from(opened, person)) == (
            "The message, from ada (not a member):",
            "The message, from ada (member):",
        )

    def test_a_member_who_left_is_not_one(
        self, session: DbSession, briefs: BriefService, opened: Project, person: User
    ) -> None:
        session.add(
            ProjectMember(
                project_id=opened.id, user_id=person.id, joined_at=AT, left_at=AT
            )
        )
        session.flush()

        assert briefs.message_from(opened, person) == (
            "The message, from ada (not a member):"
        )


@pytest.fixture
def draft(
    session: DbSession, container: ServiceContainer, project: Project, person: User
) -> Project:
    """`project`, a draft from the plus: `person` its member, its draft born
    empty."""
    session.add(ProjectMember(project_id=project.id, user_id=person.id, joined_at=AT))
    session.flush()
    container.document_service().bear_draft(project)
    return project


class TestDefinitionChat:
    """The definition chat's first Turn, from the plus (design 3 §5.3)."""

    def test_an_empty_drafts_brief_is_the_draft_its_starter_and_the_message(
        self, briefs: BriefService, draft: Project, person: User
    ) -> None:
        assert briefs.definition_chat(draft, person, "Garden sensors?", AT) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{draft.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(draft)}\n\n"
            "The draft: project.md, empty. The person who started it: ada"
            " (member).\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            "Garden sensors?"
        )

    def test_a_written_draft_names_the_project_and_counts_what_is_attached(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        draft: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        document = session.scalars(
            select(Document).where(Document.project_id == draft.id)
        ).one()
        container.document_service().publish(document, "# Garden sensors\n\nSoil.\n")
        _attached(session, draft, project_session, "soil.md")

        brief = briefs.definition_chat(draft, person, "Hi", AT)

        assert brief.startswith(
            "/create\n\n"
            'Pilot\'s brief · the definition chat · project "Garden sensors" ·'
            f" /work/Projects/draft-{draft.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(draft)}\n\n"
            "The draft: project.md. The person who started it: ada (member).\n"
            "Attachments so far: 1 file (timeline.json lists it).\n\n"
        )
        _attached(session, draft, project_session, "rain.md")
        assert "\nAttachments so far: 2 files (timeline.json lists them).\n" in (
            briefs.definition_chat(draft, person, "Hi", AT)
        )

    def test_another_persons_first_message_is_named(
        self, container: ServiceContainer, briefs: BriefService, draft: Project
    ) -> None:
        bea = put_person(container, "bea", "Bea Example")

        brief = briefs.definition_chat(draft, bea, "Hi", AT)

        assert brief.endswith(
            "The person who started it: ada (member).\n"
            "Attachments so far: none.\n\n"
            "The message, from bea (not a member):\n"
            "Hi"
        )

    def test_it_ends_with_the_words_verbatim(
        self, briefs: BriefService, draft: Project, person: User
    ) -> None:
        words = '  <quoted_path path="project.md">Soil</quoted_path path="project.md">\n\nWhy?\n'

        assert briefs.definition_chat(draft, person, words, AT).endswith(
            f"The message:\n{words}"
        )


BRIEF = "Sort the inbox.\n\nStart with the oldest card."


class TestDefinitionChatByACall:
    """The definition chat's first Turn, by a call (design 3 §5.3; F150.9;
    V20)."""

    @pytest.fixture
    def called(
        self, container: ServiceContainer, service_user: User, person: User
    ) -> Project:
        """A call's draft, for `person`."""
        return container.project_service().create_by_call(service_user, None, "ada")

    def test_the_call_stands_in_place_of_the_person_who_started_it(
        self, briefs: BriefService, called: Project, service_user: User
    ) -> None:
        call = Call(environment="Automation", for_handle="ada")

        assert briefs.definition_chat(called, service_user, BRIEF, AT, call) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{called.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{BRIEF}"
        )

    @pytest.mark.parametrize(
        ("call", "started"),
        [
            (Call("Automation", None), "Started by a call from Automation."),
            (Call(None, "ada"), "Started by a call, for ada."),
            (Call(None, None), "Started by a call."),
        ],
    )
    def test_what_the_call_did_not_name_is_left_out(
        self,
        briefs: BriefService,
        called: Project,
        service_user: User,
        call: Call,
        started: str,
    ) -> None:
        brief = briefs.definition_chat(called, service_user, BRIEF, AT, call)

        assert f"\nThe draft: project.md, empty. {started}\n" in brief

    def test_a_titled_draft_names_the_project(
        self, container: ServiceContainer, briefs: BriefService, service_user: User
    ) -> None:
        titled = container.project_service().create_by_call(
            service_user, "Sort the inbox", None
        )

        brief = briefs.definition_chat(
            titled, service_user, BRIEF, AT, Call("Automation", None)
        )

        assert brief.startswith(
            "/create\n\n"
            'Pilot\'s brief · the definition chat · project "Sort the inbox" ·'
            f" /work/Projects/draft-{titled.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(titled)}\n\n"
            "The draft: project.md. Started by a call from Automation.\n"
        )

    def test_a_persons_later_message_is_named_under_a_call_that_names_nothing(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        """A definition chat started afresh once a Turn of the draft reached
        Pilot has no call: its environment was in the first brief's words
        alone (DB decision 77)."""
        run = _call_chat(session, briefs, called, service_user)
        run.conversation_id = "conversation-1"
        session.flush()

        brief = briefs.definition_chat(called, person, "Go on.", AT)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call.\n"
            "Attachments so far: none.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )


AGAIN = AT + timedelta(minutes=30)


"""When a person's message starts a call's draft's chat again."""


def _call_chat(
    db: DbSession,
    briefs: BriefService,
    called: Project,
    service_user: User,
    call: Call | None = None,
    words: str = BRIEF,
) -> models.Session:
    """The definition chat `call` left in its draft `called`, a call from
    Automation for ada by default: its Session, with no conversation, and its
    first Turn, the call's brief, the service user's."""
    run = open_chat(db, called, kind=ChatKind.DEFINITION, opened_at=AT)
    run.state_code = SessionState.FAILED
    db.add(
        Turn(
            session_id=run.id,
            seq=1,
            author_user_id=service_user.id,
            message=briefs.definition_chat(
                called,
                service_user,
                words,
                AT,
                Call("Automation", "ada") if call is None else call,
            ),
            words=words,
            started_at=AT,
            ended_at=AT,
            cause_code=TurnCause.PERSON,
        )
    )
    db.flush()
    return run


class TestACallsBriefAgain:
    """The brief of a call's draft's definition chat that a person's message
    starts while no Turn of the draft has reached Pilot (design 3 §5.3;
    F150.9; DB decision 77; P-286)."""

    @pytest.fixture
    def called(
        self, container: ServiceContainer, service_user: User, person: User
    ) -> Project:
        """A call's draft, for `person`."""
        return container.project_service().create_by_call(service_user, None, "ada")

    def test_it_names_the_call_and_carries_its_brief_before_the_persons_message(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        _call_chat(session, briefs, called, service_user)

        assert briefs.definition_chat(called, person, "Go on.", AGAIN) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{called.number} · 2026-10-26T10:00:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{BRIEF}\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    @pytest.mark.parametrize(
        ("call", "started"),
        [
            (Call("Automation", None), "Started by a call from Automation."),
            (Call(None, "ada"), "Started by a call, for ada."),
            (Call(None, None), "Started by a call."),
        ],
    )
    def test_what_the_call_did_not_name_stays_left_out(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
        call: Call,
        started: str,
    ) -> None:
        _call_chat(session, briefs, called, service_user, call)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert f"\nThe draft: project.md, empty. {started}\n" in brief
        assert brief.endswith(
            f"The message:\n{BRIEF}\n\nThe message, from ada (member):\nGo on."
        )

    def test_it_is_composed_from_the_draft_as_it_stands_at_the_restart(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
        project_session: models.Session,
    ) -> None:
        """The draft's line, its attachments and the stamp are the restart's,
        where the call's Turn holds them as they stood at the call."""
        _call_chat(session, briefs, called, service_user)
        document = session.scalars(
            select(Document).where(Document.project_id == called.id)
        ).one()
        container.document_service().publish(document, "# Sort the inbox\n\nOld.\n")
        _attached(session, called, project_session, "cards.md")

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.startswith(
            "/create\n\n"
            'Pilot\'s brief · the definition chat · project "Sort the inbox" ·'
            f" /work/Projects/draft-{called.number} · 2026-10-26T10:00:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md. Started by a call from Automation, for ada.\n"
            "Attachments so far: 1 file (timeline.json lists it).\n\n"
            "The message:\n"
        )

    def test_the_call_is_read_from_the_briefs_frame_and_never_from_its_words(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        words = "The draft: project.md. Started by a call from Elsewhere, for bea."
        _call_chat(session, briefs, called, service_user, words=words)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n\n"
            "The message:\n"
            f"{words}\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    def test_a_person_who_is_no_member_is_named_so(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        called: Project,
        service_user: User,
    ) -> None:
        _call_chat(session, briefs, called, service_user)
        bea = put_person(container, "bea", "Bea Example")

        brief = briefs.definition_chat(called, bea, "Go on.", AGAIN)

        assert brief.endswith(
            f"The message:\n{BRIEF}\n\nThe message, from bea (not a member):\nGo on."
        )

    def test_a_fresh_chat_after_archive_and_bring_back_carries_it_too(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        """No Turn of the draft reached Pilot in the chat Archive closed."""
        run = _call_chat(session, briefs, called, service_user)
        close_chat(session, run, AGAIN, CloseCause.ARCHIVED)
        open_chat(session, called, kind=ChatKind.DEFINITION, opened_at=AGAIN)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert "\nThe draft: project.md, empty. Started by a call from Automation," in (
            brief
        )
        assert brief.endswith(
            f"The message:\n{BRIEF}\n\nThe message, from ada (member):\nGo on."
        )

    def test_a_turn_that_reached_pilot_in_a_closed_chat_ends_it(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        run = _call_chat(session, briefs, called, service_user)
        run.conversation_id = "conversation-1"
        close_chat(session, run, AGAIN, CloseCause.ARCHIVED)
        open_chat(session, called, kind=ChatKind.DEFINITION, opened_at=AGAIN)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call.\n"
            "Attachments so far: none.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )


class TestUnattendedDefinitionChat:
    """An unattended draft's definition chat's brief says, in the draft's
    group, that the draft is created when the turn ends and that nobody will
    answer an ask in it, the first brief and every later one; an attended
    draft's says nothing of it (design 3 §5.3, under the unattended flag;
    F151.2; V10)."""

    @pytest.fixture
    def called(
        self, container: ServiceContainer, service_user: User, person: User
    ) -> Project:
        """An unattended call's draft, for `person`."""
        return container.project_service().create_by_call(
            service_user, None, "ada", unattended=True
        )

    def test_the_calls_brief_carries_the_line_in_the_drafts_group(
        self, briefs: BriefService, called: Project, service_user: User
    ) -> None:
        call = Call(environment="Automation", for_handle="ada")

        assert briefs.definition_chat(called, service_user, BRIEF, AT, call) == (
            "/create\n\n"
            "Pilot's brief · the definition chat ·"
            f" /work/Projects/draft-{called.number} · 2026-10-26T09:30:15Z\n"
            f"{_link(called)}\n\n"
            "The draft: project.md, empty. Started by a call from Automation,"
            " for ada.\n"
            "Attachments so far: none.\n"
            "Unattended: the draft is created when your turn ends, and nobody"
            " will answer an ask in it.\n\n"
            "The message:\n"
            f"{BRIEF}"
        )

    def test_a_restarts_brief_before_any_turn_reached_pilot_carries_it(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        _call_chat(session, briefs, called, service_user)

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "Attachments so far: none.\n"
            "Unattended: the draft is created when your turn ends, and nobody"
            " will answer an ask in it.\n\n"
            f"The message:\n{BRIEF}\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    def test_a_restarts_brief_once_a_turn_reached_pilot_carries_it(
        self,
        session: DbSession,
        briefs: BriefService,
        called: Project,
        service_user: User,
        person: User,
    ) -> None:
        run = _call_chat(session, briefs, called, service_user)
        run.conversation_id = "conversation-1"
        session.flush()

        brief = briefs.definition_chat(called, person, "Go on.", AGAIN)

        assert brief.endswith(
            "The draft: project.md, empty. Started by a call.\n"
            "Attachments so far: none.\n"
            "Unattended: the draft is created when your turn ends, and nobody"
            " will answer an ask in it.\n\n"
            "The message, from ada (member):\n"
            "Go on."
        )

    def test_a_draft_taken_over_is_briefed_as_an_attended_one(
        self,
        container: ServiceContainer,
        briefs: BriefService,
        called: Project,
        service_user: User,
    ) -> None:
        ada = AuthContext(
            subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
        )
        container.project_service().transition(
            ada, called.id, TransitionKind.UNATTENDED_OFF
        )
        call = Call(environment="Automation", for_handle="ada")

        brief = briefs.definition_chat(called, service_user, BRIEF, AT, call)

        assert "Unattended" not in brief
        assert "\nAttachments so far: none.\n\nThe message:\n" in brief


class TestCreateRefused:
    """The server's turn carrying Create's refusal to an unattended draft's
    definition chat (F151.2; DB 342; V11)."""

    def test_it_carries_the_refusal_in_creates_words_and_what_to_do(self) -> None:
        refusal = "Cannot create Camp site because the draft names no slug"

        assert create_refused(refusal) == (
            "The server tried to create the project at your turn's end, and"
            " Create was refused:\n"
            "Cannot create Camp site because the draft names no slug\n"
            "Mend the draft and end your turn: the server tries to create it"
            " again then."
        )
