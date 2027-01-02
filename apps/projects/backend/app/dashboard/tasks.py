"""The two counts as tasks (F154.6), on the app's task form: started by a
route that answers at once, their events going on Core's channel of the id
their page asked with, each answering when it is done, every statement under
the engine's timeout.

- **By's counts**: each statement's counts of the attributes as a
  progress update as it ends, its `data` that statement's counts alone,
  which the reader merges, then all of them as its result.
- **The quick filters' counts and amounts**: all of them as its result.

Each runs on a session of its own thread, `BaseSessionTask`'s, and stops
once cancelled, through `/api/projects/ui/tasks`, its running statement with it
(F154.11).
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.dashboard.address import View
from app.dashboard.counts import Count
from app.exceptions import ReadStoppedException
from app.schemas.dashboard import (
    AttributeCountSchema,
    AttributeCountsSchema,
    QuickFilterCountSchema,
    QuickFilterCountsSchema,
)
from app.services.base_task import BaseSessionTask, ProgressHandle


def _counts(counts: tuple[Count, ...]) -> AttributeCountsSchema:
    return AttributeCountsSchema(
        counts=[
            AttributeCountSchema(dimension=count.dimension, count=count.count)
            for count in counts
        ]
    )


class AttributeCountsTask(BaseSessionTask):
    """By's counts of a view, `view` and `now` its keywords."""

    def execute_session(
        self, session: Session, progress_handle: ProgressHandle, **kwargs: Any
    ) -> BaseModel:
        view: View = kwargs["view"]
        now: datetime = kwargs["now"]

        def counted(part: tuple[Count, ...], done: int, statements: int) -> None:
            progress_handle.send_progress(
                f"Counted the attributes in {done} of {statements} statements",
                done / statements,
                _counts(part).model_dump(mode="json"),
            )

        try:
            counts = self.container.counts_service().attributes(
                view, now, counted, lambda: self.is_cancelled
            )
        except ReadStoppedException:
            # Cancelled: the task service drops a cancelled task's result.
            return _counts(())
        return _counts(counts)


class QuickFilterCountsTask(BaseSessionTask):
    """The quick filters' counts and amounts of a view, `view` and `now`
    its keywords."""

    def execute_session(
        self, session: Session, progress_handle: ProgressHandle, **kwargs: Any
    ) -> BaseModel:
        view: View = kwargs["view"]
        now: datetime = kwargs["now"]
        try:
            counts = self.container.counts_service().quick_filters(
                view, now, lambda: self.is_cancelled
            )
        except ReadStoppedException:
            # Cancelled: the task service drops a cancelled task's result.
            return QuickFilterCountsSchema(quick_filters=[])
        return QuickFilterCountsSchema(
            quick_filters=[
                QuickFilterCountSchema(
                    key=count.key, count=count.count, amount=count.amount
                )
                for count in counts
            ]
        )
