"""A publication's first layer: the rows it writes under their parents, each
held row at its place written where it differs and a new one after the last,
the held rows past the last removed in one statement (`bulk_write`), and the
count of what a replay at rest writes (DB decision 81 point 2)
(`PublicationService`)."""

from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from typing import Any

from sqlalchemy import BigInteger, Select, any_, delete, literal
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from app.app_config import AppSettings
from app.dashboard.assembly import CatalogueService
from app.models import Call, ToolCall
from app.services import bulk_write
from app.services.adoption_service import AdoptionService
from app.services.commit_write import CommitWrite
from app.services.fleet_consumer import FleetConsumer
from app.services.label_write import LabelWrite

type _Surplus = dict[type[Any], list[int]]
"""The ids of the held rows past the last the call names under their
parent, by entity."""


class _Replay:
    """The rows under a Transcript that a write changes, adds and removes,
    counted by table, as its statements tell it of them: its facts'
    (`wrote`), and its labels' where `labels` (`labelled`). A row that goes
    with the one it hangs on is not counted, and neither is a prompt's
    Context Part whose carve alone moved."""

    def __init__(self, labels: bool) -> None:
        self._labels = labels
        self._facts: dict[str, set[Any]] = {}
        self._labelled: dict[str, set[Any]] = {}

    def wrote(self, entity: type[Any], keys: Iterable[Any]) -> None:
        """Count the entity's fact rows of those keys, which a statement
        wrote."""
        self._facts.setdefault(entity.__tablename__, set()).update(keys)

    def labelled(self, entity: type[Any], keys: Iterable[Any]) -> None:
        """Count the entity's label rows of those keys, which a statement
        wrote, where the labels are counted."""
        if self._labels:
            self._labelled.setdefault(entity.__tablename__, set()).update(keys)

    def end(self) -> tuple[dict[str, int], dict[str, int]]:
        """The number of rows written, by table, of the facts and of the
        labels."""
        return _counted(self._facts), _counted(self._labelled)


def _counted(rows: dict[str, set[Any]]) -> dict[str, int]:
    """The number of rows of each table that has any, by its name."""
    return {table: len(keys) for table, keys in sorted(rows.items()) if keys}


class RowsLayer:
    """Writes rows under their parents and counts them for a replay at rest."""

    def __init__(
        self,
        db: Session,
        app_settings: AppSettings,
        adoption_service: AdoptionService,
        fleet_consumer: FleetConsumer,
        catalogue_service: CatalogueService,
    ) -> None:
        """
        Args:
            fleet_consumer: The fleet stream's latest report of each
                environment, for the row of one a call names first
            catalogue_service: The dashboard's catalogue, which holds the
                reference entities' rows and is dropped where a call adds one
        """
        self.db = db
        self.app_settings = app_settings
        self.adoption_service = adoption_service
        self.fleet_consumer = fleet_consumer
        self.catalogue_service = catalogue_service
        self._labels = LabelWrite(db)
        self._commits = CommitWrite(db)
        self._replay: _Replay | None = None

    def _placed(
        self,
        entity: type[Any],
        held: Mapping[Any, Sequence[int]],
        given: Mapping[Any, Sequence[dict[str, Any]]],
        surplus: _Surplus,
        parent: str,
        uncounted: AbstractSet[int] = frozenset(),
        **fixed: Any,
    ) -> dict[Any, list[int]]:
        """The rows of `given`, under each parent of the entity's `parent`
        column: each the held row at its place under the parent, of `held`'s
        ids, with those facts, written where one differs, else a new row
        with those and `fixed`. The id of each, by its parent, in its order.
        A held row of `uncounted` is not counted by the replay at rest. The
        held rows past the last of `given` are left to `surplus`, for
        `_remove`."""
        placed: dict[Any, list[int]] = {}
        met: list[dict[str, Any]] = []
        new: list[dict[str, Any]] = []
        for parent_id, rows in given.items():
            under = held.get(parent_id, ())
            placed[parent_id] = list(under[: len(rows)])
            met += [
                {"id": row_id, **values}
                for row_id, values in zip(under, rows, strict=False)
            ]
            new += [
                {parent: parent_id, **fixed, **values} for values in rows[len(under) :]
            ]
            surplus.setdefault(entity, []).extend(under[len(rows) :])
        for row, row_id in zip(
            new, bulk_write.next_ids(self.db, entity, len(new)), strict=True
        ):
            row["id"] = row_id
            placed[row[parent]].append(row_id)
        self._differing(entity, met, uncounted=uncounted)
        self._inserted(entity, new)
        return placed

    def _differing(
        self,
        entity: type[Any],
        rows: list[dict[str, Any]],
        key: Sequence[str] = ("id",),
        uncounted: AbstractSet[Any] = frozenset(),
    ) -> None:
        """Write the entity's held rows that `rows` names by `key` where they
        differ (`bulk_write.write_differing`); those of `uncounted` are not
        counted by the replay at rest."""
        written = bulk_write.write_differing(self.db, entity, rows, key)
        self._wrote(entity, (row for row in written if row not in uncounted))

    def _inserted(
        self,
        entity: type[Any],
        rows: list[dict[str, Any]],
        key: Sequence[str] = ("id",),
    ) -> None:
        """Write `rows` as the entity's new rows, `key` their key."""
        bulk_write.write_new(self.db, entity, rows)
        self._wrote(entity, (bulk_write.key_of(row, key) for row in rows))

    def _wrote(self, entity: type[Any], keys: Iterable[Any]) -> None:
        """Tell the replay at rest, where the call is one, of the entity's
        fact rows of those keys, which a statement wrote."""
        if self._replay is not None:
            self._replay.wrote(entity, keys)

    def _labelled(self, entity: type[Any], keys: Iterable[Any]) -> None:
        """Tell the replay at rest, where the call is one, of the entity's
        label rows of those keys, which a statement wrote."""
        if self._replay is not None:
            self._replay.labelled(entity, keys)

    def _remove(self, entity: type[Any], ids: Sequence[int]) -> None:
        """Delete the entity's rows of those ids, in one statement, so that
        rows that name each other go together. Its keys take what hangs on
        each: a Launch's versions and Prompts, a Prompt's Hook Runs, a Call's
        Tool Calls, Events and Context Parts, a Tool Call's File Edits; a Tool
        Call that goes leaves the sub-agent's thread it started with no
        spawning call, and a Commit read from its Repository with no Tool
        Call. A Tool Call's Commit no read completed goes with it first."""
        if ids:
            if entity is Call or entity is ToolCall:
                self._commits.unmade(entity, ids)
            self.db.execute(delete(entity).where(entity.id == any_(_array(ids))))
            self._wrote(entity, ids)

    def _grouped(self, rows: Select[int, int]) -> dict[int, list[int]]:
        """The ids `rows` give first, in their order, under the parent each
        gives second."""
        grouped: dict[int, list[int]] = {}
        for row_id, parent_id in self.db.execute(rows):
            grouped.setdefault(parent_id, []).append(row_id)
        return grouped


def _array(ids: Sequence[int]) -> Any:
    """The ids as one parameter, an array, however many they are."""
    return literal(list(ids), ARRAY(BigInteger))
