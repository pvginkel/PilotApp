"""The fixtures the reading's tests share."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.dashboard.catalogue import Catalogue
from app.dashboard.reading import Checked, read
from app.exceptions import StateRefusedException
from app.models import QuotaWeek
from app.services.quota_week_service import Period
from tests.dashboard.reading.support import Reads, Refuses
from tests.support.dashboard import catalogue


@pytest.fixture
def held(session: DbSession) -> Catalogue:
    return catalogue(session)


@pytest.fixture
def weeks(session: DbSession) -> list[Period]:
    return [
        Period(starts_at, ends_at)
        for starts_at, ends_at in session.execute(
            select(QuotaWeek.starts_at, QuotaWeek.ends_at).order_by(QuotaWeek.starts_at)
        )
    ]


@pytest.fixture
def reads(held: Catalogue, weeks: list[Period]) -> Reads:
    def reading(written: str, against: Catalogue | None = None) -> Checked:
        return read(written, against or held, weeks)

    return reading


@pytest.fixture
def refuses(held: Catalogue, weeks: list[Period]) -> Refuses:
    def refusal(written: str) -> list[str]:
        with pytest.raises(StateRefusedException) as refused:
            read(written, held, weeks)
        return refused.value.message.splitlines()

    return refusal
