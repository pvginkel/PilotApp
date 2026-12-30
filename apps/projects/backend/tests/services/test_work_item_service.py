"""One work item, found by a link or by its project and its number, and the open
documents of its run with their asks."""

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session as DbSession

from app import models
from app.exceptions import (
    InvalidOperationException,
    RecordNotFoundException,
    ValidationException,
)
from app.models import Environment, Project
from app.models.reference import BlockKind, ProjectState, SessionState, WorkTrigger
from app.services.container import ServiceContainer
from app.services.handing import hand_over, sides
from app.services.work_item_service import (
    Holder,
    OpenAsk,
    WorkItem,
    WorkItemService,
)
from app.services.work_now import WorkState
from tests.services.timeline.support import _work
from tests.support.chats import open_chat, open_conversation
from tests.support.working_on import AT, Camp

STAGE = "http://localhost:3500"

CONVERSATION = "conv-1"

DECISION = """---
title: Which tent?
{person}---

# Which tent?

We sleep four.

```decision id=D1
options:
  - Dome
  - Tunnel
```

## The tent's size

```question id=tent-size
default: Four
```

## The booking

```action id=A1
answer: Pilot does it
by: agent
at: 2026-11-01T09:30:00Z
```
"""

PACKING = "# What to pack\n\n```question id=Q1\ndefault: The stove\n```\n"


def _decision(person: str | None = None) -> str:
    return DECISION.format(person="" if person is None else f"for: {person}\n")


@pytest.fixture
def camp(container: ServiceContainer, session: DbSession, person: models.User) -> Camp:
    return Camp(container, session)


@pytest.fixture
def service(container: ServiceContainer) -> WorkItemService:
    return container.work_item_service()


def _folder(camp: Camp) -> str:
    assert camp.project.slug is not None
    return camp.project.slug


def _page(camp: Camp, path: str = "") -> str:
    return f"{STAGE}/projects/{_folder(camp)}{path}"


def _by_link(service: WorkItemService, link: str) -> uuid.UUID:
    return service.linked(link).now.item.id


def _read(camp: Camp, run: models.Session) -> WorkItem:
    return camp.container.work_item_service().linked(
        f"/projects/{_folder(camp)}/sessions/{run.id}"
    )


def _ended(camp: Camp, run: models.Session, at: datetime = AT) -> None:
    """The run's turn ended at `at`."""
    camp.ended(run)
    camp.line(run).done_at = run.turn_ended_at = at
    camp.session.flush()


class TestALink:
    def test_its_own_with_whatever_words_behind_its_number(
        self, camp: Camp, service: WorkItemService
    ) -> None:
        run = camp.worker()
        number = camp.line(run).seq
        link = service.linked(_page(camp, f"/items/{number}")).now.link

        assert link == _page(camp, f"/items/{number}-building-the-camp")
        for each in (
            link,
            _page(camp, f"/items/{number}-a-name-that-it-had"),
            f"{link}?from=mail#top",
            link.removeprefix(STAGE),
            # As its address was before it went by its number.
            _page(camp, f"/items/{run.id}"),
        ):
            assert _by_link(service, each) == run.id

    @pytest.mark.parametrize("host", ["", STAGE])
    def test_its_session_logs(
        self, camp: Camp, service: WorkItemService, host: str
    ) -> None:
        for run in (camp.worker(), camp.job_after(camp.worker())):
            link = f"{host}/projects/{_folder(camp)}/sessions/{run.id}"

            assert _by_link(service, link) == run.id

    def test_one_that_names_a_thing_that_is_no_work_item_says_what_it_names(
        self, camp: Camp, service: WorkItemService, session: DbSession
    ) -> None:
        run = camp.worker()
        document = camp.registered(run, _decision())
        chat = open_chat(session, camp.project)
        conversation = open_conversation(session, camp.project, camp.environment)
        camp.container.plan_service().save(
            camp.project,
            b'{"ticket": null, "repo": null, "notes": [], "tasks": [{"id": "t1",'
            b' "title": "Book the site", "status": "pending", "notes":'
            b' [{"id": "n1", "summary": "Pay ahead", "content": "By card."}]}]}',
        )
        at, item = f"`{_folder(camp)}`", f"/items/{document.seq}"

        for path, names in {
            "": f"the project {at}, 'Camp'",
            item: f"item {document.seq} of {at}, 'Which tent?', whose kind is"
            " `document`",
            "/items/1": f"item 1 of {at}, 'Camp', whose kind is `opening`",
            f"{item}/blocks/tent-size": f'the block "The tent\'s size" of {at}',
            "/plan/t1-book-the-site": f"the plan task 'Book the site' of {at}",
            "/plan/notes/n1": f"the plan note 'Pay ahead' of {at}",
            "/handbook": f"the document 'Handbook' of {at}",
            f"/sessions/{chat.id}": f"a session of {at} that runs no work item: a"
            " chat's",
            f"/sessions/{conversation.id}": f"a session of {at} that runs no work"
            " item: a conversation's",
            f"/conversations/{conversation.id}": f"a session of {at} that runs no"
            " work item: a conversation's",
        }.items():
            link = _page(camp, path)
            with pytest.raises(InvalidOperationException) as refused:
                service.linked(link)

            assert refused.value.message == (
                f"Cannot read {link!r} as a work item because it names {names}"
            )

    def test_one_that_names_nothing(
        self, camp: Camp, service: WorkItemService, environment: Environment
    ) -> None:
        run = camp.worker()
        elsewhere = Project(
            created_by_user_id=camp.project.created_by_user_id,
            state_code=ProjectState.OPEN,
            slug="harbour",
        )
        camp.session.add(elsewhere)
        camp.session.flush()
        others = _work(camp.session, elsewhere, environment, SessionState.RUNNING)

        for path in (
            "/items/99",
            f"/sessions/{uuid.uuid4()}",
            "/sessions/none",
            f"/conversations/{run.id}",
            f"/sessions/{run.id}/more",
            f"/sessions/{others.id}",
            f"/items/{others.id}",
        ):
            link = _page(camp, path)
            with pytest.raises(RecordNotFoundException) as refused:
                service.linked(link)

            assert refused.value.message == f"Link {link!r} was not found"

    @pytest.mark.parametrize(
        "path", ["/projects/none/items/1", "/projects/none/sessions/{id}", "/profile"]
    )
    def test_one_in_no_project(
        self, camp: Camp, service: WorkItemService, path: str
    ) -> None:
        with pytest.raises(RecordNotFoundException):
            service.linked(STAGE + path.format(id=camp.worker().id))

    @pytest.mark.parametrize(
        "link",
        [
            "https://pilot.example.com/projects/camp/items/1",
            "camp",
            "3",
            "",
            "http://[",
        ],
    )
    def test_what_is_no_link_of_the_stages(
        self, camp: Camp, service: WorkItemService, link: str
    ) -> None:
        with pytest.raises(ValidationException) as refused:
            service.linked(link)

        assert refused.value.message == (
            f"{link!r} is no link of Pilot's: those start with {STAGE}/projects/"
        )


