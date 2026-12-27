"""`pilot-store`'s first layer: the Session a bearer names, admitted while its
turn runs, and what of its project every tool reads, the Project's row locked
first (`PilotStoreService`)."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.attachments import AttachService
from app.engine.documents import DocumentService
from app.engine.ingest import IngestService
from app.engine.record import RecordService
from app.engine.views import ViewService
from app.exceptions import AuthorizationException, RecordNotFoundException
from app.models import Chat, Document, Item, Project, Turn, User
from app.models import Session as AgentSession
from app.models.reference import ChatKind, ProjectState, Surface, UserKind
from app.services.brief_service import BriefService
from app.services.controller_client import ControllerClient
from app.services.effect_service import EffectService
from app.services.environment_service import EnvironmentService
from app.services.pilot_server import bearer_session, no_turn, turn_running
from app.services.project_service import ProjectService
from app.services.project_uses import project_id_of
from app.services.session_start_service import SessionStartService
from app.services.session_use import SessionUses
from app.services.wait_service import WaitService

JOB = "job"
"""The Session Kind of the server's jobs, the pre-ruling pass among them."""


@dataclass(frozen=True)
class Brain:
    """The Session a bearer names (F84), a chat's or a job's, and its
    project."""

    session_id: uuid.UUID
    project_id: uuid.UUID
    kind_code: str


class BrainLayer:
    """Admits a brain's call, and reads what its tools act on."""

    def __init__(
        self,
        db: Session,
        record_service: RecordService,
        document_service: DocumentService,
        view_service: ViewService,
        project_service: ProjectService,
        session_start_service: SessionStartService,
        effect_service: EffectService,
        ingest_service: IngestService,
        attach_service: AttachService,
        brief_service: BriefService,
        environment_service: EnvironmentService,
        wait_service: WaitService,
        controller_client: Callable[[], ControllerClient],
        session_uses: SessionUses,
    ) -> None:
        self.db = db
        self.record_service = record_service
        self.document_service = document_service
        self.view_service = view_service
        self.project_service = project_service
        self.session_start_service = session_start_service
        self.effect_service = effect_service
        self.ingest_service = ingest_service
        self.attach_service = attach_service
        self.brief_service = brief_service
        self.environment_service = environment_service
        self.wait_service = wait_service
        self.controller_client = controller_client
        self.session_uses = session_uses

    def admit(self, authorization: str | None) -> Brain:
        """The chat's or the job's Session whose bearer `authorization`
        carries, while its turn runs: a call made before the send of its turn
        commits is read once it has (`turn_running`).

        Raises:
            AuthenticationException: no bearer, or one no Session has.
            AuthorizationException: the bearer's Session is a work item's,
                whose surface is `pilot-work`, or has no turn running.
        """
        session, surface = bearer_session(self.db, authorization, Surface.STORE)
        if surface is not Surface.STORE:
            raise AuthorizationException(
                f"Cannot call pilot-store because session {session.id} is a"
                f" {session.kind_code} session, not a chat's or a job's"
            )
        if not turn_running(self.db, session, self.session_uses.of(session)):
            raise AuthorizationException(no_turn(Surface.STORE, session.id))
        return Brain(session.id, project_id_of(session), session.kind_code)

    def _project(self, brain: Brain) -> Project:
        """The brain's project, its row locked until the transaction ends,
        then its Session's, before any Document's: a store save of the
        brain's takes its Session's row before its Document's
        (`IngestService`)."""
        project = self.db.scalars(
            select(Project)
            .where(Project.id == brain.project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        self.db.execute(
            select(AgentSession.id)
            .where(AgentSession.id == brain.session_id)
            .with_for_update()
        )
        return project

    def _in_definition_chat(self, brain: Brain) -> bool:
        """Whether the brain is its draft's definition chat, the one session
        that answers the draft's asks and attaches on nothing (F47.4,
        F36.6)."""
        return (
            self.db.scalar(
                select(Chat.id)
                .join(Project, Project.id == Chat.project_id)
                .where(
                    Chat.id == brain.session_id,
                    Chat.kind_code == ChatKind.DEFINITION,
                    Project.state_code == ProjectState.DRAFT,
                )
            )
            is not None
        )

    def _item(self, brain: Brain, item_id: uuid.UUID) -> Item:
        item = self.db.get(Item, item_id)
        if item is None or item.project_id != brain.project_id:
            raise RecordNotFoundException("Item", str(item_id))
        return item

    def _person(self, handle: str) -> User:
        person = self.db.scalars(
            select(User).where(User.handle == handle, User.kind_code == UserKind.PERSON)
        ).one_or_none()
        if person is None:
            raise RecordNotFoundException("Person", handle)
        return person

    def _pilot(self) -> User:
        return self.db.scalars(
            select(User).where(User.kind_code == UserKind.AGENT)
        ).one()

    def _title(self, item: Item) -> str:
        """The item as its effect line names it: its title, else a registered
        document's file name, which its line shows (F35)."""
        if item.title is not None:
            return item.title
        document = self.db.get_one(Document, item.id)
        # Every item but a registered document is born titled (DB decision 50).
        assert document.source_path is not None
        return PurePosixPath(document.source_path).name

    def _turn_in_flight(self, brain: Brain) -> int:
        """The brain's Turn in flight; the gate's refusal once it has ended."""
        turn_id = self.db.scalar(
            select(Turn.id)
            .where(Turn.session_id == brain.session_id, Turn.ended_at.is_(None))
            .order_by(Turn.seq.desc())
            .limit(1)
        )
        if turn_id is None:
            raise AuthorizationException(no_turn(Surface.STORE, brain.session_id))
        return turn_id
