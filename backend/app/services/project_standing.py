"""What changes a project's standing: its transitions (F4.1, F5, F6, F128,
F141.2), Finish and Archive in one act, Archive on the archive question, and
its membership (F127) (`ProjectService`)."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select

from app.engine.bus import ManifestChanged, ProjectChanged
from app.engine.documents import ARCHIVE, ARCHIVE_BLOCK, KEEP
from app.exceptions import InvalidOperationException, RecordNotFoundException
from app.models import Document, Item, Project, ProjectMember, User
from app.models import Session as AgentSession
from app.models.reference import CloseCause, ProjectState, SessionState, TransitionKind
from app.services.auth_service import AuthContext
from app.services.handing import hand_over, sides
from app.services.project_draft import (
    ADOPTED_REFUSAL,
    ARCHIVED_REFUSAL,
    DraftLayer,
    _operation,
    _refusal,
    project_name,
)
from app.utils.after_commit import after_commit

_CLOSES = {
    TransitionKind.FINISHED: CloseCause.FINISHED,
    TransitionKind.REOPENED: CloseCause.REOPENED,
    TransitionKind.ARCHIVED: CloseCause.ARCHIVED,
}
"""The transitions that close the project's open chat and its open
conversations, with their causes: a chat's box is fixed at its create (DB
decision 57), a conversation's as a chat's (DB 334), and neither is open
while its project is archived (DB decision 60)."""

_STOPS = (TransitionKind.FINISHED, TransitionKind.ARCHIVED, TransitionKind.REOPENED)
"""The transitions that stop the project's running, starting and held
Sessions: in a finished project its read-only chat and conversations alone
run (F5.5; DB 334)."""

_QUESTION_CLOSES = {TransitionKind.ARCHIVED: ARCHIVE, TransitionKind.REOPENED: KEEP}
"""The transitions that close the project's open archive question, with the
answer each gives it (DB 265)."""


class StandingLayer(DraftLayer):
    """Changes a project's standing and its membership."""

    def transition(
        self,
        auth: AuthContext,
        project_id: uuid.UUID,
        kind: TransitionKind,
        *,
        autopilot_yes: bool = False,
    ) -> None:
        """The caller's transition of `kind`, now, the project's caches
        refreshed with it (`design/database/physical-appendix.md`, Derived
        caches). `opened` is Create project (`_create`).
        `autopilot_on` with `autopilot_yes`, the switch's dialog's Yes, then
        answers the open confirmations the switch would have taken, as the
        caller's Yes through `autopilot` (F4.2; DB decisions 7, 58).
        Finish is followed at its instant by `autopilot_off` while auto pilot
        is on and by `resumed` while the project is paused (DB 171), stops
        every session of the project that runs, starts or is held, closes the
        open items unanswered (F5.1), and then puts the archive question, the
        finished project's one open item (F5.6; DB 263). Archive closes an
        open archive question as its Archive and Reopen as its Keep, by the
        caller (DB 265).
        Archive stops them too (F128.1), and nothing of either starts after
        it. Finish, Reopen and Archive close the project's open chat,
        `finished`, `reopened` and `archived`, after its sessions are stopped,
        so that the next message starts a chat under the project's new state
        (F5.5; DB decisions 57, 60): Bring back starts none. A finished
        project's auto pilot is off and it is not paused, so Reopen leaves
        both so (F6). Archive keeps the pause, and Bring back returns it
        (F141.2). A pause and a resume move the reason on the project's held
        work items' lines; once either commits the halt files are swept
        (F141.3), and once a resume commits the gate opens for its held
        starts (F141.5). Archive and Bring back raise the `manifest`
        event once committed: the project's folder leaves the store's tree or
        comes back to it (F128.4). The take-over, `unattended_off`, switches
        the unattended flag off and changes nothing else (F151.1); the
        caller's Create, Finish or Reopen of an unattended project writes one
        with it (`_taken_over`).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the caller has not chosen a handle, or
                the project's standing does not allow `kind` (DB 170), or
                Create project's draft does not (F48.1), or the Yes's close
                of an item of Pilot's own finds no controller or no store
                environment configured to place its job on.
        """
        project = self._locked(project_id, exclusive=autopilot_yes)
        person = self.people_service.require_person(auth, _operation(project, kind))
        self._transition(project, person, kind, autopilot_yes=autopilot_yes)

    def transition_as(
        self, user: User, project_id: uuid.UUID, kind: TransitionKind
    ) -> None:
        """`user`'s transition of `kind`, as `transition` makes the caller's:
        Pilot's Finish through `finish` (F5.4).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project's standing does not allow
                `kind` (DB 170).
        """
        self._transition(self._locked(project_id), user, kind)

    def finish_and_archive(
        self, finisher: User, archiver: User, project_id: uuid.UUID
    ) -> None:
        """Finish and archive in one act, Pilot's `finish` with `archive`
        (F5.4): `finisher`'s Finish as `transition_as` makes it, but for the
        archive question, which is not placed, followed at the same instant
        by `archiver`'s Archive, with every effect of the menu's Archive
        (F128.1). The transitions' ids keep their order (`_write`).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the project's standing does not allow
                Finish (DB 170), and then nothing is archived.
        """
        project = self._locked(project_id)
        at = datetime.now(UTC)
        self._transition(
            project, finisher, TransitionKind.FINISHED, at=at, asks_archive=False
        )
        self._transition(project, archiver, TransitionKind.ARCHIVED, at=at)

    def archive_by_its_question(
        self, person: User, question: Item, local_id: str, note: str | None
    ) -> None:
        """Archive on the archive question (F5.6; DB 265): the question
        answered Archive by `person`, with `note`, and the project archived by
        them in the same act, with every effect of the menu's Archive
        (F128.1), under the project's row as every change of its standing.
        Archive on a question `person` answered Archive already, with the
        same `note`, is taken as done and changes nothing.

        Raises:
            RecordNotFoundException: the question has no block `local_id`.
            InvalidOperationException: the question is done otherwise, or the
                project's standing does not allow Archive (DB 170).
        """
        project = self._locked(question.project_id)
        operation = f"answer block {local_id} of item {question.id}"
        if local_id != ARCHIVE_BLOCK:
            raise RecordNotFoundException("Block", f"{question.id}/{local_id}")
        self.db.refresh(question)
        if question.done_at is not None:
            document = self.db.get_one(Document, question.id, populate_existing=True)
            if self.record_service.answered_so(
                document, local_id, person, ARCHIVE, note=note
            ):
                return
            raise InvalidOperationException(operation, "the item is done")
        self.record_service.close_archive_question(project, person, ARCHIVE, note=note)
        self._transition(project, person, TransitionKind.ARCHIVED)

    def _transition(
        self,
        project: Project,
        person: User,
        kind: TransitionKind,
        *,
        autopilot_yes: bool = False,
        at: datetime | None = None,
        asks_archive: bool = True,
    ) -> None:
        """`person`'s transition of `kind` under the project's row, at `at`,
        now where none is given; a Finish puts the archive question unless
        `asks_archive` is off (`finish_and_archive`). A Block that the stops
        of a Finish, an Archive or a Reopen leave to a person is handed at
        `at` (`hand_over`); one of an Item the Finish closes is not."""
        if kind is TransitionKind.OPENED:
            self._create(project, person)
            return
        refusal = _refusal(project, kind)
        if refusal is not None:
            raise InvalidOperationException(_operation(project, kind), refusal)
        if at is None:
            at = datetime.now(UTC)
        paused = project.paused
        if kind in _QUESTION_CLOSES:
            # Before the archived flag, which refuses every close (D012).
            self.record_service.close_archive_question(
                project, person, _QUESTION_CLOSES[kind]
            )
        self._write(project, person, at, kind)
        handing = None
        # Before the closes, which lock the Items after their Sessions.
        if kind in _STOPS:
            handing = sides(self.db, project.id)
            self.session_start_service.stop_project(self.db, project, person, at)
        if kind in _CLOSES:
            self.chat_close_service.close_open(self.db, project, _CLOSES[kind], at)
            self.chat_close_service.close_conversations(
                self.db, project, _CLOSES[kind], at
            )
        if kind is TransitionKind.FINISHED:
            if project.autopilot:
                self._write(project, person, at, TransitionKind.AUTOPILOT_OFF)
            if project.paused:
                self._write(project, person, at, TransitionKind.RESUMED)
            self.record_service.close_unanswered(project, person, at)
            if asks_archive:
                self.document_service.bear_archive_question(project)
        if kind in (TransitionKind.FINISHED, TransitionKind.REOPENED):
            self._taken_over(project, person, at)
        if handing is not None:
            hand_over(self.db, handing, at)
        if kind is TransitionKind.AUTOPILOT_ON and autopilot_yes:
            self.record_service.autopilot_yes(project, person)
        if project.paused != paused:
            self._pause_moved(project)
        if kind is TransitionKind.BROUGHT_BACK:
            # Its Sessions owed their nudge may be held again (`at_rest`).
            after_commit(self.session_start_service.release_held)
        if kind in (
            TransitionKind.PAUSED,
            TransitionKind.RESUMED,
            TransitionKind.UNATTENDED_OFF,
        ):
            # Neither the pause nor the flag is in the store's tree: its
            # timeline is unmoved.
            self.engine_bus.emit(ProjectChanged(project.id))
        else:
            self.view_service.timeline_moved(project)
        if kind in (TransitionKind.ARCHIVED, TransitionKind.BROUGHT_BACK):
            self.engine_bus.emit(ManifestChanged())

    def join(self, auth: AuthContext, project_id: uuid.UUID) -> None:
        """The caller's new membership of the project, a rejoin a new row
        (F127).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the caller has not chosen a handle, is
                a member, or the project is archived, an adopted one always
                (DB 584).
        """
        project = self._locked(project_id)
        operation = f"join {project_name(project)}"
        person = self.people_service.require_person(auth, operation)
        if project.archived:
            raise InvalidOperationException(operation, _archived_refusal(project))
        if self._membership(project, person) is not None:
            raise InvalidOperationException(operation, "you are a member already")
        self.db.add(
            ProjectMember(
                project_id=project.id, user_id=person.id, joined_at=datetime.now(UTC)
            )
        )
        self.db.flush()
        self.engine_bus.emit(ProjectChanged(project.id))

    def leave(self, auth: AuthContext, project_id: uuid.UUID) -> None:
        """The caller's membership of the project closed (F127).

        Raises:
            RecordNotFoundException: no project has the id.
            InvalidOperationException: the caller has not chosen a handle, is
                no member, or the project is archived.
        """
        project = self._locked(project_id)
        operation = f"leave {project_name(project)}"
        person = self.people_service.require_person(auth, operation)
        if project.archived:
            raise InvalidOperationException(operation, _archived_refusal(project))
        membership = self._membership(project, person)
        if membership is None:
            raise InvalidOperationException(operation, "you are no member")
        membership.left_at = datetime.now(UTC)
        self.db.flush()
        self.engine_bus.emit(ProjectChanged(project.id))

    def _pause_moved(self, project: Project) -> None:
        """The project paused or resumed: the reasons of its held work items
        and of those whose nudge is owed moved (`held_reason`); once the
        transaction commits, the halt file written where its work items run
        or deleted where nothing holds it any more (F141.3), the gate asked
        again, which on a resume lets its held starts go on (F141.5) and
        either way turns their Holds to the reason it then reads (DB 362),
        and on a resume the nudges owed sent (DB 232)."""
        for session in self.db.scalars(
            select(AgentSession).where(
                AgentSession.project_id == project.id,
                or_(
                    AgentSession.state_code == SessionState.HELD,
                    AgentSession.nudge_owed_at.is_not(None),
                ),
            )
        ):
            self.session_uses.of(session).moved(self.db, session)
        after_commit(self.halt_file_service.request)
        after_commit(self.session_start_service.release_held)
        if not project.paused:
            after_commit(self.session_start_service.send_nudges)

    def _membership(self, project: Project, person: User) -> ProjectMember | None:
        return self.db.scalars(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == person.id,
                ProjectMember.left_at.is_(None),
            )
        ).one_or_none()


def _archived_refusal(project: Project) -> str:
    """Why an archived project takes no change of its members."""
    if project.state_code is ProjectState.ADOPTED:
        return ADOPTED_REFUSAL
    return ARCHIVED_REFUSAL
