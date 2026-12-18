"""The joins the rows of the facts Pilot's code declares reach the record
through (F154.3; DB decision 79.42)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.dashboard.facts import (
    BY_SESSION,
    BY_THREAD,
    measure_join,
    own_joins,
    unit_join,
)
from app.models import Environment, Project, QuotaWeek, User
from app.models.reference import StandaloneChatKind
from app.services.container import ServiceContainer
from tests.support import transcripts
from tests.support.dashboard import GAP, Record, catalogue, chat_run, labelled, read
from tests.support.transcripts import OTHER, STARTED
from tests.support.turns import turn_at
from tests.support.working_on import Camp

_QUESTIONS = (
    "# Where do we pitch?\n\n```question id=Q1\n```\n\n```question id=Q2\n```\n"
)


_REACHED = {"call": 13, "turn": 13, "event": 13, "work_unit": 5}


"""The fewest joins each fact's rows start: a Work Unit's reach only its
units, its measures and its quota week."""


class TestJoins:
    def test_no_join_loses_or_doubles_a_row(
        self, session: DbSession, held: Record
    ) -> None:
        labelled(session, held)
        index = catalogue(session)
        for fact in index.facts:
            alone = session.scalar(select(func.count()).select_from(fact.source))
            row = index.row(fact)
            for join in index.joins:
                if _starts(index, fact.key, join.key):
                    row.to(join.key)
            joined = session.scalar(select(func.count()).select_from(row.source()))

            assert joined == alone, fact.key
            assert len(row.taken) >= _REACHED[fact.key], fact.key

    def test_a_row_reaches_pilots_record(
        self, session: DbSession, held: Record
    ) -> None:
        index = catalogue(session)

        rows = read(
            session,
            index,
            "call",
            lambda row: row.to("session").c.kind_code,
            lambda row: row.to("turn").c.id,
            lambda row: row.to("author").c.handle,
            lambda row: row.to("work").c.id,
            lambda row: row.to("chat").c.id,
            lambda row: row.to("project").c.id,
            by=lambda row: row["at"],
        )

        assert rows[0] == ("work", held.work_turn.id, None, None, None, held.project.id)
        assert rows[4] == (
            "chat",
            held.chat_turn.id,
            "ada",
            None,
            held.chat.id,
            held.project.id,
        )
        assert rows[5] == (None, None, None, None, None, None)

    def test_a_row_reaches_its_thread_and_the_main_thread(
        self, session: DbSession, held: Record
    ) -> None:
        rows = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("thread").c.id,
            lambda row: row.to("main").c.id,
            lambda row: row.to("repository").c.name,
            lambda row: row.to("environment").c.id,
            by=lambda row: row["at"],
        )

        environment = held.work.environment_id
        assert rows[0] == (held.thread.id, held.thread.id, "RecipeBox", environment)
        # A sub-agent's thread works in no repository of its own here, and
        # runs where its main thread does.
        assert rows[2] == (held.sub_agent.id, held.thread.id, None, environment)
        assert rows[4] == (None, None, None, None)

    def test_an_adopted_threads_project_is_the_one_that_adopted_it(
        self, session: DbSession, held: Record, person: User
    ) -> None:
        adopted = Project(created_by_user_id=person.id, name="Before Pilot")
        session.add(adopted)
        session.flush()
        held.loose.adopted_project_id = adopted.id
        session.flush()

        projects = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("project").c.name,
            by=lambda row: row["at"],
        )

        assert projects[-1] == ("Before Pilot",)

    def test_a_rows_session_gives_its_project_work_type_and_source(
        self, session: DbSession, held: Record
    ) -> None:
        """A Call's are its Launch's Session's, a stand-in's its own Turn's,
        from one set of the Sessions; the Call run by hand has none."""
        rows = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to(BY_SESSION).c.project_id,
            lambda row: row.to(BY_SESSION).c.work_type,
            lambda row: row.to(BY_SESSION).c.source,
            by=lambda row: row["at"],
        )

        assert rows[:4] == [(held.project.id, "work", "work")] * 4
        assert rows[4] == (held.project.id, "chat:project", "chat")
        assert rows[5] == (None, None, None)

    def test_a_run_of_chats_is_on_no_project_and_chats_by_its_chats_kind(
        self, session: DbSession, held: Record, environment: Environment
    ) -> None:
        """A chat in an environment and a chat with Pilot: Chat's source,
        never Pilot's chats, nor outside Pilot."""
        runs = [
            chat_run(session, kind, environment.id)
            for kind in (StandaloneChatKind.ENVIRONMENT, StandaloneChatKind.PILOT)
        ]
        for hours, run in enumerate(runs, start=3):
            turn_at(session, run, STARTED + timedelta(hours=hours))

        rows = read(
            session,
            catalogue(session),
            "turn",
            lambda row: row["session_id"],
            lambda row: row.to(BY_SESSION).c.project_id,
            lambda row: row.to(BY_SESSION).c.work_type,
            lambda row: row.to(BY_SESSION).c.source,
            by=lambda row: row["at"],
        )

        assert rows[2:] == [
            (runs[0].id, None, "standalone:environment", "standalone"),
            (runs[1].id, None, "standalone:pilot", "standalone"),
        ]

    @pytest.mark.usefixtures("person")
    def test_a_session_assigned_several_blocks_is_one_row_of_the_sessions_set(
        self, session: DbSession, container: ServiceContainer
    ) -> None:
        """A Work researching two blocks of a document, and one claiming
        both, each give their Turn once."""
        camp = Camp(container, session)
        question = camp.registered(camp.worker(), _QUESTIONS)
        researching = camp.worker()
        doing = camp.worker()
        for local_id in ("Q1", "Q2"):
            camp.research(question, local_id, researching)
            camp.claim(question, local_id, doing)
        turn_at(session, researching, STARTED)
        turn_at(session, doing, STARTED + timedelta(minutes=1))

        rows = read(
            session,
            catalogue(session),
            "turn",
            lambda row: row["session_id"],
            lambda row: row.to(BY_SESSION).c.work_type,
            lambda row: row.to(BY_SESSION).c.source,
            by=lambda row: row["at"],
        )

        assert rows == [
            (researching.id, "research", "pilot"),
            (doing.id, "claimed", "work"),
        ]

    def test_a_call_with_no_launch_is_of_its_main_threads_adopted_project(
        self, session: DbSession, held: Record, person: User
    ) -> None:
        """Through one set of the threads, each with its main thread and the
        project that thread is adopted on: a sub-agent's thread its main
        thread's."""
        adopted = Project(created_by_user_id=person.id, name="Before Pilot")
        session.add(adopted)
        session.flush()
        held.loose.adopted_project_id = adopted.id
        read_under = session.get(models.ComponentVersion, held.loose.read_under_id)
        assert read_under is not None
        later = STARTED + timedelta(days=2)
        sub_agent = transcripts.transcript(
            session,
            read_under,
            session_id=OTHER,
            agent_id="b5e2d10f3c8e4f697",
            main_id=held.loose.id,
            first_call_at=later,
            last_call_at=later,
        )
        transcripts.call(session, sub_agent, 1, completed_at=later)
        session.flush()

        rows = read(
            session,
            catalogue(session),
            "call",
            lambda row: row["launch_id"],
            lambda row: row.to(BY_THREAD).c.main_id,
            lambda row: row.to(BY_THREAD).c.adopted_project_id,
            lambda row: row.to("project").c.name,
            by=lambda row: row["at"],
        )

        explored, by_hand, spawned = rows[2], rows[5], rows[6]
        assert explored[1:] == (held.thread.id, None, "Recipe box")
        assert by_hand == (None, held.loose.id, adopted.id, "Before Pilot")
        assert spawned == (None, held.loose.id, adopted.id, "Before Pilot")

    def test_a_row_falls_in_the_quota_week_that_holds_its_moment(
        self, session: DbSession, held: Record
    ) -> None:
        weeks = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("quota_week").c.id,
            by=lambda row: row["at"],
        )
        holding = session.scalar(
            select(QuotaWeek.id).where(
                QuotaWeek.starts_at <= STARTED, STARTED < QuotaWeek.ends_at
            )
        )

        assert holding is not None
        assert weeks[0] == (holding,)

    def test_a_row_before_the_first_quota_week_keeps_its_row(
        self, session: DbSession, held: Record
    ) -> None:
        held.calls[4].completed_at = STARTED.replace(year=2024)
        session.flush()

        weeks = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("quota_week").c.id,
            by=lambda row: row["at"],
        )

        assert weeks[0] == (None,)
        assert len(weeks) == 6

    def test_a_row_falls_in_the_week_that_last_started_at_or_before_it(
        self, session: DbSession, held: Record
    ) -> None:
        holding = session.execute(
            select(QuotaWeek).where(
                QuotaWeek.starts_at <= STARTED, STARTED < QuotaWeek.ends_at
            )
        ).scalar_one()
        moments = (
            holding.starts_at,
            holding.ends_at - timedelta(microseconds=1),
            holding.ends_at,
        )
        for call, at in zip(held.calls, moments, strict=False):
            call.completed_at = at
        session.flush()

        weeks = dict(
            read(
                session,
                catalogue(session),
                "call",
                lambda row: row["at"],
                lambda row: row.to("quota_week").c.starts_at,
            )
        )

        assert [weeks[at] for at in moments] == [
            holding.starts_at,
            holding.starts_at,
            holding.ends_at,
        ]

    def test_a_row_in_no_week_has_none_though_a_week_starts_before_it(
        self, session: DbSession, held: Record
    ) -> None:
        """A week that ends before the row's moment does not hold it: one
        between two weeks, past the last week's end."""
        last = session.scalar(select(func.max(QuotaWeek.ends_at)))
        holding = session.execute(
            select(QuotaWeek).where(
                QuotaWeek.starts_at <= STARTED, STARTED < QuotaWeek.ends_at
            )
        ).scalar_one()
        session.delete(holding)
        held.calls[1].completed_at = last + timedelta(days=1)
        session.flush()

        weeks = dict(
            read(
                session,
                catalogue(session),
                "call",
                lambda row: row["at"],
                lambda row: row.to("quota_week").c.starts_at,
            )
        )

        assert weeks[held.calls[0].completed_at] is None
        assert weeks[held.calls[1].completed_at] is None

    def test_a_row_reaches_the_compaction_it_follows(
        self, session: DbSession, held: Record
    ) -> None:
        triggers = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("compaction").c.trigger_code,
            by=lambda row: row["at"],
        )

        assert [trigger for (trigger,) in triggers] == [
            None,
            None,
            None,
            "auto",
            None,
            None,
        ]

    def test_a_turn_reaches_no_compaction(self, session: DbSession) -> None:
        index = catalogue(session)

        assert not _starts(index, "turn", "compaction")
        assert _starts(index, "event", "compaction")


