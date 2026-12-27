"""The job after a person's close of an item of Pilot's own: the item and what was done to it,
as the record holds it, then the project's state (design 3 §5.3; DB decision 45; F57.4; V03,
V12); and a wait's run: the wait, the firings it took, oldest first (design 3 §5.3, *A wait's
firings*; F136.5; DB 191, 196; V10)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Document, Item, Project, User, Wait, WaitFiring
from app.models.reference import AnswerChannel, TransitionKind
from app.services.brief_service import BriefService
from app.services.container import ServiceContainer
from app.services.wait_service import ReportedTransition
from tests.services.brief.support import (
    ASK,
    AT,
    CHORE,
    DEFERRED,
    HOMELESS,
    ITEMS,
    LATER,
    LINK,
    NOTES,
    PAUSE_LINE,
    PAUSED_AT,
    PLAN,
    PLAN_NOTES,
    PLANNED,
    RESUMED_AT,
    TRANSITION,
    _closing,
    _requested,
    _seq,
    _transition,
    _wait_run,
    _z,
)

CONFIRM = """---
title: Push the stock
step: fix
---

```decision id=C1
type: confirmation
because: rider
proposal: Push the three commits.
```
"""


CHOICE = """---
title: Leek or onion
---

```decision id=D1
options:
  - Leek
  - Onion
```
"""


AGREE = """---
title: Salt it
---

```decision id=D1
proposal: Salt it.
```
"""


PLAN_DONE = """---
title: Soup plan
step: fix
---

```decision id=D1
options:
  - Leek
  - Onion
answer: Leek
by: agent
at: 2026-10-12T09:30:00Z
```

```question id=Q1
default: Tomorrow
```

```decision id=D2
proposal: Salt it.
answer: deferred
by: agent
at: 2026-10-12T09:30:00Z
to: fix
note: At the stove.
```

```action id=A1
done: 2026-10-12T11:00:00Z
by: ada
note: Stirred twice.
```
"""


def _item_line(db: DbSession, item: Item, closed: str) -> str:
    """The item's line before its close, read from the record."""
    head = f"The item: {db.get_one(Document, item.id).path} ({item.id})"
    return f'{head}, {item.kind_code} "{item.title}"{closed}'