class TestAProjectAndANumber:
    def test_the_project_by_whatever_names_it(
        self, camp: Camp, service: WorkItemService
    ) -> None:
        run = camp.worker()
        number = camp.line(run).seq

        for project in (
            str(camp.project.id),
            _folder(camp),
            f"draft-{camp.project.number}",
            _page(camp),
            _page(camp, "/handbook"),
        ):
            assert service.numbered(project, number).now.item.id == run.id

    def test_a_number_of_another_items_says_what_it_is(
        self, camp: Camp, service: WorkItemService
    ) -> None:
        with pytest.raises(InvalidOperationException) as refused:
            service.numbered(_folder(camp), 1)

        at = f"`{_folder(camp)}`"
        assert refused.value.message == (
            f"Cannot read item 1 of {at} as a work item because it names item 1 of"
            f" {at}, 'Camp', whose kind is `opening`"
        )

    @pytest.mark.parametrize("number", [99, 10**12])
    def test_a_number_of_no_items(
        self, camp: Camp, service: WorkItemService, number: int
    ) -> None:
        with pytest.raises(RecordNotFoundException) as refused:
            service.numbered(_folder(camp), number)

        assert refused.value.message == (
            f"Item {number} of `{_folder(camp)}` was not found"
        )

    def test_no_such_project(self, camp: Camp, service: WorkItemService) -> None:
        with pytest.raises(RecordNotFoundException, match="Project none was not found"):
            service.numbered("none", 1)


