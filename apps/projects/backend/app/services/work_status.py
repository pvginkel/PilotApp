"""A work item's status, live on every browser (F80.2's work status).

Every writer of a work item's or a job's Session's state, its current line,
its `started_at`, its `error` or its work item's steps tells the browsers in
its transaction, through the Session's use (`SessionUse.moved`), which for
those two is `work_moved`. Once that commits the bus carries `WorkMoved`,
which the browsers hear as the item's work status alone, read again with
nothing else of the project's screens: sized for the relay, which moves the
line on most records it writes. A move of the state, which moves the
project's tab and head too, a badge's count among them, carries
`ProjectChanged` with it. A work item's row in `timeline.json` carries its
Session's state (F74.1), so a writer that moves it moves that file's hash
too, after the write (`SessionUse.run_moved`).
"""

from app.engine.bus import EngineBus, ProjectChanged, WorkMoved
from app.models import Session as AgentSession
from app.services.project_uses import project_id_of


def work_moved(bus: EngineBus, session: AgentSession, *, state: bool = False) -> None:
    """Tell the browsers, once the transaction commits, that what the work
    item's or the job's Session shows on its line moved; with `state`, that
    its state moved. Equal events of one transaction go out once."""
    project_id = project_id_of(session)
    bus.emit(WorkMoved(project_id, session.id))
    if state:
        bus.emit(ProjectChanged(project_id))
