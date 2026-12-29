"""The notifications each member of a project should see (F94.1, F94.2,
F94.5; DB 224 to 226): one for each item that waits on them, plain, under the
item's id, a link of Pilot's in it read as its thing's name (F186.1). And what
may stand on a device of a person's (F94.3; DB 642)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from sqlalchemy import Connection, event, func, select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.database import scoped_session
from app.engine.paths import folder
from app.models import (
    Environment,
    Item,
    Project,
    ProjectMember,
    QuotaOverrule,
    User,
    Work,
)
from app.models.reference import OverruleKind, SessionState, UsageWindow
from app.schemas.testing_record import InventedProjectCreateSchema
from app.services.container import ServiceContainer
from app.services.standing_notification_service import StandingNotification
from app.services.web_push import Push, Standing
from tests.support.locks import in_thread
from tests.support.people import put_person

DECISION = """```decision id=D1
options:
  - Dome
  - Tunnel
```
"""

QUESTION = "```question id=Q1\n```\n"

CLAIM = "answer: Pilot does it\nby: agent\nat: 2026-10-12T09:30:00Z\n"

CLAIMED_ONLY = f"""```action id=A1
{CLAIM}```

```action id=A2
{CLAIM}```
"""
"""A document whose open blocks are all actions Pilot claimed (DB 262)."""


def _make(container: ServiceContainer, **spec: Any) -> Project:
    spec.setdefault("members", ["ada"])
    spec.setdefault("name", "Camp")
    return container.test_data_service().project(
        InventedProjectCreateSchema.model_validate(spec)
    )


def _ben(container: ServiceContainer) -> User:
    return put_person(container, "ben", "Ben Example")


def _should_see(
    container: ServiceContainer, session: DbSession, project: Project
) -> dict[str, tuple[StandingNotification, ...]]:
    """What each membership of `project` should see, by its person's handle."""
    memberships = session.scalars(
        select(ProjectMember).where(ProjectMember.project_id == project.id)
    ).all()
    seen = container.standing_notification_service().should_see(project, memberships)
    return {
        session.get_one(User, membership.user_id).handle: seen[membership.id]
        for membership in memberships
    }


def _bodies(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    handle: str = "ada",
) -> list[str]:
    """The texts of what the person should see, in the order placed."""
    return [n.body for n in _should_see(container, session, project)[handle]]


def _timeline(container: ServiceContainer, project: Project) -> str:
    return f"{container.config().baseurl}/projects/{folder(project)}"


def _run(
    session: DbSession,
    project: Project,
    environment: Environment,
    state: SessionState = SessionState.IDLE,
) -> models.Session:
    run = models.Session(
        project_id=project.id,
        environment_id=environment.id,
        kind_code="work",
        cwd="/work/Camp",
        token_hash=uuid.uuid4().hex * 2,
        state_code=state,
    )
    session.add(run)
    session.flush()
    return run


def _next_seq(session: DbSession, project: Project) -> int:
    seqs = session.scalars(select(Item.seq).where(Item.project_id == project.id))
    return max(seqs, default=0) + 1


def _work(
    session: DbSession,
    project: Project,
    environment: Environment,
    state: SessionState,
    title: str | None = "Build the camp",
) -> Item:
    """A work item, its Item, its Session and its Work one identity (DB
    decision 3)."""
    run = _run(session, project, environment, state)
    work = Item(
        id=run.id,
        project_id=project.id,
        seq=_next_seq(session, project),
        kind_code="work",
        title=title,
        created_by_session_id=run.id,
    )
    session.add(work)
    session.flush()
    session.add(
        Work(
            id=run.id, project_id=project.id, session_kind_code="work", autopilot=False
        )
    )
    session.flush()
    return work


def _wait(
    session: DbSession, project: Project, environment: Environment, title: str | None
) -> Item:
    run = _run(session, project, environment)
    wait = Item(
        project_id=project.id,
        seq=_next_seq(session, project),
        kind_code="timed_wait",
        title=title,
        created_by_session_id=run.id,
    )
    session.add(wait)
    session.flush()
    return wait


def _bear(
    container: ServiceContainer,
    project: Project,
    run: models.Session,
    kind: str,
    title: str,
    text: str,
    **front_matter: str,
) -> Item:
    """A prose item `run` added, `title` and `front_matter` in its text's."""
    header = "".join(f"{key}: {value}\n" for key, value in front_matter.items())
    return container.document_service().bear_item(
        project, kind, title, run, f"---\ntitle: {title}\n{header}---\n\n{text}"
    )


