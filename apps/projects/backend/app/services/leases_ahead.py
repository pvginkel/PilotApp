"""The lease for a chat's message that is on its way, which stands ahead of its turn.

A message to an open run goes to KubeCoder before a row says that Claude is answering, so
the record has the chat at rest until the send commits. Its registration is made for the
message (`mark`) and says that it is ahead, `ahead_since`: a step keeps it for that, whatever
the record says (`lease_registrations.NEEDS`). The message goes once Agents has the lease.

**A mark comes off only under the chat's row** (`lock_chat`), which a send holds from before
KubeCoder's call to its commit. So from the send's look at it (`stands_ahead`) to that
commit nobody takes it off, and no list goes out without the lease. Who takes it off:

- the send, in the commit that says that Claude is answering, or that the message failed;
- whoever refuses the message;
- a step that looks for one that is left over (`take_left_off`), since an app can end on the
  way. It passes over a chat whose row is locked. That lock ends with the process that held
  it, so nothing goes by how long a mark has stood, or by whose it was.

A send that finds its registration without its mark, or gone, before it has called KubeCoder
begins again: it was between Agents' answer and its lock as somebody took the mark off.
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session

from app.agents.calls import LeaseStrength
from app.models import LeaseRegistration, StandaloneChat, StandaloneChatRun
from app.models import Session as AgentSession

logger = logging.getLogger(__name__)


def mark(db: Session, chat_id: uuid.UUID, at: datetime) -> None:
    """Have a registration for the chat, on the environment of its open run, that stands
    ahead of a message since `at`; one that does already is left as it is, and a chat with
    no open run gets none. For the step alone, within its turn."""
    run = db.execute(
        select(StandaloneChat.title, AgentSession.environment_id)
        .join(
            StandaloneChatRun, StandaloneChatRun.standalone_chat_id == StandaloneChat.id
        )
        .join(AgentSession, AgentSession.id == StandaloneChatRun.id)
        .where(StandaloneChat.id == chat_id, StandaloneChatRun.closed_at.is_(None))
    ).one_or_none()
    if run is None:
        return
    row = db.scalars(
        select(LeaseRegistration)
        .where(LeaseRegistration.standalone_chat_id == chat_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        row = LeaseRegistration(id=uuid.uuid4(), standalone_chat_id=chat_id, since=at)
        db.add(row)
    row.environment_id = run.environment_id
    row.reason = run.title
    row.strength = LeaseStrength.KEPT_RUNNING
    if row.ahead_since is None:
        row.ahead_since = at
    db.flush()


def stands_ahead(db: Session, registration_id: uuid.UUID) -> bool:
    """Whether the registration is still there and still ahead of its message, for whoever
    has its chat's row locked."""
    return bool(
        db.scalar(
            select(
                exists().where(
                    LeaseRegistration.id == registration_id,
                    LeaseRegistration.ahead_since.is_not(None),
                )
            )
        )
    )


def take_off(db: Session, chat_id: uuid.UUID) -> bool:
    """Take the mark off the chat's registration, for whoever has the chat's row locked, and
    say whether there was one. What the record says then decides whether it stays."""
    taken = db.scalar(
        update(LeaseRegistration)
        .where(
            LeaseRegistration.standalone_chat_id == chat_id,
            LeaseRegistration.ahead_since.is_not(None),
        )
        .values(ahead_since=None)
        .returning(LeaseRegistration.id)
        .execution_options(synchronize_session=False)
    )
    return taken is not None


def take_left_off(db: Session) -> None:
    """Take off each mark whose chat nobody has locked, and lock that chat until the
    transaction ends. For the step alone, before it reads what needs a lease."""
    for chat_id in db.scalars(
        select(StandaloneChat.id)
        .join(
            LeaseRegistration, LeaseRegistration.standalone_chat_id == StandaloneChat.id
        )
        .where(LeaseRegistration.ahead_since.is_not(None))
        .order_by(StandaloneChat.id)
        .with_for_update(of=StandaloneChat, key_share=True, skip_locked=True)
    ).all():
        if take_off(db, chat_id):
            logger.info(
                "The lease for a message to chat %s was left over: no message is on"
                " its way",
                chat_id,
            )
