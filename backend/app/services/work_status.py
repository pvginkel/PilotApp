"""A work item's status, live on every browser (F80.2's work status).

Every writer of a work Session's state, its current line, its `started_at`,
its `error` or its work item's steps calls `work_moved` in its transaction. Once that commits the bus
carries `WorkMoved`, which the browsers hear as the item's work status alone,
read again with nothing else of the project's screens: sized for the relay,
which moves the line on most records it writes. A move of the state, which
moves the project's tab and head too, a badge's count among them, carries
`ProjectChanged` with it. A Chat's Session has no work item, but its state's
move is the project's too: the project's status reads every `running`
Session (DB 228). A work item's row in `timeline.json` carries its Session's
state (F74.1), so a writer that moves it moves that file's hash too, after the
write (`ViewService.run_moved`).
"""

from app.engine.bus import EngineBus, ProjectChanged, WorkMoved
from app.models import Session as AgentSession

_WORK_KINDS = ("work", "job")
"""The Session Kinds a Work has (`ck_work_session_kind`); a Chat's Session has
no work item."""


def work_moved(bus: EngineBus, session: AgentSession, *, state: bool = False) -> None:
    """Tell the browsers, once the transaction commits, that what the
    Session's work item shows on its line moved, a Chat's Session having
    none; with `state`, that its state moved. Equal events of one transaction
    go out once."""
    if session.kind_code in _WORK_KINDS:
        bus.emit(WorkMoved(session.project_id, session.id))
    if state:
        bus.emit(ProjectChanged(session.project_id))
