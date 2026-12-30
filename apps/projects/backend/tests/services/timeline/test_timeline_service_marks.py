"""What a project's items' timeline entries say that their rows of `timeline.json` do not: each one's link, its fold, whether it awaits its read and what Pilot's own work does on it (F12.3, F85.1, F13.7; DB 296), which the index of its items carries beside its rows (F150.8)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session as DbSession

from app.models import Document, Item, Project, User
from app.models.reference import SessionState
from app.schemas.timeline_parts import PilotsWorkSchema, WorkLinkSchema
from app.services.container import ServiceContainer
from app.services.timeline_service import ItemMarks
from tests.services.timeline.support import _SURVEY, _items
from tests.support.working_on import Camp

_LAKE = "# The lake\n\nIt froze over.\n"


@pytest.fixture
def camp(container: ServiceContainer, session: DbSession, person: User) -> Camp:
    return Camp(container, session)


def _link(camp: Camp, path: str) -> str:
    """The link of the item at `path` of the project's folder."""
    return f"http://localhost:3500/projects/{camp.project.slug}/{path}"


def _as_entries(marks: dict[int, ItemMarks]) -> dict[int, tuple[object, ...]]:
    return {
        seq: (
            each.link,
            each.folded,
            each.awaiting_read,
            None
            if each.pilots_work is None
            else each.pilots_work.model_dump(mode="json"),
        )
        for seq, each in marks.items()
    }


def _entries(camp: Camp) -> dict[int, tuple[object, ...]]:
    return {
        entry["seq"]: (
            entry["link"],
            entry["folded"],
            entry["awaiting_read"],
            entry["pilots_work"],
        )
        for entry in _items(camp.container, camp.project)
    }


class TestTimelineServiceMarks:
    def test_each_item_reads_its_link_fold_read_and_pilots_work_as_its_entry_does(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        survey = camp.registered(run, read=False)
        lake = camp.own("notice", "The lake", _LAKE)
        camp.container.record_service().fold(camp.project, lake, True)

        marks = camp.container.timeline_service().marks(camp.project.id)

        assert marks[lake.seq] == ItemMarks(
            link=_link(camp, f"items/{lake.seq}-the-lake"),
            folded=True,
            awaiting_read=False,
            pilots_work=None,
        )
        assert marks[survey.seq] == ItemMarks(
            link=_link(camp, f"inbox/{survey.seq}-1"),
            folded=False,
            awaiting_read=True,
            pilots_work=PilotsWorkSchema(
                doing="awaiting_run",
                work=WorkLinkSchema(id=run.id, title="Building the camp"),
                pulse=False,
                asked_in=None,
            ),
        )
        assert marks[camp.line(run).seq] == ItemMarks(
            link=_link(camp, f"items/{camp.line(run).seq}-building-the-camp"),
            folded=False,
            awaiting_read=False,
            pilots_work=None,
        )
        assert _as_entries(marks) == _entries(camp)

    def test_a_read_documents_pass_is_pilots_work_on_it_as_on_its_entry(
        self, camp: Camp, session: DbSession
    ) -> None:
        run = camp.worker()
        survey = camp.registered(run, read=False)
        camp.container.document_service().publish_read(
            session.get_one(Document, survey.id), _SURVEY, run.id
        )
        camp.ended(run)
        job = camp.job_after(run, SessionState.HELD)

        marks = camp.container.timeline_service().marks(camp.project.id)

        assert marks[survey.seq] == ItemMarks(
            link=_link(camp, f"inbox/{survey.seq}-1"),
            folded=False,
            awaiting_read=False,
            pilots_work=PilotsWorkSchema(
                doing="pre_ruling",
                work=WorkLinkSchema(id=job.id, title="Pre-ruling"),
                pulse=True,
                asked_in=None,
            ),
        )
        assert _as_entries(marks) == _entries(camp)

    def test_a_done_item_reads_unfolded_not_awaiting_and_with_no_pilots_work(
        self, camp: Camp, session: DbSession
    ) -> None:
        run = camp.worker()
        survey = camp.registered(run, read=False)
        lake = camp.own("notice", "The lake", _LAKE)
        camp.container.record_service().fold(camp.project, lake, True)
        for item in (lake, survey):
            done = session.get_one(Item, item.id)
            done.done_at = datetime.now(UTC)
            done.done_cause_code = "finished"
        session.flush()

        marks = camp.container.timeline_service().marks(camp.project.id)

        assert [marks[lake.seq], marks[survey.seq]] == [
            ItemMarks(
                link=_link(camp, path),
                folded=False,
                awaiting_read=False,
                pilots_work=None,
            )
            for path in (f"items/{lake.seq}-the-lake", f"inbox/{survey.seq}-1")
        ]
        assert _as_entries(marks) == _entries(camp)

    def test_another_projects_items_are_not_marked(
        self, container: ServiceContainer, session: DbSession, camp: Camp
    ) -> None:
        camp.worker()
        other = Project(created_by_user_id=camp.project.created_by_user_id)
        session.add(other)
        session.flush()

        assert container.timeline_service().marks(other.id) == {}