class TestItemDone:
    """The job after a person's close of an item of Pilot's own: the item and
    what was done to it, as the record holds it, then the project's state,
    its return list the notes of the task it names and the plan's own (design
    3 §5.3; DB decision 45; F57.4; V03, V12)."""

    @pytest.fixture
    def planned(self, container: ServiceContainer, opened: Project) -> Project:
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        return opened

    def _bear(
        self,
        container: ServiceContainer,
        project: Project,
        project_session: models.Session,
        kind: str,
        text: str,
    ) -> tuple[Item, Document]:
        item = container.document_service().bear_item(
            project, kind, kind.title(), project_session, text
        )
        return item, container.db_session().get_one(Document, item.id)

    def test_a_confirmations_yes_and_every_line_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        deferring = container.document_service().bear_item(
            planned, "decision", "Soup chores", project_session, DEFERRED
        )
        container.record_service().done(deferring, person)
        item, document = self._bear(
            container, planned, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(document, "C1", person, "Yes")

        job = _closing(session, container, item)

        brief = briefs.job(planned, job, AT, LATER)

        assert item.done_at is not None
        head, switch, closed, seqs, tasks, items, notes = brief.split("\n\n")[1:]
        assert head == (
            'Pilot\'s brief · an item of yours is done · project "Soup club" ·'
            f" /work/Projects/soup-club · 2026-10-26T11:05:40Z\n{LINK}"
        )
        assert brief.startswith("/plan\n\n")
        assert switch == (
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md)."
        )
        assert closed == _item_line(
            session,
            item,
            f", task fix — answered Yes by ada at {_z(item.done_at)}.",
        )
        assert seqs == (
            f"This job is seq {_seq(session, job)} on the timeline; the item its"
            f" trigger names, seq {item.seq}."
        )
        assert tasks == PLANNED
        assert items == (
            f"{ITEMS}\n"
            f"{_seq(session, job)} · work · Deciding what is next · open ·"
            f" starting · no document · {job.id}"
        )
        path = f"soup-club/{session.get_one(Document, deferring.id).path}"
        assert notes == (
            f"{PLAN_NOTES}\n"
            "Your return list, the open notes of task fix and the plan's own:"
            " n1, n2.\n"
            f"{HOMELESS}\n"
            f"- {deferring.id}/D1 in {path} (Soup chores), to: fix\n"
            f"- {deferring.id}/Q1 in {path} (Soup chores), to: plan"
        )

    def test_a_no_carries_its_reason(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(
            container, planned, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(
            document, "C1", person, "No", via=AnswerChannel.CHAT, note="Not today"
        )

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session,
                item,
                f", task fix — answered No by ada at {_z(item.done_at)}"
                ' (via chat), its reason: "Not today".',
            )
        )

    def test_a_deferral_carries_where_it_was_deferred_to(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(
            container, planned, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(
            document, "C1", person, "deferred", via=AnswerChannel.CHAT, to="plan"
        )

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session,
                item,
                f", task fix — answered deferred to plan by ada at"
                f" {_z(item.done_at)} (via chat).",
            )
        )

    @pytest.mark.parametrize(
        ("kind", "text", "local_id", "answer", "note", "said"),
        [
            pytest.param(
                "decision",
                CHOICE,
                "D1",
                "Leek",
                "Sweeter",
                'D1 answered Leek by ada at {at}, note: "Sweeter".',
                id="an-option",
            ),
            pytest.param(
                "decision",
                CHOICE,
                "D1",
                "Both, halved",
                None,
                'D1 answered "Both, halved" (Other) by ada at {at}.',
                id="free-words",
            ),
            pytest.param(
                "decision",
                AGREE,
                "D1",
                "Agree",
                None,
                "D1 answered Agree by ada at {at}.",
                id="a-proposals-agree",
            ),
            pytest.param(
                "question",
                ASK,
                "Q1",
                "After lunch",
                None,
                'Q1 answered "After lunch" by ada at {at}.',
                id="a-question",
            ),
            pytest.param(
                "decision",
                CHOICE,
                "D1",
                "deferred",
                None,
                "D1 answered deferred to fix by ada at {at}.",
                id="deferred",
            ),
        ],
    )
    def test_a_one_ask_items_answer_is_its_block_as_answered(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
        kind: str,
        text: str,
        local_id: str,
        answer: str,
        note: str | None,
        said: str,
    ) -> None:
        item, document = self._bear(container, planned, project_session, kind, text)
        container.record_service().answer(
            document,
            local_id,
            person,
            answer,
            note=note,
            to="fix" if answer == "deferred" else None,
        )

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (_item_line(session, item, f" — {said.format(at=_z(item.done_at))}"))

    def test_an_actions_done_carries_what_was_pasted_back(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(
            container, planned, project_session, "action", CHORE
        )
        container.record_service().done_action(document, "A1", person, note="Twice")

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session,
                item,
                f' — A1 done by ada at {_z(item.done_at)}, pasted back: "Twice".',
            )
        )

    def test_a_documents_done_reads_one_line_per_block_as_closed(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, _ = self._bear(container, planned, project_session, "document", PLAN_DONE)
        container.record_service().done(item, person)

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(
                session, item, f", task fix — Done by ada at {_z(item.done_at)};"
            )
            + " its blocks:\n"
            "- D1 Leek (by agent)\n"
            '- Q1 "Tomorrow" (via recommended)\n'
            '- D2 deferred to fix (by agent), note: "At the stove."\n'
            '- A1 done, pasted back: "Stirred twice."'
        )

    def test_a_reviews_reviewed_is_who_and_when(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, _ = self._bear(
            container, planned, project_session, "review", "# The tasting\n"
        )
        container.record_service().reviewed(item, person)

        assert briefs.job(planned, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[3] == (
            _item_line(session, item, f" — Reviewed by ada at {_z(item.done_at)}.")
        )

    def test_an_item_naming_no_task_returns_to_the_plans_own_notes_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """Every open note rides in the brief; the return list names the
        plan's own alone (F57.4)."""
        item, document = self._bear(
            container, planned, project_session, "question", ASK
        )
        container.record_service().answer(document, "Q1", person, "Now")

        brief = briefs.job(planned, _closing(session, container, item), AT, LATER)

        assert brief.split("\n\n")[7] == (
            f"{PLAN_NOTES}\nYour return list, the plan's own open notes: n2."
        )

    def test_with_no_note_to_return_to_no_return_list(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        """Only another task's note is open: the line does not hold."""
        plan = {
            "tasks": [
                {"id": "fix", "title": "Fix the stock", "status": "pending"},
                {
                    "id": "taste",
                    "title": "Taste it",
                    "status": "pending",
                    "notes": [{"id": "n3", "summary": "Two spoons", "content": "Two."}],
                },
            ]
        }
        assert container.plan_service().save(opened, json.dumps(plan).encode()) == []
        item, document = self._bear(
            container, opened, project_session, "confirmation", CONFIRM
        )
        container.record_service().answer(document, "C1", person, "Yes")

        brief = briefs.job(opened, _closing(session, container, item), AT, LATER)

        assert brief.split("\n\n")[7] == f"{NOTES}\nn3 · taste · Two spoons\n    Two."

    def test_a_trigger_in_a_pause_carries_it_after_the_switch(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        item, document = self._bear(container, opened, project_session, "question", ASK)
        container.record_service().answer(document, "Q1", person, "Now")
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(opened, _closing(session, container, item), AT, LATER).split(
            "\n\n"
        )[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{PAUSE_LINE}"
        )


def _fired_at(db: DbSession, wait: Item) -> list[str]:
    return [
        _z(fired)
        for fired in db.scalars(
            select(WaitFiring.fired_at)
            .where(WaitFiring.wait_id == wait.id)
            .order_by(WaitFiring.seq)
        )
    ]


class TestWaitFired:
    """A wait's run: the wait, the firings it took, oldest first, and the
    project's state, its return list the notes of its task and the plan's
    own; resumed, the follow-up alone
    (design 3 §5.3, *A wait's firings*; F136.5; DB 191, 196; V10)."""

    @pytest.fixture
    def planned(self, container: ServiceContainer, opened: Project) -> Project:
        assert container.plan_service().save(opened, json.dumps(PLAN).encode()) == []
        return opened

    def test_a_card_waits_brief_names_each_firing_and_every_line_in_the_frames_order(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        planned: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            planned,
            project_session,
            "Slice 058 completes",
            ["ANS-312", "ANS-313"],
            ["Done", "Won't fix"],
            "fix",
        )
        assert waits.fire_transition(TRANSITION) == 1
        _requested(session, wait, person)
        work = _wait_run(session, container, planned, wait)
        # A firing after the run took its own: the wait's line counts it
        # pending, and the run's firings leave it out.
        _requested(session, wait, person)

        brief = briefs.job(planned, work, AT, LATER)

        assert brief.startswith("/plan\n\n")
        head, switch, payload, seqs, tasks, items, notes = brief.split("\n\n")[1:]
        assert head == (
            'Pilot\'s brief · a wait fired · project "Soup club" ·'
            f" /work/Projects/soup-club · 2026-10-26T11:05:40Z\n{LINK}"
        )
        assert switch == (
            "Auto pilot: off — the granted column asks for this session"
            " (rules/grants.md)."
        )
        transition, request, _ = _fired_at(session, wait)
        assert payload == (
            f'The wait: "Slice 058 completes" ({wait.id}), a card wait on ANS-312,'
            f" ANS-313 for Done, Won't fix; waiting since {_z(wait.created_at)};"
            " task fix.\n"
            "Firings pending, oldest first:\n"
            f"- {transition} · ANS-312: In Progress → Done, by pieter\n"
            f"- {request} · the operator's request (Check now), by ada"
        )
        assert seqs == (
            f"This job is seq {_seq(session, work)} on the timeline; the item its"
            f" trigger names, seq {wait.seq}."
        )
        assert tasks == PLANNED
        assert items == (
            f"{ITEMS}\n"
            f"{wait.seq} · card_wait · Slice 058 completes · open · step fix ·"
            " on ANS-312, ANS-313 for Done, Won't fix · 3 firings, 1 pending ·"
            f" no document · {wait.id}\n"
            f"{_seq(session, work)} · work · Checking the wait · open ·"
            f" starting · no document · {work.id}"
        )
        assert notes == (
            f"{PLAN_NOTES}\n"
            "Your return list, the open notes of task fix and the plan's own:"
            " n1, n2."
        )

    def test_a_timed_waits_brief_names_its_due_time_and_a_request_to_skip_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        wait = container.wait_service().add_timed_wait(
            opened,
            project_session,
            "ESO refreshes",
            datetime.now(UTC) + timedelta(hours=1),
            None,
        )
        due = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=1)
        session.get_one(Wait, wait.id).due_at = due
        session.flush()
        assert container.wait_service().fire_due() == 1
        _requested(session, wait, person)
        work = _wait_run(session, container, opened, wait)

        brief = briefs.job(opened, work, AT, LATER).split("\n\n")

        fired, request = _fired_at(session, wait)
        assert brief[3] == (
            f'The wait: "ESO refreshes" ({wait.id}), a timed wait due {_z(due)};'
            f" waiting since {_z(wait.created_at)}.\n"
            "Firings pending, oldest first:\n"
            f"- {fired} · due {_z(due)} — fired at its due time\n"
            f"- {request} · the operator's request (Skip wait), by ada"
        )
        assert brief[5].split("\n")[1] == (
            f"{wait.seq} · timed_wait · ESO refreshes · open · due {_z(due)} ·"
            f" 2 firings · no document · {wait.id}"
        )

    def test_a_transition_with_no_state_left_and_no_one_named_reads_so(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert (
            waits.fire_transition(
                ReportedTransition(
                    card="ANS-312", from_state=None, to_state="done", at=AT, by=None
                )
            )
            == 1
        )
        work = _wait_run(session, container, opened, wait)

        (fired,) = _fired_at(session, wait)
        assert (
            briefs.job(opened, work, AT, LATER)
            .split("\n\n")[3]
            .endswith(f"- {fired} · ANS-312 → done")
        )

    def test_a_trigger_in_a_pause_carries_it_after_the_switch(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 1
        work = _wait_run(session, container, opened, wait)
        _transition(session, opened, person, TransitionKind.PAUSED, PAUSED_AT)
        _transition(session, opened, person, TransitionKind.RESUMED, RESUMED_AT)

        assert briefs.job(opened, work, AT, LATER).split("\n\n")[2] == (
            "Auto pilot: off — the granted column asks for this session"
            f" (rules/grants.md).\n{PAUSE_LINE}"
        )

    def test_a_retrys_brief_carries_the_firings_the_runs_it_retries_took(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        """They stay theirs (DB 191); the Retry takes those pending at its
        brief."""
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 1
        first = _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 1
        second = _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 1
        retry = _wait_run(session, container, opened, wait)
        first.retried_by_id = second.id
        second.retried_by_id = retry.id
        session.flush()

        payload = briefs.job(opened, retry, AT, LATER).split("\n\n")[3]

        assert payload.split("\n")[2:] == [
            f"- {fired} · ANS-312: In Progress → Done, by pieter"
            for fired in _fired_at(session, wait)
        ]
        assert [
            firing.job_id
            for firing in session.scalars(
                select(WaitFiring)
                .where(WaitFiring.wait_id == wait.id)
                .order_by(WaitFiring.seq)
            )
        ] == [first.id, second.id, retry.id]

    def test_another_waits_firings_and_another_runs_are_not_its(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        waits.add_card_wait(
            opened, project_session, "Slice 059 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 2
        _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 2
        work = _wait_run(session, container, opened, wait)

        (_, fired) = _fired_at(session, wait)
        assert briefs.job(opened, work, AT, LATER).split("\n\n")[3].split("\n")[1:] == [
            "Firings pending, oldest first:",
            f"- {fired} · ANS-312: In Progress → Done, by pieter",
        ]

    def test_resumed_its_turn_is_the_follow_up_alone(
        self,
        session: DbSession,
        container: ServiceContainer,
        briefs: BriefService,
        opened: Project,
        person: User,
        project_session: models.Session,
    ) -> None:
        waits = container.wait_service()
        wait = waits.add_card_wait(
            opened, project_session, "Slice 058 completes", ["ANS-312"], ["Done"], None
        )
        assert waits.fire_transition(TRANSITION) == 1
        _wait_run(session, container, opened, wait)
        assert waits.fire_transition(TRANSITION) == 1
        _requested(session, wait, person)
        work = _wait_run(session, container, opened, wait)

        follow_up = briefs.wait_follow_up(work)

        _, transition, request = _fired_at(session, wait)
        assert follow_up == (
            'Another firing of "Slice 058 completes" since your last run:\n'
            f"- {transition} · ANS-312: In Progress → Done, by pieter\n"
            f"- {request} · the operator's request (Check now), by ada"
        )