class TestSitting:
    def _loose(
        self, session: DbSession, conversation: str, first: timedelta, last: timedelta
    ) -> models.Transcript:
        read_under = session.scalars(select(models.ComponentVersion)).first()
        assert read_under is not None
        return transcripts.transcript(
            session,
            read_under,
            session_id=conversation,
            first_call_at=STARTED + first,
            last_call_at=STARTED + last,
        )

    def _sittings(
        self, session: DbSession, gap: timedelta = GAP
    ) -> dict[object, object]:
        sitting = {join.key: join for join in own_joins(gap)}["sitting"].table
        return dict(session.execute(select(sitting.c.id, sitting.c.started_at)).all())

    def test_only_a_main_thread_on_no_project_has_a_sitting(
        self, session: DbSession, held: Record
    ) -> None:
        assert self._sittings(session) == {held.loose.id: held.loose.first_call_at}

    def test_threads_within_the_gap_are_one_sitting_by_its_first_call(
        self, session: DbSession, held: Record
    ) -> None:
        day = timedelta(days=1)
        near = self._loose(
            session, "near", day + timedelta(hours=3), day + timedelta(hours=5)
        )
        # Within the gap of the sitting's latest last Call, not of the
        # thread before it by its first.
        short = self._loose(
            session, "short", day + timedelta(hours=4), day + timedelta(hours=4)
        )
        chained = self._loose(
            session, "chained", day + timedelta(hours=8), day + timedelta(hours=8)
        )
        apart = self._loose(
            session, "apart", day + timedelta(hours=12), day + timedelta(hours=13)
        )

        sittings = self._sittings(session)

        opened = held.loose.first_call_at
        assert sittings == {
            held.loose.id: opened,
            near.id: opened,
            short.id: opened,
            chained.id: opened,
            apart.id: apart.first_call_at,
        }

    def test_a_gap_of_the_settings_length_ends_a_sitting(
        self, session: DbSession, held: Record
    ) -> None:
        later = self._loose(
            session,
            "later",
            timedelta(days=1, hours=1),
            timedelta(days=1, hours=1),
        )

        assert (
            self._sittings(session, timedelta(hours=1))[later.id] == later.first_call_at
        )
        assert (
            self._sittings(session, timedelta(hours=1, seconds=1))[later.id]
            == held.loose.first_call_at
        )

    def test_a_thread_a_session_ran_or_a_project_adopted_has_none(
        self, session: DbSession, held: Record, person: User
    ) -> None:
        adopted = Project(created_by_user_id=person.id)
        session.add(adopted)
        session.flush()
        held.loose.adopted_project_id = adopted.id
        session.flush()

        assert self._sittings(session) == {}

    def test_a_thread_a_run_of_chats_launched_falls_in_its_sitting(
        self, session: DbSession, held: Record, environment: Environment
    ) -> None:
        """A Session on no project leaves the thread it launched on no
        project (DB 540), where a Session that works one, the work item's,
        keeps its thread out of every sitting."""
        run = chat_run(
            session, StandaloneChatKind.ENVIRONMENT, environment.id, "chatting"
        )
        turn_at(session, run, STARTED + timedelta(days=1, hours=1))
        chatting = self._loose(
            session, "chatting", timedelta(days=1, hours=1), timedelta(days=1, hours=2)
        )
        transcripts.launch(session, chatting, session_id=run.id, turn_seq=1)

        assert self._sittings(session) == {
            held.loose.id: held.loose.first_call_at,
            chatting.id: held.loose.first_call_at,
        }

    def test_a_thread_with_no_call_has_none(
        self, session: DbSession, held: Record
    ) -> None:
        read_under = session.scalars(select(models.ComponentVersion)).first()
        assert read_under is not None
        transcripts.transcript(session, read_under, session_id="empty")

        assert set(self._sittings(session)) == {held.loose.id}

    def test_a_row_reaches_its_main_threads_sitting(
        self, session: DbSession, held: Record
    ) -> None:
        started = read(
            session,
            catalogue(session),
            "call",
            lambda row: row.to("sitting").c.started_at,
            by=lambda row: row["at"],
        )

        assert [at for (at,) in started] == [None] * 5 + [held.loose.first_call_at]
        assert held.loose.session_id == OTHER


