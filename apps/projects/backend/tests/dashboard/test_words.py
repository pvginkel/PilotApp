"""What a view shows, in words, for a data tool (F150.17, F150.20): a view's
rows, a series' points or its lanes told in words, under the rules every
data tool's answer holds to, with notes on what is probably not meant.

The record is `tests.support.dashboard.record`'s: on the project Recipe box,
a work item's Pilot session whose Calls cost 1.85, and a chat's whose Turn of
0.75 stands in; and on no project a thread of one Call of 0.05, a day later.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard import counts
from app.dashboard.rows import Color, ColorValue
from app.dashboard.series import Band
from app.dashboard.state import RatioKey, Simple
from app.dashboard.things import Baseline
from app.dashboard.words import WordsService, capped
from app.dashboard.words_state import Named, definition, figure
from app.dashboard.words_view import (
    MarkerWords,
    ViewInWords,
    asked,
    drawn_rows,
    in_words,
)
from app.exceptions import StateRefusedException
from app.models import Launch, LaunchComponent, Project, QuotaWeek, User, Walk
from app.services.container import ServiceContainer
from tests.dashboard.test_series import _a_later_version, members
from tests.support.dashboard import Record, record
from tests.support.transcripts import OPUS, STARTED, component_version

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
def two_kinds(session: DbSession, worked: Record) -> datetime:
    """A later version of Claude Code and of a plugin, first seen as one
    Call's: its time, on the axis over time and, the record's two Pilot
    sessions made on either side of it, in order."""
    worked.work.created_at = STARTED
    worked.chat.created_at = STARTED + timedelta(days=2)
    later = _a_later_version(session, worked)
    launches = session.scalars(
        select(Launch.id).where(Launch.session_id == worked.work.id).order_by(Launch.id)
    )
    for launch_id, version in zip(launches, ("1.0.0", "1.1.0"), strict=True):
        used = component_version(session, "plugin:pantry", version)
        session.add(
            LaunchComponent(
                launch_id=launch_id,
                component_version_id=used.id,
                component_code=used.component_code,
            )
        )
    session.flush()
    return later


@pytest.fixture
def service(container: ServiceContainer) -> WordsService:
    return container.words_service()


def _words(service: WordsService, written: str, **asked: object) -> ViewInWords:
    return service.view(written, now=NOW, **asked)  # type: ignore[arg-type]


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
        assert [row.focus for row in found.rows] == [False] * len(found.rows)

    def test_the_focus_stands_first_and_the_order_says_so(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, f"t=all&by=psession&f=psession:{worked.chat.id}")

        assert [(row.token, row.rank, row.focus) for row in found.rows] == [
            (f"psession:{worked.chat.id}", 1, True),
            (f"psession:{worked.work.id}", 2, False),
            ("psession:~", 3, False),
        ]
        assert found.order == "The focus first, then by Cost (sum), the largest first"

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

    def test_a_line_written_as_a_sentence_ends_with_one_full_stop(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        catalogue = container.catalogue_service().catalogue(session)
        per_call = catalogue.ratio("per_call")
        stopped = replace(
            catalogue,
            figures=tuple(
                replace(one, line=f"{one.line}.") if one.key == "cost" else one
                for one in catalogue.figures
            ),
            ratios=tuple(
                replace(one, line=f"{one.line}.") if one is per_call else one
                for one in catalogue.ratios
            ),
        )

        assert definition(stopped, Simple("cost", "sum")).startswith(
            "A Call's tokens of each kind at the Price in force when it ran, in US "
            "dollars; an estimate's is its Turn's own reported cost. Sum over the "
        )
        assert definition(stopped, RatioKey("per_call")) == (
            "The cost over the number of Calls. cost.sum over calls.count."
        )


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
        assert found.notes == (
            "m=cost.sum: no peer has a value, so the view draws no median.",
        )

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
        assert [note for note in found.notes if note.startswith("things=")] == [
            f"things=project:{worked.project.id}: the view's rows are By Pilot "
            "session, so a thing among them is psession:<key>.",
            "things=psession:42: no row of the view holds it.",
        ]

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
        assert found.notes == (
            "things=sitting:100%: no row of the view holds it.",
            "m=cost.sum: its median is over 1 sitting, fewer than 5 peers.",
        )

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
        (row,) = service.view("t=d7&by=project", now=STARTED).rows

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
            Named(f"conversation:{worked.thread.id}", "Work"),
            "#dash/t=all&by=call&m=cost.sum&col=none&o=asc,label&d=items"
            f"&sel={first.id}&it=conversation,{worked.thread.id}&call={first.id}",
            None,
        )
        estimate = next(row for row in found.rows if row.token == "call:~")
        assert (estimate.conversation, estimate.drill) == (
            None,
            "#dash/t=all&by=call&m=cost.sum&col=none&o=asc,label&d=items&sel=~&ig=call",
        )


class TestASeries:
    def test_its_points_along_the_axis_with_the_median_and_the_band_it_draws(
        self, service: WordsService, session: DbSession, project: Project
    ) -> None:
        runs = members(session, project, ["1", "2", "3", "4", "5", "6"])

        found = _words(service, "t=all&by=psession&p=order&roll=2,2", rows=2)

        assert (found.presentation, found.shown, found.order) == (
            "order",
            "Cost (sum) by Pilot session, in order, all time",
            "Along the axis, the earliest first",
        )
        assert [
            (row.token, row.rank, row.values, row.starts_at, row.ends_at)
            for row in found.rows
        ] == [
            (f"psession:{run.id}", rank, (float(rank),), run.created_at, None)
            for rank, run in enumerate(runs[:2], start=1)
        ]
        assert found.rows[0].starts_at is not None
        assert found.rows[0].starts_at.utcoffset() == timedelta(hours=2)
        assert found.total_rows == 6
        (measure,) = found.measures
        assert measure.baseline == Baseline(
            3.5, 2.25, 4.75, 6, "6 ended Pilot sessions"
        )
        assert measure.band == Band(4.25, 4.5, 4.75)
        assert found.markers == ()
        assert found.notes == ()

    def test_a_point_in_order_drills_into_its_thing_on_rows(
        self, service: WordsService, session: DbSession, project: Project
    ) -> None:
        (run,) = members(session, project, ["1"])

        (row,) = _words(service, "t=all&by=psession&p=order").rows

        assert row.drill == (
            f"#dash/t=all&by=pturn&m=cost.sum&dr=psession:{run.id}@session_start"
            "&col=none"
        )

    def test_over_time_its_points_are_spans_each_drilled_into_with_its_markers(
        self, service: WordsService, session: DbSession, worked: Record
    ) -> None:
        later = _a_later_version(session, worked)

        found = _words(service, "t=all&p=time,day")

        assert (found.shown, found.order) == (
            "Cost (sum), over time by day, all time",
            "In time, the earliest first",
        )
        assert [
            (row.token, row.starts_at, row.ends_at, row.drill) for row in found.rows
        ] == [
            (
                "day:2026-11-12",
                datetime(2026, 11, 12, tzinfo=ZONE),
                datetime(2026, 11, 13, tzinfo=ZONE),
                "#dash/t=c,2026-11-12,2026-11-12&by=project&p=time,hod&m=cost.sum"
                "&col=none",
            ),
            (
                "day:2026-11-13",
                datetime(2026, 11, 13, tzinfo=ZONE),
                datetime(2026, 11, 14, tzinfo=ZONE),
                "#dash/t=c,2026-11-13,2026-11-13&by=project&p=time,hod&m=cost.sum"
                "&col=none",
            ),
        ]
        assert found.measures[0].band is None
        assert found.markers == (
            MarkerWords("claude-code version", later, "2.1.317 → 2.1.318"),
        )
        assert found.markers[0].at.utcoffset() == timedelta(hours=1)

    @pytest.mark.parametrize("drawn", ["by=psession&p=order", "p=time,day"])
    def test_with_no_mk_it_tells_every_marker(
        self, service: WordsService, two_kinds: datetime, drawn: str
    ) -> None:
        assert _words(service, f"t=all&{drawn}").markers == (
            MarkerWords("claude-code version", two_kinds, "2.1.317 → 2.1.318"),
            MarkerWords("plugin:pantry version", two_kinds, "1.0.0 → 1.1.0"),
        )

    @pytest.mark.parametrize("drawn", ["by=psession&p=order", "p=time,day"])
    def test_with_mk_none_it_tells_no_markers(
        self, service: WordsService, two_kinds: datetime, drawn: str
    ) -> None:
        every = _words(service, f"t=all&{drawn}")

        found = _words(service, f"t=all&{drawn}&mk=none")

        assert found.markers is None
        assert [(row.token, row.values) for row in found.rows] == [
            (row.token, row.values) for row in every.rows
        ]

    @pytest.mark.parametrize("drawn", ["by=psession&p=order", "p=time,day"])
    def test_with_kinds_in_mk_it_tells_the_markers_of_those_alone(
        self, service: WordsService, two_kinds: datetime, drawn: str
    ) -> None:
        only = _words(service, f"t=all&{drawn}&mk=plugin_pantry_version")
        absent = _words(service, f"t=all&{drawn}&mk=model")

        assert only.markers == (
            MarkerWords("plugin:pantry version", two_kinds, "1.0.0 → 1.1.0"),
        )
        assert absent.markers == ()

    def test_a_view_in_rows_draws_no_markers(
        self, service: WordsService, worked: Record
    ) -> None:
        assert _words(service, "t=all").markers is None


class TestTheLanes:
    def test_its_lanes_in_the_order_they_began_with_their_spans(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=all&p=lanes")

        assert (found.presentation, found.order, found.total_rows) == (
            "lanes",
            "In the order they began, the earliest first",
            2,
        )
        assert [
            (row.token, row.rank, row.values, row.starts_at, row.ends_at)
            for row in found.rows
        ] == [
            (
                f"project:{worked.project.id}",
                1,
                (2.6,),
                STARTED + timedelta(minutes=1),
                STARTED + timedelta(minutes=123),
            ),
            (
                "project:~",
                2,
                (0.05,),
                STARTED + timedelta(days=1),
                STARTED + timedelta(days=1),
            ),
        ]
        assert found.rows[0].drill == (
            f"#dash/t=all&by=psession&p=lanes&m=cost.sum"
            f"&dr=project:{worked.project.id}@project&col=none"
        )
        assert found.markers is None

    def test_its_color_is_the_one_its_runs_are_drawn_in(
        self, service: WordsService, worked: Record
    ) -> None:
        color = _words(service, "t=all&p=lanes").color

        assert color is not None
        assert (color.key, color.measure) == ("segment_kind", "cost.sum")
        totals = [total for _, _, total in color.values]
        assert totals == sorted(totals, key=lambda total: -(total or 0))


class TestNotes:
    def test_a_chips_value_no_row_holds_with_the_nearest_that_would(
        self, service: WordsService, worked: Record
    ) -> None:
        unused = OPUS.replace("4-5", "4-7")

        found = _words(service, f"t=all&by=psession&c=model:{OPUS},{unused}")

        assert len(found.rows) == 2
        assert found.notes[0] == (
            f"c=model:{OPUS},{unused}: no row in the view's time and scope has "
            f'Model "{unused}". The nearest that would: model:{OPUS}.'
        )

    def test_none_for_a_value_past_the_first_values_listed(
        self,
        service: WordsService,
        worked: Record,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        every = _words(service, "t=all&by=psession").rows
        least = next(row for row in reversed(every) if not row.token.endswith(":~"))
        assert least is not every[0]
        monkeypatch.setattr(counts, "VALUES", 1)

        found = _words(service, f"t=all&by=psession&c={least.token}")

        assert [one for one in found.notes if one.startswith("c=")] == []

    def test_a_measures_filter_too_and_none_where_none_is_near(
        self, service: WordsService, worked: Record
    ) -> None:
        unused = OPUS.replace("4-5", "4-7")
        elsewhere = uuid.uuid4()

        found = _words(
            service,
            f"t=all&by=psession&m=cost.sum(model={unused})&c=project:{elsewhere}",
        )

        assert found.notes[:2] == (
            f"c=project:{elsewhere}: no row in the view's time and scope has "
            f'Project "{elsewhere}".',
            # The chip keeps no row, so no model's value would.
            f"m=cost.sum(model={unused}): no row in the view's time and scope has "
            f'Model "{unused}".',
        )

    def test_a_median_over_fewer_than_five_peers(
        self, service: WordsService, ended: Record
    ) -> None:
        found = _words(service, "t=all&by=psession")

        assert found.notes == (
            "m=cost.sum: its median is over 2 ended Pilot sessions, fewer than 5 "
            "peers.",
        )

    def test_none_over_five(
        self, service: WordsService, session: DbSession, project: Project
    ) -> None:
        members(session, project, ["1", "2", "3", "4", "5"])

        assert _words(service, "t=all&by=psession").notes == ()

    def test_a_range_no_call_lies_in(
        self, service: WordsService, worked: Record
    ) -> None:
        found = _words(service, "t=c,2026-01-01,2026-01-31&by=psession")

        assert found.notes == (
            "t=c,2026-01-01,2026-01-31: no call lies in its range: the calls run "
            "from 2026-11-12T10:31:00+01:00 to 2026-11-13T10:30:00+01:00.",
        )

    def test_a_range_before_any_call(self, service: WordsService) -> None:
        assert _words(service, "t=d7").notes == (
            "t=d7: no call has been collected yet, so the view reads none.",
        )

    def test_a_range_of_more_quota_weeks_than_are_known(
        self, service: WordsService, session: DbSession, worked: Record
    ) -> None:
        session.execute(delete(QuotaWeek))
        session.add_all(
            QuotaWeek(starts_at=start, ends_at=start + timedelta(days=7))
            for start in (STARTED - timedelta(days=7), STARTED)
        )
        session.flush()

        assert _words(service, "t=l8&by=psession").notes[-1] == (
            "t=l8: 2 quota weeks of the 8 it names are known, so the view reads those."
        )
        session.execute(delete(QuotaWeek))
        session.flush()
        assert _words(service, "t=l8&by=psession").notes[-1] == (
            "t=l8: no quota week of it is known, so the view reads no time."
        )

    def test_a_filters_value_keeping_no_row_where_fewer_weeks_are_known(
        self, service: WordsService, session: DbSession, worked: Record
    ) -> None:
        unused = OPUS.replace("4-5", "4-7")
        session.execute(delete(QuotaWeek))
        session.add_all(
            QuotaWeek(starts_at=start, ends_at=start + timedelta(days=7))
            for start in (STARTED - timedelta(days=7), STARTED)
        )
        session.flush()

        found = _words(service, f"t=l8&by=psession&c=model:{OPUS},{unused}")

        assert found.rows
        assert (found.notes[0], found.notes[-1]) == (
            f"c=model:{OPUS},{unused}: no row in the view's time and scope has "
            f'Model "{unused}". The nearest that would: model:{OPUS}.',
            "t=l8: 2 quota weeks of the 8 it names are known, so the view reads those.",
        )


class TestCapped:
    """`capped` on a measure of an answer by its rows and the color's
    values: a hundred bytes a row, ten a value."""

    @staticmethod
    def _size(found: ViewInWords) -> int:
        colors = 0 if found.color is None else len(found.color.values)
        return 100 * len(found.rows) + 10 * colors

    @pytest.fixture
    def found(self, service: WordsService, worked: Record) -> ViewInWords:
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

    def test_an_answer_within_its_budget_is_whole(self, found: ViewInWords) -> None:
        assert capped(found, 520, self._size) == found

    def test_the_leading_rows_not_named_go_first_from_the_last(
        self, found: ViewInWords
    ) -> None:
        cut = capped(found, 320, self._size)

        assert [row.rank for row in cut.rows] == [1, 4, 6]
        assert cut.color == found.color
        assert cut.cut == (
            "rows: the leading rows from rank 2 on, 2 of them, past the answer's "
            "320 bytes",
        )

    def test_then_the_colors_values_from_the_smallest(self, found: ViewInWords) -> None:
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

    def test_then_the_rows_named_from_the_last(self, found: ViewInWords) -> None:
        cut = capped(found, 100, self._size)

        assert [row.rank for row in cut.rows] == [4]
        assert cut.color is not None and cut.color.values == ()
        assert cut.cut[1:] == (
            "color: 2 of its values told, the smallest, past the answer's 100 bytes",
            "things: the rows the things asked for named from rank 6 on, 1 of "
            "them, past the answer's 100 bytes",
        )

    def test_then_the_markers_the_earliest_first(self, found: ViewInWords) -> None:
        markers = tuple(
            MarkerWords("claude-code version", NOW + timedelta(days=day), f"2.1.{day}")
            for day in range(3)
        )

        cut = capped(
            replace(found, markers=markers),
            201,
            lambda one: self._size(one) + len(one.markers or ()),
        )

        assert [row.rank for row in cut.rows] == [4, 6]
        assert cut.color is not None and cut.color.values == ()
        assert cut.markers == markers[2:]
        assert cut.cut == (
            "rows: the leading rows from rank 1 on, 3 of them, past the answer's "
            "201 bytes",
            "color: 2 of its values told, the smallest, past the answer's 201 bytes",
            "markers: the 2 earliest, past the answer's 201 bytes",
        )

    def test_a_view_whose_own_parts_pass_its_budget_is_refused(
        self, found: ViewInWords
    ) -> None:
        with pytest.raises(StateRefusedException) as refusal:
            capped(
                found,
                400,
                lambda one: self._size(one) + 500 + 10 * len(one.cut),
            )

        assert refusal.value.message.splitlines() == [
            "Cannot read the view because its state has 1 fault.",
            "- m=cost.sum: the view's own parts, its address, its line, its "
            "scope, its measures with their definitions and its notes, take 500 "
            "bytes, and no answer cuts them: with every row, value of the color "
            "and marker cut, the answer takes 530, past its 400. Fewer measures "
            "fit.",
            "A measure reads m=<figure>.<aggregate>[.<grain>][(<filter>;…)], "
            "m=r:<ratio> or m=r:<name>:<measure>/<measure>, as in "
            "m=cost.median.conversation or m=cost.sum(miss=1).",
        ]

    def test_an_answer_past_its_budget_only_by_what_it_names_cut_is_refused(
        self, found: ViewInWords
    ) -> None:
        with pytest.raises(StateRefusedException) as refusal:
            capped(found, 510, lambda one: self._size(one) + 500 + 10 * len(one.cut))

        assert "take 500 bytes" in refusal.value.message
        assert "the answer takes 530, past its 510" in refusal.value.message

    def test_a_leading_row_named_between_those_cut_is_named_as_kept(
        self, service: WordsService, worked: Record
    ) -> None:
        every = _words(service, "t=all&by=call&col=model").rows
        found = _words(
            service, "t=all&by=call&col=model", rows=4, things=[every[2].token]
        )
        assert [(row.rank, row.named) for row in found.rows] == [
            (1, False),
            (2, False),
            (3, True),
            (4, False),
        ]

        cut = capped(found, 220, self._size)

        assert [row.rank for row in cut.rows] == [1, 3]
        assert cut.cut == (
            "rows: the leading rows from rank 2 on but rank 3, 2 of them, past "
            "the answer's 220 bytes",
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

        drawn = drawn_rows(replace(found, color=color))
        told = in_words(
            view,
            drawn,
            asked(drawn, view.catalogue, (), 0),
            None,
            NOW,
            {},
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
