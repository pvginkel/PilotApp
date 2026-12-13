"""What a view shows, in words, for a data tool (F150.17, F150.20): a view's
rows told in words, under the rules every data tool's answer holds to.

The record is `tests.support.dashboard.record`'s: on the project Recipe box,
a work item's Pilot session whose Calls cost 1.85, and a chat's whose Turn of
0.75 stands in; and on no project a thread of one Call of 0.05, a day later.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.rows import Color, ColorValue
from app.dashboard.things import Baseline
from app.dashboard.words import (
    Named,
    RowsInWords,
    WordsService,
    asked,
    capped,
    figure,
    in_words,
)
from app.exceptions import StateRefusedException
from app.models import Project, User, Walk
from app.services.container import ServiceContainer
from tests.support.dashboard import Record, record
from tests.support.transcripts import OPUS, STARTED

NOW = datetime(2026, 11, 20, tzinfo=UTC)
ZONE = ZoneInfo("Europe/Amsterdam")


@pytest.fixture
def worked(
    session: DbSession, person: User, project: Project, project_session: models.Session
) -> Record:
    return record(session, person, project, project_session)


@pytest.fixture
def ended(session: DbSession, worked: Record) -> Record:
    worked.chat.ended_at = worked.work.ended_at = STARTED + timedelta(days=2)
    session.flush()
    return worked


@pytest.fixture
def service(container: ServiceContainer) -> WordsService:
    return container.words_service()


def _words(service: WordsService, written: str, **asked: object) -> RowsInWords:
    return service.rows(written, now=NOW, **asked)  # type: ignore[arg-type]


class TestTheView:
    def test_in_one_line_with_its_time_and_its_color(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&by=psession&m=cost.sum&m=turns.count&col=model")

        assert found.shown == (
            "Cost (sum) and Pilot turns (count) by Pilot session, in rows, "
            "all time, colored by Model"
        )

    def test_a_table_over_a_range_written_out(self, service: WordsService) -> None:
        found = _words(
            service, "t=c,2026-11-12,2026-11-13&by=model&p=table&m=cost.median.psession"
        )

        assert found.shown == (
            "Cost (median per Pilot session) by Model, in a table, from "
            "2026-11-12 to 2026-11-13"
        )

    def test_its_address_has_its_time_fixed_as_at_the_call(
        self, service: WordsService
    ) -> None:
        found = _words(service, "t=d7&rel=1")

        assert found.address == (
            "#dash/t=c,2026-11-14,2026-11-20&by=project&m=cost.sum&col=none&rel=1"
        )
        assert found.shown == "Cost (sum) by Project, in rows, last 7 days"

    def test_its_window_is_in_the_zone_with_its_offset(
        self, service: WordsService
    ) -> None:
        found = _words(service, "t=c,2026-11-12,2026-11-13")

        assert found.window == (
            (datetime(2026, 11, 12, tzinfo=ZONE), datetime(2026, 11, 14, tzinfo=ZONE)),
        )
        assert found.window[0][0].utcoffset() == timedelta(hours=1)
        assert _words(service, "t=all").window is None

    def test_as_of_is_the_collectors_last_walk_in_the_zone(
        self, service: WordsService, session: DbSession
    ) -> None:
        assert _words(service, "t=all").as_of is None

        for minutes in (0, 5):
            session.add(Walk(ended_at=STARTED + timedelta(minutes=minutes)))
        session.flush()

        as_of = _words(service, "t=all").as_of
        assert as_of == STARTED + timedelta(minutes=5)
        assert as_of is not None and as_of.isoformat() == "2026-11-12T10:35:00+01:00"

    def test_its_scope_in_words(self, service: WordsService, worked: Record) -> None:
        found = _words(
            service,
            f"t=all&by=psession&dr=project:{worked.project.id}@project"
            "&c=~miss:1&c=!model:~&c=@rows,gt,0.5,cost.sum"
            "&c=@items,ge,2,calls.count.conversation&c=@outliers",
        )

        assert found.scope == (
            f'Drilled into Project "{worked.project.id}"',
            'Marks the rows where Cache miss is "Cache miss"',
            'Keeps the rows where Model is not "(Estimate: no model)"',
            "Keeps the rows whose Cost (sum) is above 0.5",
            "Keeps the rows of each conversation whose Calls (count per "
            "conversation) is at least 2",
            "Keeps the rows whose first measure is an outlier among them",
        )

    def test_an_entry_names_its_focus(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, f"f=project:{worked.project.id}")

        assert found.scope[0] == (f"Opened on the project project:{worked.project.id}")
        assert found.rows[0].focus

    def test_a_state_with_a_fault_is_refused(self, service: WordsService) -> None:
        with pytest.raises(StateRefusedException):
            _words(service, "by=nothing")


class TestMeasures:
    def test_each_with_its_definition_its_total_and_its_baseline(
        self, service: WordsService, ended: Record
    ) -> None:
        found = _words(service, "t=all&by=psession&m=cost.sum")

        (cost,) = found.measures
        assert (cost.key, cost.name, cost.unit) == (
            "cost.sum",
            "Cost (sum)",
            "US dollars",
        )
        assert cost.definition == (
            "A Call's tokens of each kind at the Price in force when it ran, in US "
            "dollars; an estimate's is its Turn's own reported cost. Sum over the "
            "calls: the items' figures added up."
        )
        assert cost.total == 2.65
        assert cost.baseline == Baseline(1.3, 1.025, 1.575, 2, "2 ended Pilot sessions")

    def test_a_measures_filters_in_its_definition(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, f"t=all&m=cost.max.conversation(model={OPUS})")

        assert found.measures[0].definition.endswith(
            "Max over the conversations: the largest item's figure. Only the "
            f'rows where Model is "{OPUS}".'
        )

    def test_a_ratio_with_its_numerator_and_its_denominator(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(
            service, "t=all&m=r:per_call&m=r:Turns%20per%20call:turns.count/calls.count"
        )

        assert [
            (measure.name, measure.unit, measure.definition)
            for measure in found.measures
        ] == [
            (
                "Cost per call",
                "US dollars",
                "The cost over the number of Calls. cost.sum over calls.count.",
            ),
            ("Turns per call", "a share of 1", "turns.count over calls.count."),
        ]

    def test_one_refused_names_why_and_its_stand_in(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&by=model&m=turns.count")

        (turns,) = found.measures
        assert turns.refused == "turns is a figure of Pilot turns, which have no model"
        assert turns.stand_in is None


class TestRows:
    def test_the_leading_ten_by_default(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&by=call")

        assert found.total_rows == 6
        assert [row.rank for row in found.rows] == [1, 2, 3, 4, 5, 6]
        assert [row.rank for row in _words(service, "t=all&by=call", rows=2).rows] == [
            1,
            2,
        ]

    def test_none_where_none_is_asked_for(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&by=psession", rows=0)

        assert (found.rows, found.total_rows) == ((), 3)

    def test_each_with_its_value_its_multiple_of_the_median_and_its_rank(
        self, service: WordsService, ended: Record
    ) -> None:
        found = _words(service, "t=all&by=psession&m=cost.sum&m=turns.count")

        assert [
            (row.token, row.label, row.rank, row.values, row.times)
            for row in found.rows
        ] == [
            (f"psession:{ended.work.id}", "Work", 1, (1.85, 1), (1.42, 1)),
            (f"psession:{ended.chat.id}", "Project chat", 2, (0.75, 1), (0.58, 1)),
            ("psession:~", "(No Pilot session)", 3, (0.05, None), (0.04, None)),
        ]

    def test_a_thing_asked_for_whatever_its_rank(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(
            service,
            "t=all&by=psession",
            rows=1,
            things=["psession:~", f"psession:{worked.chat.id}"],
        )

        assert [row.rank for row in found.rows] == [1, 2, 3]
        assert found.notes == ()

    def test_a_thing_no_row_holds_or_of_another_part_is_a_note(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(
            service,
            "t=all&by=psession&m=r:gone",
            rows=0,
            things=[f"project:{worked.project.id}", "psession:42"],
        )

        assert found.rows == ()
        assert found.notes[-2:] == (
            f"things=project:{worked.project.id}: the view's rows are By Pilot "
            "session, so a thing among them is psession:<key>.",
            "things=psession:42: no row of the view holds it.",
        )

    def test_a_things_key_written_encoded_or_not(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(
            service,
            "t=all&by=sitting",
            rows=0,
            things=[
                "sitting:2026-11-13T09%3A30%3A00Z",
                "sitting:2026-11-13T09:30:00Z",
                "sitting:100%",
            ],
        )

        assert [row.token for row in found.rows] == ["sitting:2026-11-13T09%3A30%3A00Z"]
        assert found.notes == ("things=sitting:100%: no row of the view holds it.",)

    def test_a_time_is_in_the_zone_with_its_offset(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&by=sitting&o=asc,label")

        assert [(row.token, row.label) for row in found.rows] == [
            ("sitting:2026-11-13T09%3A30%3A00Z", "2026-11-13T10:30:00+01:00"),
            ("sitting:~", "(No sitting)"),
        ]
        assert found.order == "By the label, the smallest first"

    def test_their_order_in_words(self, service: WordsService, worked: Record) -> None:
        found = _words(service, "t=all&m=cost.sum&m=calls.count&o=asc,calls.count")

        assert found.order == "By Calls (count), the smallest first"


class TestWhereARowLeads:
    def test_a_projects_row_drills_into_it_and_opens_its_timeline(
        self, service: WordsService, worked: Record
    ) -> None:
        (row,) = service.rows("t=d7&by=project", now=STARTED).rows

        project = worked.project
        assert (row.token, row.drill, row.open, row.conversation) == (
            f"project:{project.id}",
            "#dash/t=c,2026-11-06,2026-11-12&by=psession&m=cost.sum"
            f"&dr=project:{project.id}@project&col=none",
            f"/projects/draft-{project.number}",
            None,
        )

    def test_a_work_items_session_opens_its_log_and_a_chats_nothing(
        self, service: WordsService, session: DbSession, worked: Record
    ) -> None:
        session.add(
            models.Item(
                id=worked.work.id,
                project_id=worked.project.id,
                seq=1,
                kind_code="work",
                title="Scale the recipe",
                created_by_session_id=worked.chat.id,
            )
        )
        session.flush()

        found = _words(service, "t=all&by=psession")

        assert [(row.token, row.open) for row in found.rows] == [
            (
                f"psession:{worked.work.id}",
                f"/projects/draft-{worked.project.number}/sessions/{worked.work.id}",
            ),
            (f"psession:{worked.chat.id}", None),
            ("psession:~", None),
        ]
        assert found.rows[2].drill == (
            "#dash/t=all&by=conversation&m=cost.sum&dr=psession:~@psession&col=none"
        )

    def test_a_calls_row_names_its_conversation_and_opens_it_in_the_reader(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&by=call&o=asc,label")

        first = worked.calls[0]
        row = next(row for row in found.rows if row.token == f"call:{first.id}")
        assert (row.conversation, row.drill, row.open) == (
            Named(f"conversation:{worked.thread.id}", "Main thread"),
            "#dash/t=all&by=call&m=cost.sum&col=none&o=asc,label&d=items"
            f"&sel={first.id}&it=conversation,{worked.thread.id}&call={first.id}",
            None,
        )
        estimate = next(row for row in found.rows if row.token == "call:~")
        assert (estimate.conversation, estimate.drill) == (
            None,
            "#dash/t=all&by=call&m=cost.sum&col=none&o=asc,label&d=items&sel=~&ig=call",
        )


class TestCapped:
    """`capped` on a measure of an answer by its rows and the color's
    values: a hundred bytes a row, ten a value."""

    @staticmethod
    def _size(found: RowsInWords) -> int:
        colors = 0 if found.color is None else len(found.color.values)
        return 100 * len(found.rows) + 10 * colors

    @pytest.fixture
    def found(self, service: WordsService, worked: Record) -> RowsInWords:
        every = _words(service, "t=all&by=call&col=model").rows
        found = _words(
            service,
            "t=all&by=call&col=model",
            rows=3,
            things=[every[5].token, every[3].token],
        )
        assert [(row.rank, row.named) for row in found.rows] == [
            (1, False),
            (2, False),
            (3, False),
            (4, True),
            (6, True),
        ]
        assert found.color is not None and len(found.color.values) == 2
        return found

    def test_an_answer_within_its_budget_is_whole(self, found: RowsInWords) -> None:
        assert capped(found, 520, self._size) == found

    def test_the_leading_rows_not_named_go_first_from_the_last(
        self, found: RowsInWords
    ) -> None:
        cut = capped(found, 320, self._size)

        assert [row.rank for row in cut.rows] == [1, 4, 6]
        assert cut.color == found.color
        assert cut.cut == (
            "rows: the leading rows from rank 2 on, 2 of them, past the answer's "
            "320 bytes",
        )

    def test_then_the_colors_values_from_the_smallest(self, found: RowsInWords) -> None:
        cut = capped(found, 210, self._size)

        assert [row.rank for row in cut.rows] == [4, 6]
        assert found.color is not None and cut.color is not None
        assert cut.color.values == found.color.values[:1]
        assert cut.color.more == found.color.more + 1
        assert cut.cut == (
            "rows: the leading rows from rank 1 on, 3 of them, past the answer's "
            "210 bytes",
            "color: 1 of its values told, the smallest, past the answer's 210 bytes",
        )

    def test_then_the_rows_named_from_the_last(self, found: RowsInWords) -> None:
        cut = capped(found, 100, self._size)

        assert [row.rank for row in cut.rows] == [4]
        assert cut.color is not None and cut.color.values == ()
        assert cut.cut[1:] == (
            "color: 2 of its values told, the smallest, past the answer's 100 bytes",
            "things: the rows the things asked for named from rank 6 on, 1 of "
            "them, past the answer's 100 bytes",
        )


class TestColor:
    def test_its_values_the_largest_first_with_the_measure_they_split(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&m=tokens.sum&col=token_kind")

        assert found.color is not None
        assert (found.color.key, found.color.measure, found.color.more) == (
            "token_kind",
            "tokens.sum",
            0,
        )
        totals = [total for _, _, total in found.color.values]
        assert totals == sorted(totals, reverse=True)

    def test_five_and_how_many_more(
        self, container: ServiceContainer, worked: Record
    ) -> None:
        view = container.address_service().view("t=all&col=model", now=NOW)
        found = container.rows_service().answer(view, NOW, every=True)
        color = Color(
            "model",
            "Model",
            (
                *(ColorValue(f"m{amount}", None, float(amount)) for amount in range(7)),
                ColorValue(None, "3 other values", 0.5, others=3),
            ),
        )

        colored = replace(found, color=color)
        told = in_words(
            view, colored, asked(colored, view.catalogue, (), 0), None, NOW, {}
        ).color

        assert told is not None
        assert [token for token, _, _ in told.values] == [
            "model:m6",
            "model:m5",
            "model:m4",
            "model:m3",
            "model:m2",
        ]
        assert told.more == 5


class TestFigure:
    @pytest.mark.parametrize(
        ("value", "told"),
        [
            (0.0, 0),
            (2.0, 2),
            (1234567.0, 1234567),
            (12.3456, 12.35),
            (0.0123456, 0.01235),
            (-2.71828, -2.718),
        ],
    )
    def test_four_significant_digits_a_whole_one_whole(
        self, value: float, told: float
    ) -> None:
        assert figure(value) == told
        assert type(figure(value)) is type(told)