def _starts(index: object, fact: str, join: str) -> bool:
    from app.dashboard.catalogue import Catalogue, Unreachable

    assert isinstance(index, Catalogue)
    try:
        index.row(index.fact(fact)).to(join)
    except Unreachable:
        return False
    return True


class TestWorkUnit:
    def test_one_row_is_a_work_unit_at_the_start_of_its_work(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "work_unit",
            lambda row: row["work_unit_id"],
            lambda row: row["at"],
        )

        assert rows == [(units.menu.id, STARTED), (units.course.id, STARTED)]

    def test_a_measures_join_reaches_its_units_figure_of_it(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "work_unit",
            lambda row: row["work_unit_id"],
            lambda row: row.to(measure_join("planned_dishes")).c.amount,
        )

        assert rows == [(units.menu.id, Decimal(3)), (units.course.id, None)]

    def test_a_unit_steps_up_to_the_one_it_sits_in(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "work_unit",
            lambda row: row.to(unit_join(0)).c.title,
            lambda row: row.to(unit_join(1)).c.title,
            lambda row: row.to(unit_join(2)).c.title,
            by=lambda row: row["work_unit_id"],
        )

        assert units.menu.title == "Dinner"
        assert rows == [("Dinner", None, None), ("Soup", "Dinner", None)]


class TestTheCallsLabels:
    def test_a_call_carries_its_launchs_unit_and_its_labels_a_stand_in_none(
        self, session: DbSession, held: Record
    ) -> None:
        units = labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "call",
            *(
                (lambda row, name=name: row[name])
                for name in (
                    "work_unit_id",
                    "segment_position",
                    "call_class_code",
                    "wait_cause_code",
                    "avoidable_kind_code",
                    "estimate",
                )
            ),
            by=lambda row: row["at"],
        )

        course = units.course.id
        assert rows == [
            (course, 1, "chop", "oven", None, False),
            (course, 1, "spill", None, "spilt", False),
            (course, None, None, None, None, False),
            (course, None, None, None, None, False),
            (None, None, None, None, None, True),
            (None, None, None, None, None, False),
        ]

    def test_an_event_carries_its_calls(self, session: DbSession, held: Record) -> None:
        labelled(session, held)

        rows = read(
            session,
            catalogue(session),
            "event",
            lambda row: row["kind_code"],
            lambda row: row["call_class_code"],
            lambda row: row.to("segment").c.kind_code,
        )

        assert ("api_error", "chop", "prep") in rows
