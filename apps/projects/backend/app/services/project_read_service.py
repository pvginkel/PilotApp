"""One project, as Pilot's other apps and the tools read it: the project by
itself (`ProjectService.one`), and every open work item of it as it stands now
(`WorkNowService`), whatever its state: one that waits for its turn or runs,
one that was stopped or failed, and one that Pilot carries on by itself."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Item, Work
from app.services.project_service import OneProject, ProjectService
from app.services.work_now import WorkNow, WorkNowService
from app.services.working_on_reading import Reading


@dataclass(frozen=True)
class ReadProject:
    one: OneProject
    work: tuple[WorkNow, ...]
    """Its open work items, in timeline order."""


class ProjectReadService:
    def __init__(
        self,
        db: Session,
        project_service: ProjectService,
        work_now_service: WorkNowService,
    ) -> None:
        self.db = db
        self.project_service = project_service
        self.work_now_service = work_now_service

    def at(self, address: str) -> ReadProject:
        """The project at `address` (`ProjectService.at_address`), the same
        whoever asks.

        Raises:
            RecordNotFoundException: no project is at the address.
        """
        project = self.project_service.at_address(address)
        reading = Reading(self.db)
        open_work = self.db.scalars(
            select(Work.id)
            .join(Item, Item.id == Work.id)
            .where(Item.project_id == project.id, Item.done_at.is_(None))
        ).all()
        return ReadProject(
            self.project_service.one(project, reading),
            tuple(self.work_now_service.of(open_work, reading).values()),
        )