class TestItsDocuments:
    def test_each_with_its_open_asks_and_who_has_them(self, camp: Camp) -> None:
        run = camp.worker(conversation=CONVERSATION)
        document = camp.registered(run, _decision(person="ada"))
        _ended(camp, run)
        # The action is held for another run, and the rest is hers.
        camp.claim(document, "A1", camp.worker())

        found = _read(camp, run)

        assert found.now.state is WorkState.WAITING_ON_PERSON
        (said,) = found.documents
        page = _page(camp, f"/inbox/{document.seq}-1")
        assert (said.id, said.link, said.title, said.person, said.pilots) == (
            document.id,
            page,
            "Which tent?",
            "ada",
            False,
        )
        assert said.asks == (
            OpenAsk(
                id=f"{document.id}/D1",
                link=f"{page}/blocks/D1-which-tent",
                kind=BlockKind.DECISION,
                title="Which tent?",
                holder=Holder.PERSON,
                person="ada",
                since=AT,
            ),
            OpenAsk(
                id=f"{document.id}/tent-size",
                link=f"{page}/blocks/tent-size-the-tent-s-size",
                kind=BlockKind.QUESTION,
                title="The tent's size",
                holder=Holder.PERSON,
                person="ada",
                since=AT,
            ),
            OpenAsk(
                id=f"{document.id}/A1",
                link=f"{page}/blocks/A1-the-booking",
                kind=BlockKind.ACTION,
                title="The booking",
                holder=Holder.PILOT,
                person=None,
                since=None,
            ),
        )

    def test_one_for_nobody_is_any_members(self, camp: Camp) -> None:
        run = camp.worker(conversation=CONVERSATION)
        camp.registered(run, PACKING)
        _ended(camp, run)

        (said,) = _read(camp, run).documents

        assert said.person is None
        assert [(ask.holder, ask.person) for ask in said.asks] == [
            (Holder.MEMBER, None)
        ]

    def test_while_pilot_has_it_and_once_it_was_handed_over(self, camp: Camp) -> None:
        run = camp.worker(conversation=CONVERSATION)
        camp.registered(run, PACKING)
        _ended(camp, run)
        job = camp.job_after(run)

        (pilots,) = _read(camp, run).documents

        assert pilots.pilots
        assert [(ask.holder, ask.since) for ask in pilots.asks] == [
            (Holder.PILOT, None)
        ]

        later = AT + timedelta(minutes=20)
        before = sides(camp.session, camp.project.id)
        camp.ended(job)
        hand_over(camp.session, before, later)

        (theirs,) = _read(camp, run).documents
        assert not theirs.pilots
        assert [(ask.holder, ask.since) for ask in theirs.asks] == [
            (Holder.MEMBER, later)
        ]

    def test_an_answered_ask_and_a_closed_document_are_no_longer_there(
        self, camp: Camp
    ) -> None:
        run = camp.worker(conversation=CONVERSATION)
        document, packing = (
            camp.registered(run, text) for text in (_decision(), PACKING)
        )
        _ended(camp, run)
        camp.answered(document, "D1", "Dome")
        camp.answered(packing, "Q1", "The stove")

        (said,) = _read(camp, run).documents

        assert said.id == document.id
        assert [ask.id for ask in said.asks] == [
            f"{document.id}/tent-size",
            f"{document.id}/A1",
        ]

    def test_one_with_nothing_left_to_answer_is_there(self, camp: Camp) -> None:
        run = camp.worker(conversation=CONVERSATION)
        survey = camp.registered(run, "# The survey\n\nNine of ten want the lake.\n")
        _ended(camp, run)

        found = _read(camp, run)

        assert found.now.state is WorkState.WAITING_ON_PERSON
        assert [(each.id, each.asks) for each in found.documents] == [(survey.id, ())]

    def test_one_that_is_still_to_be_read_is_pilots_under_its_files_name(
        self, camp: Camp
    ) -> None:
        run = camp.worker()
        camp.registered(run, read=False)

        (said,) = _read(camp, run).documents

        assert (said.title, said.pilots, said.asks) == ("1.md", True, ())

    @pytest.mark.parametrize("state", [SessionState.RUNNING, SessionState.STOPPED])
    def test_the_last_run_on_a_conversation_has_those_of_the_runs_before_it(
        self, camp: Camp, state: SessionState
    ) -> None:
        first, second, elsewhere = (
            camp.worker(conversation=each)
            for each in (CONVERSATION, CONVERSATION, "conv-2")
        )
        earlier, later, _ = (
            camp.registered(run, PACKING) for run in (first, second, elsewhere)
        )
        _ended(camp, first, AT - timedelta(days=1))
        _ended(camp, second)
        last = camp.worker(state, conversation=CONVERSATION)

        def documents(run: models.Session) -> list[tuple[uuid.UUID, datetime | None]]:
            return [
                (each.id, each.asks[0].since) for each in _read(camp, run).documents
            ]

        assert documents(first) == [(earlier.id, AT - timedelta(days=1))]
        assert documents(second) == [(later.id, AT)]
        assert documents(last) == [*documents(first), *documents(second)]

    def test_an_earlier_run_on_a_conversation_has_its_open_ones_alone(
        self, camp: Camp
    ) -> None:
        first = camp.worker(conversation=CONVERSATION)
        document, packing = (
            camp.registered(first, text) for text in (_decision(), PACKING)
        )
        _ended(camp, first)
        camp.answered(packing, "Q1", "The stove")
        camp.worker(conversation=CONVERSATION)

        assert packing.done_at is not None
        assert [each.id for each in _read(camp, first).documents] == [document.id]

    def test_what_its_run_did_not_hand_in_is_not_there(self, camp: Camp) -> None:
        job = camp.job_on(None, WorkTrigger.SETUP)
        camp.container.document_service().bear_item(
            camp.project, "question", "What to pack", job, PACKING
        )

        assert _read(camp, job).documents == ()
