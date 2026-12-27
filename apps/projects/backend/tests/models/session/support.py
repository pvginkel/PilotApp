"""The helpers the session model's tests share."""

from datetime import UTC, datetime

from app.models import Block, Document, Environment, Project, Session, Turn
from app.models.reference import BlockKind, SessionState, TurnCause

SENT_AT = datetime(2026, 10, 19, 9, 30, tzinfo=UTC)


def _session(
    project: Project, environment: Environment, **overrides: object
) -> Session:
    values: dict[str, object] = {
        "project_id": project.id,
        "environment_id": environment.id,
        "kind_code": "work",
        "cwd": "/work/Example",
        "token_hash": "0" * 64,
        "state_code": SessionState.STARTING,
    }
    values.update(overrides)
    return Session(**values)


def _turn(run: Session, **overrides: object) -> Turn:
    """A Turn of `run`: a person's where it is given an author, else the
    server's brief."""
    values: dict[str, object] = {
        "session_id": run.id,
        "seq": 1,
        "message": "Fix the client for v4.",
        "started_at": SENT_AT,
        "cause_code": (
            TurnCause.BRIEF
            if overrides.get("author_user_id") is None
            else TurnCause.PERSON
        ),
    }
    values.update(overrides)
    return Turn(**values)


def _block(document: Document) -> Block:
    return Block(
        document_id=document.id,
        local_id="D1",
        position=1,
        kind_code=BlockKind.DECISION,
    )
