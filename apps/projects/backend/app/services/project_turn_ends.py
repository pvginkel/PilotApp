"""What the project's uses share at a turn's end (design 7 decisions 2 and 4):
the engine's turn end, which lets go of the documents a Session was writing
(design 1 §7); a brain session's follow-up turn while a save of its own is
still held (F79; design 3 §5.1); and a work item's or a job's run failed by a
turn ended in error, its nudge owed where its stream shows the quota wall
(the ruling on the wall), or by the turn its environment's restart left it
that came back empty (F71).
"""

import logging
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.models import Session as AgentSession
from app.models.reference import RecordKind, SessionState, TurnCause
from app.services.brief_service import is_follow_up, is_restarted
from app.services.holds import turn_rest
from app.services.quota_wall import turn_shows_wall
from app.services.session_record_service import read_records
from app.services.session_use import ServerTurn, SessionUse, TurnEnd

if TYPE_CHECKING:
    from app.services.container import ServiceContainer

logger = logging.getLogger(__name__)

RESTART_EMPTY = (
    "The turn after the environment's restart ended with no text and no tool call"
)
"""The error of the turn a run's environment's restart left it that came back
empty."""

_PAGE = 64


def let_go(container: "ServiceContainer", session: AgentSession) -> tuple[str, ...]:
    """The engine's turn end (`DocumentService.turn_ended`): the documents the
    Session was writing let go, and the paths of those whose latest save is
    still held."""
    return tuple(container.document_service().turn_ended(session))


def follows_up(end: TurnEnd) -> bool:
    """Whether a brain session's turn's `end`, with a save of its own still
    held, gets the follow-up turn once it leaves the Session `idle`: the turn
    is no follow-up itself (one per turn, D065)."""
    return bool(end.held) and not is_follow_up(end.turn)


def follow_up(
    container: "ServiceContainer", session: AgentSession, end: TurnEnd
) -> ServerTurn | None:
    """The server's follow-up turn, naming each save of `end.held`
    (`BriefService.follow_up`), where the turn `follows_up`; None
    otherwise."""
    if not follows_up(end):
        return None
    logger.info(
        "Session %s gets the follow-up turn: %s held", session.id, ", ".join(end.held)
    )
    return ServerTurn(
        container.brief_service().follow_up(end.held), TurnCause.FOLLOW_UP
    )


def ended_at_wall(
    container: "ServiceContainer",
    db: Session,
    session: AgentSession,
    use: SessionUse,
    end: TurnEnd,
) -> bool:
    """A run's turn's `end` in error: the Session `failed`; and whether its
    stream shows the quota wall (`quota_wall`), which owes its nudge from the
    turn's end, held from then by what withholds it (`turn_rest`): the run is
    not at its end, a reading deciding the wall."""
    session.state_code = SessionState.FAILED
    if not turn_shows_wall(db, session.id, end.turn.id):
        return False
    session.nudge_owed_at = end.at
    turn_rest(db, session, container.usage_halts(), use, end.at)
    logger.info(
        "Session %s ended its turn at the quota wall, its nudge owed "
        "once a reading confirms it",
        session.id,
    )
    return True


def came_back_empty(db: Session, session: AgentSession, end: TurnEnd) -> bool:
    """Whether the turn of `end`, the one the run's environment's restart left
    it (`is_restarted`), ended with no text, in its result or in its recorded
    stream, and no tool call there; if so, the Session `failed`, the Turn's
    error saying so."""
    if not is_restarted(end.turn) or (end.result or "").strip():
        return False
    after = 0
    while True:
        page = read_records(
            db,
            session.id,
            after=after,
            turn_id=end.turn.id,
            kind=RecordKind.CLAUDE,
            payload_type="assistant",
            limit=_PAGE,
        )
        if any(_says_or_calls(stored.record.payload) for stored in page):
            return False
        if len(page) < _PAGE:
            break
        after = page[-1].record.seq
    session.state_code = SessionState.FAILED
    end.turn.error = RESTART_EMPTY
    logger.info("Session %s came back empty from its restart: it fails", session.id)
    return True


def _says_or_calls(line: dict[str, Any]) -> bool:
    """Whether an `assistant` line holds text or a tool call."""
    message = line.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return isinstance(content, list) and any(
        isinstance(block, dict)
        and (
            block.get("type") == "tool_use"
            or (
                block.get("type") == "text"
                and isinstance(block.get("text"), str)
                and bool(block["text"].strip())
            )
        )
        for block in content
    )