def _decision(
    container: ServiceContainer,
    session: DbSession,
    project: Project,
    environment: Environment,
    title: str = "Which tent?",
) -> Item:
    """A decision the project's session adds, which waits on its members."""
    return _bear(
        container,
        project,
        _run(session, project, environment),
        "decision",
        title,
        DECISION,
    )


@pytest.mark.usefixtures("person")
class TestWhoShouldSeeOne:
    def test_a_member_sees_one_for_each_item_that_waits_on_them(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        tent = _decision(container, session, project, environment)
        site = _decision(container, session, project, environment, "Which site?")

        assert _should_see(container, session, project) == {
            "ada": (
                StandingNotification(
                    item_id=tent.id,
                    title="Camp",
                    body="Which tent?",
                    url=f"{_timeline(container, project)}/items/{tent.seq}-which-tent",
                ),
                StandingNotification(
                    item_id=site.id,
                    title="Camp",
                    body="Which site?",
                    url=f"{_timeline(container, project)}/items/{site.seq}-which-site",
                ),
            )
        }

    def test_with_nothing_waiting_on_the_member_they_see_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        # A plan step in progress, a notice, a wait and a running work item
        # wait on no one (F23.2, F27.5): none of them makes a notification.
        project = _make(
            container,
            tasks=[{"id": "t1", "title": "Pitch the tent", "status": "in_progress"}],
            paused=True,
        )
        _bear(
            container,
            project,
            _run(session, project, environment),
            "notice",
            "Opens in May",
            "The site opens in May.\n",
        )
        _wait(session, project, environment, "The site opens")
        _work(session, project, environment, SessionState.RUNNING)

        assert _should_see(container, session, project) == {"ada": ()}

    def test_every_open_member_sees_them_whatever_their_browsers(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """Ben has no browser subscribed: whether a push reaches one is the
        reconcile's."""
        _ben(container)
        project = _make(container, members=["ada", "ben"])
        tent = _decision(container, session, project, environment)

        seen = _should_see(container, session, project)

        assert [n.item_id for n in seen["ada"]] == [tent.id]
        assert seen["ben"] == seen["ada"]

    def test_an_archived_project_shows_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        _decision(container, session, project, environment)
        project.archived = True
        session.flush()

        assert _should_see(container, session, project) == {"ada": ()}

    def test_a_closed_membership_shows_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        ben = _ben(container)
        project = _make(container, members=["ada", "ben"])
        _decision(container, session, project, environment)
        session.scalars(
            select(ProjectMember).where(ProjectMember.user_id == ben.id)
        ).one().left_at = datetime.now(UTC)
        session.flush()

        seen = _should_see(container, session, project)

        assert len(seen["ada"]) == 1
        assert seen["ben"] == ()

    def test_a_draft_holds_them_titled_as_its_tab_until_its_draft_names_it(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        project = _make(container, state="draft", name=None)
        assert _should_see(container, session, project) == {"ada": ()}

        container.test_data_service().item(
            project.id, "question", "Where?", QUESTION, by_pilot=True
        )

        [seen] = _should_see(container, session, project)["ada"]

        assert (seen.title, seen.body) == ("New project", "Where?")

    def test_a_finished_projects_archive_question_waits_on_its_members(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        # F5.6: the nudge to archive; "Finished" is not said.
        project = _make(container, state="finished")
        question = container.document_service().bear_archive_question(project)

        assert _should_see(container, session, project) == {
            "ada": (
                StandingNotification(
                    item_id=question.id,
                    title="Camp",
                    body="Archive the project?",
                    url=f"{_timeline(container, project)}/items/{question.seq}-archive-the-project",
                ),
            )
        }

    def test_only_the_memberships_asked_for_are_answered(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        _ben(container)
        project = _make(container, members=["ada", "ben"])
        _decision(container, session, project, environment)
        ada = session.scalars(
            select(ProjectMember).where(ProjectMember.user_id == person.id)
        ).one()

        seen = container.standing_notification_service().should_see(project, [ada])

        assert list(seen) == [ada.id]


@pytest.mark.usefixtures("person")
class TestWhatWaits:
    def test_an_urgent_notice_and_a_stopped_work_item_wait_on_the_member(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        _work(session, project, environment, SessionState.STOPPED)
        assert _bodies(container, session, project) == ["Build the camp"]

        _bear(
            container,
            project,
            _run(session, project, environment),
            "notice",
            "Storm",
            "A storm comes.\n",
            urgent="true",
        )
        assert _bodies(container, session, project) == ["Build the camp", "Storm"]

    def test_an_item_for_one_member_waits_on_them_alone(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        _ben(container)
        project = _make(container, members=["ada", "ben"])
        run = _run(session, project, environment)
        _bear(
            container,
            project,
            run,
            "question",
            "Your boots?",
            QUESTION,
            **{"for": "ben"},
        )

        assert _bodies(container, session, project) == []
        assert _bodies(container, session, project, "ben") == ["Your boots?"]

        _bear(container, project, run, "decision", "Which tent?", DECISION)

        assert _bodies(container, session, project) == ["Which tent?"]
        assert _bodies(container, session, project, "ben") == [
            "Your boots?",
            "Which tent?",
        ]

    def test_a_document_whose_claims_a_running_work_item_holds_waits_on_no_one(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """Pilot's while every open block is held (DB 225, 296); once the
        work item doing them failed, the person's (F94.5)."""
        project = _make(container)
        run = _run(session, project, environment)
        documents = container.document_service()
        item = documents.register(project, run, "/work/Camp/docs/claimed.md").item
        documents.publish_read(
            session.get_one(models.Document, item.id), CLAIMED_ONLY, run.id
        )
        doing = _work(session, project, environment, SessionState.RUNNING)
        session.add_all(
            models.ClaimAssignment(work_id=doing.id, block_id=block.id)
            for block in session.scalars(
                select(models.Block).where(models.Block.document_id == item.id)
            )
        )
        session.flush()

        assert _should_see(container, session, project) == {"ada": ()}

        session.get_one(models.Session, doing.id).state_code = SessionState.FAILED
        session.flush()

        assert [n.item_id for n in _should_see(container, session, project)["ada"]] == [
            item.id,
            doing.id,
        ]


@pytest.mark.usefixtures("person")
class TestText:
    def test_each_item_stands_alone_in_the_order_placed(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """No "<n> more": every item is a notification of its own."""
        project = _make(
            container,
            tasks=[{"id": "t1", "title": "Pitch the tent", "status": "in_progress"}],
        )
        run = _run(session, project, environment)
        _wait(session, project, environment, "The site opens")
        _work(session, project, environment, SessionState.RUNNING)
        for title in ("Where?", "Which stove?", "Which tent?"):
            _bear(container, project, run, "question", title, QUESTION)

        # No plan step, no status line, nothing running and no open wait.
        assert _bodies(container, session, project) == [
            "Where?",
            "Which stove?",
            "Which tent?",
        ]

    def test_a_pause_changes_nothing(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container, paused=True)
        _decision(container, session, project, environment)

        assert _bodies(container, session, project) == ["Which tent?"]

    def test_an_untitled_item_reads_by_its_kind(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        _decision(container, session, project, environment)
        _work(session, project, environment, SessionState.STOPPED, None)

        assert _bodies(container, session, project) == ["Which tent?", "Work"]

    def test_the_records_texts_read_as_they_are_written(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """Plain text, with no Markdown escape."""
        project = _make(container, name="Camp *2026*")
        _work(
            session,
            project,
            environment,
            SessionState.STOPPED,
            "1. Set up `ci` & [deploy]_now_, 2) ship",
        )

        [seen] = _should_see(container, session, project)["ada"]

        assert seen.title == "Camp *2026*"
        assert seen.body == "1. Set up `ci` & [deploy]_now_, 2) ship"

    def test_a_long_title_is_cut_and_the_text_left_to_the_push(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        """The push's payload cuts its body to fit (`Push.payload`), which
        the title's cut leaves room for."""
        project = _make(container, name="N" * 300)
        _work(session, project, environment, SessionState.STOPPED, "x" * 5000)

        [seen] = _should_see(container, session, project)["ada"]

        assert seen.title == "N" * 249 + "…"
        assert seen.body == "x" * 5000


@pytest.mark.usefixtures("person")
class TestNames:
    """A link of Pilot's in a push's title or text reads as its thing's name
    (F186.1, F186.3)."""

    def test_a_link_in_the_text_reads_as_its_things_name(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(
            container,
            tasks=[{"id": "t1", "title": "Pitch the tent", "status": "in_progress"}],
        )
        timeline = _timeline(container, project)
        decision = _decision(container, session, project, environment)
        _work(
            session,
            project,
            environment,
            SessionState.STOPPED,
            f"Unblock {timeline}/plan/t1-pitch: see {timeline}/items/{decision.seq}.",
        )

        assert _bodies(container, session, project) == [
            "Which tent?",
            "Unblock Pitch the tent: see Which tent?.",
        ]

    def test_a_link_in_the_title_reads_as_its_things_name_another_projects_too(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        lake = _make(container, name="The lake")
        project = _make(container, name=f"Camp, after {_timeline(container, lake)}/")
        _decision(container, session, project, environment)

        [seen] = _should_see(container, session, project)["ada"]

        assert seen.title == "Camp, after The lake"

    def test_a_name_is_cut_as_an_items_title_draws_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        long = _bear(
            container,
            project,
            run,
            "question",
            "Where do we camp, by the lake or by the river, or up on the hill above the"
            " old mill, where the wind is calm?",
            QUESTION,
        )
        _bear(
            container,
            project,
            run,
            "question",
            f"After {_timeline(container, project)}/items/{long.seq}",
            QUESTION,
        )

        assert _bodies(container, session, project) == [
            "Where do we camp, by the lake or by the river, or up on the hill above the"
            " old mill, where the wind is calm?",
            "After Where do we camp, by the lake or by the river, or up on the hill above"
            " the old m…",
        ]

    def test_a_link_to_what_is_gone_or_to_nothing_stays_as_written(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        timeline = _timeline(container, project)
        text = f"Was it {timeline}/items/99 or {timeline}/plan/t9?"
        _work(session, project, environment, SessionState.STOPPED, text)

        assert _bodies(container, session, project) == [text]


@pytest.mark.usefixtures("person")
class TestUrl:
    def test_each_is_its_items_full_link_however_many_wait(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        run = _run(session, project, environment)
        decision = _bear(container, project, run, "decision", "Which tent?", DECISION)
        question = _bear(container, project, run, "question", "Where?", QUESTION)

        assert [n.url for n in _should_see(container, session, project)["ada"]] == [
            f"{_timeline(container, project)}/items/{decision.seq}-which-tent",
            f"{_timeline(container, project)}/items/{question.seq}-where",
        ]

    def test_an_item_with_no_document_is_at_the_path_its_folder_would_give_it(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        project = _make(container)
        stopped = _work(session, project, environment, SessionState.STOPPED)

        [seen] = _should_see(container, session, project)["ada"]
        assert seen.url == (
            f"{_timeline(container, project)}/items/{stopped.seq}-build-the-camp"
        )

    @pytest.mark.parametrize("state", ["open", "draft"])
    def test_the_project_is_named_by_its_address(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        state: str,
    ) -> None:
        """Its slug, a draft's `draft-<number>`: the address its pages take."""
        project = _make(container, state=state)
        run = _run(session, project, environment)
        question = _bear(container, project, run, "question", "Where?", QUESTION)

        address = f"draft-{project.number}" if state == "draft" else project.slug
        [seen] = _should_see(container, session, project)["ada"]
        assert seen.url == (
            f"{container.config().baseurl}/projects/{address}/items/{question.seq}-where"
        )


class TestPush:
    def test_it_is_pushed_under_the_items_id_carrying_what_may_stand(self) -> None:
        item_id = uuid.uuid4()
        standing = Standing(
            (str(item_id), "outage"), datetime(2026, 12, 5, 9, 30, tzinfo=UTC)
        )
        notification = StandingNotification(
            item_id=item_id,
            title="Camp",
            body="Which tent?",
            url=f"https://pilot.example.com/projects/camp/items/{item_id}",
        )

        assert notification.push(standing) == Push(
            title="Camp",
            body="Which tent?",
            tag=str(item_id),
            url=f"https://pilot.example.com/projects/camp/items/{item_id}",
            standing=standing,
        )


def _may_stand(container: ServiceContainer, person: User) -> tuple[str, ...]:
    return container.standing_notification_service().may_stand(person.id).tags


@pytest.mark.usefixtures("person")
class TestMayStand:
    def test_the_items_that_wait_on_them_across_their_projects_then_the_alarms(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        camp = _make(container)
        lake = _make(container, name="Lake")
        tent = _decision(container, session, camp, environment)
        site = _decision(container, session, camp, environment, "Which site?")
        boat = _decision(container, session, lake, environment, "Which boat?")
        by_project = sorted(
            [(camp.id, [tent.id, site.id]), (lake.id, [boat.id])],
            key=lambda pair: pair[0],
        )

        assert _may_stand(container, person) == (
            *(str(item) for _, items in by_project for item in items),
            "week_halt",
            "outage",
        )

    def test_with_nothing_waiting_the_alarms_alone(
        self, container: ServiceContainer, person: User
    ) -> None:
        _make(container)

        assert _may_stand(container, person) == ("week_halt", "outage")

    def test_an_item_for_another_and_one_of_a_project_they_are_not_in_are_not_theirs(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        ben = _ben(container)
        camp = _make(container, members=["ada", "ben"])
        boots = _bear(
            container,
            camp,
            _run(session, camp, environment),
            "question",
            "Your boots?",
            QUESTION,
            **{"for": "ben"},
        )
        lake = _make(container, members=["ben"], name="Lake")
        boat = _decision(container, session, lake, environment, "Which boat?")

        assert _may_stand(container, person) == ("week_halt", "outage")
        assert set(_may_stand(container, ben)) == {
            str(boots.id),
            str(boat.id),
            "week_halt",
            "outage",
        }

    def test_an_archived_project_and_a_closed_membership_stand_none(
        self,
        container: ServiceContainer,
        session: DbSession,
        environment: Environment,
        person: User,
    ) -> None:
        camp = _make(container)
        lake = _make(container, name="Lake")
        _decision(container, session, camp, environment)
        _decision(container, session, lake, environment, "Which boat?")
        camp.archived = True
        session.scalars(
            select(ProjectMember).where(ProjectMember.project_id == lake.id)
        ).one().left_at = datetime.now(UTC)
        session.flush()

        assert _may_stand(container, person) == ("week_halt", "outage")

    def test_the_weeks_halt_stands_not_while_an_overrule_made_after_it_holds(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        received_at = datetime.now(UTC) - timedelta(hours=1)
        reading = models.UsageReading(
            taken_at=received_at, received_at=received_at, stale=False
        )
        session.add(reading)
        session.flush()
        session.add(
            models.WindowShare(
                reading_id=reading.id,
                window_code=UsageWindow.SEVEN_DAY,
                share=0.99,
                resets_at=received_at + timedelta(days=2),
            )
        )
        session.add(
            QuotaOverrule(
                kind_code=OverruleKind.RUN_OUT,
                made_by_user_id=person.id,
                made_at=received_at + timedelta(minutes=5),
                took_hold_at=received_at + timedelta(minutes=5),
                target=None,
            )
        )
        session.flush()

        assert _may_stand(container, person) == ("outage",)

    def test_it_says_when_it_was_read_by_the_databases_clock(
        self, container: ServiceContainer, session: DbSession, person: User
    ) -> None:
        before = session.scalar(select(func.clock_timestamp()))

        read_at = container.standing_notification_service().may_stand(person.id).read_at

        after = session.scalar(select(func.clock_timestamp()))
        assert before is not None and after is not None
        assert before < read_at < after
        assert read_at.tzinfo == UTC


def _come_to_wait(
    container: ServiceContainer, project_id: uuid.UUID, title: str
) -> tuple[str, datetime]:
    """A decision of Pilot's own that waits on the project's members,
    committed: its id, and the database's clock once it is."""
    with scoped_session(container):
        item = (
            container.test_data_service()
            .item(
                project_id,
                "decision",
                title,
                f"---\ntitle: {title}\n---\n\n{DECISION}",
                by_pilot=True,
            )
            .id
        )
    with scoped_session(container) as db:
        now = db.scalar(select(func.clock_timestamp()))
    assert now is not None
    return str(item), now


class TestMayStandInFlight:
    def test_an_item_the_list_misses_came_to_wait_after_it_was_read(
        self, committed_app: Flask
    ) -> None:
        """After each statement the read runs, an item comes to wait,
        committed on a connection of its own, as one may while a read is in
        flight: each the list misses came to wait after its `read_at`, so a
        device closes no notification of it by the list (F94.3; DB 642)."""
        container: ServiceContainer = committed_app.container
        with scoped_session(container):
            data = container.test_data_service()
            ada = put_person(container, "ada", "Ada Example").id
            camp = data.project(
                InventedProjectCreateSchema.model_validate(
                    {"members": ["ada"], "name": "Camp"}
                )
            ).id
        came: list[tuple[str, datetime]] = []
        db = container.session_maker()()
        reading = db.connection()

        def come_to_wait(conn: Connection, *_: Any) -> None:
            if conn is reading:
                title = f"Which tent {len(came)}?"
                came.append(
                    in_thread(lambda: _come_to_wait(container, camp, title)).result()
                )

        event.listen(reading.engine, "after_cursor_execute", come_to_wait)
        try:
            standing = container.standing_notification_service(db=db).may_stand(ada)
        finally:
            event.remove(reading.engine, "after_cursor_execute", come_to_wait)
            db.close()

        missed = [at for item, at in came if item not in standing.tags]
        assert missed
        assert [standing.read_at < at for at in missed] == [True] * len(missed)
