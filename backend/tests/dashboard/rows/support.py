"""The helpers the rows' tests share."""

from datetime import UTC, datetime

from app.dashboard.rows import ByRow, Rows, RowsService

NOW = datetime(2026, 11, 20, tzinfo=UTC)


def _rows(service: RowsService, written: str) -> Rows:
    return service.rows(written, now=NOW)


def _by_key(found: Rows) -> dict[object, ByRow]:
    return {row.key: row for row in found.rows}


def _round(values: tuple[float | None, ...]) -> tuple[float | None, ...]:
    return tuple(None if value is None else round(value, 6) for value in values)
