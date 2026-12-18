"""A Turn's quote, read from the first quote tag in its words, or from the first link in them to an item or a block of its project (F38.3, F185.2; DB decision 29, assertions 159, 698)."""

import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app import models
from app.models import Block, Item, Project, User
from app.models.reference import ProjectState, SessionState
from app.services.chat_service import ChatService
from app.services.container import ServiceContainer
from tests.services.chat_service.support import DECISION, SOUP, _quoting, _send

pytestmark = pytest.mark.usefixtures("store")


DRAFT_ASKS = """---
title: Soup club
---

```question id=Q1
default: The lake
```
"""


NO_ITEM = "0b7c51d2-9e3f-4a61-8d0e-5f2c7a9b1e44"


"""An item id no item has."""


def _elsewhere(db: DbSession, person: User) -> Item:
    """An item of another project."""
    other = Project(
        created_by_user_id=person.id, state_code=ProjectState.OPEN, slug="other"
    )
    db.add(other)
    db.flush()
    run = models.Session(
        project_id=other.id,
        kind_code="work",
        cwd="/work/Other",
        token_hash=uuid.uuid4().hex,
        state_code=SessionState.IDLE,
    )
    db.add(run)
    db.flush()
    entry = Item(
        project_id=other.id,
        seq=1,
        kind_code="decision",
        title="Elsewhere",
        created_by_session_id=run.id,
    )
    db.add(entry)
    db.flush()
    return entry


class TestQuote:
    """A Turn's quote, read from the first quote tag in words that carry one,
    sent from a page loaded before links (F38.3; DB decision 29, assertions
    159, 698)."""

    @pytest.fixture
    def decision(
        self,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
    ) -> Item:
        return container.document_service().bear_item(
            opened, "decision", "Which stock?", project_session, DECISION
        )

    def test_a_tag_naming_an_item_of_the_project_quotes_it(
        self, chats: ChatService, opened: Project, person: User, decision: Item
    ) -> None:
        turn = _send(
            chats, opened, person, f"{_quoting('item', str(decision.id))} Leek."
        )

        assert (turn.quote_item_id, turn.quote_block_id) == (decision.id, None)

    def test_a_tag_naming_a_block_of_the_project_quotes_it(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
    ) -> None:
        block = session.scalars(
            select(Block).where(
                Block.document_id == decision.id, Block.local_id == "D1"
            )
        ).one()

        turn = _send(
            chats, opened, person, f"{_quoting('block', f'{decision.id}/D1')} Leek."
        )

        assert (turn.quote_item_id, turn.quote_block_id) == (None, block.id)

    def test_the_first_tag_is_the_quote(
        self, chats: ChatService, opened: Project, person: User, decision: Item
    ) -> None:
        words = (
            f"{_quoting('block', f'{decision.id}/D1')} or"
            f" {_quoting('item', str(decision.id))}"
        )

        turn = _send(chats, opened, person, words)

        assert turn.quote_item_id is None and turn.quote_block_id is not None

    @pytest.mark.parametrize(
        "words",
        [
            "No quote at all.",
            _quoting("item", "not-an-id"),
            _quoting("block", "not-an-id/D1"),
            _quoting("item", NO_ITEM),
            f'<quoted_item id="{NO_ITEM}">Unclosed',
        ],
    )
    def test_words_whose_tag_names_nothing_of_the_project_quote_nothing(
        self, chats: ChatService, opened: Project, person: User, words: str
    ) -> None:
        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id, turn.words) == (
            None,
            None,
            words,
        )

    def test_another_projects_item_or_an_unknown_block_quotes_nothing(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
    ) -> None:
        other = _elsewhere(session, person)
        words = (
            f"{_quoting('item', str(other.id))}"
            f" {_quoting('block', f'{decision.id}/D9')}"
        )

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id) == (None, None)

    @pytest.mark.parametrize(
        "path",
        [
            "handbook.md",
            "project.md",
            "journal.md",
            "attachments/2/menu.pdf",
            "attachments/2/menus/menu.pdf",
        ],
    )
    def test_a_tag_naming_a_file_of_the_projects_folder_quotes_no_item_or_block(
        self,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
        path: str,
    ) -> None:
        """The file's tag stays in the words alone, and is the first quote
        tag (DB decision 62)."""
        words = (
            f'<quoted_path path="{path}">Menu</quoted_path path="{path}"> or'
            f" {_quoting('item', str(decision.id))}"
        )

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id, turn.words) == (
            None,
            None,
            words,
        )

    @pytest.mark.parametrize(
        "path",
        [
            "notes.md",
            "items/1-which-stock.md",
            "../handbook.md",
            "journal.mdx",
            "items/journal.md",
            "attachments/0/menu.pdf",
            "attachments/2/menus/../menu.pdf",
            "attachments/2/./menu.pdf",
            "attachments/2//menu.pdf",
            "attachments/2/menus/",
            "attachments/2/..",
        ],
    )
    def test_a_tag_naming_any_other_path_is_no_quote(
        self,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
        path: str,
    ) -> None:
        words = (
            f'<quoted_path path="{path}">Notes</quoted_path path="{path}"> or'
            f" {_quoting('item', str(decision.id))}"
        )

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id) == (decision.id, None)

    def test_a_tag_naming_a_block_of_the_draft_quotes_it_as_answer_names_it(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        project: Project,
        person: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT_ASKS)
        block = session.scalars(
            select(Block).where(Block.document_id == draft.id, Block.local_id == "Q1")
        ).one()

        turn = _send(
            chats, project, person, f"{_quoting('block', 'project.md/Q1')} The lake."
        )

        assert (turn.quote_item_id, turn.quote_block_id) == (None, block.id)

    @pytest.mark.parametrize(
        "local_id",
        [
            pytest.param("Q2", id="another draft's"),
            pytest.param("Q9", id="no draft's"),
        ],
    )
    def test_a_block_its_draft_does_not_hold_quotes_nothing(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        project: Project,
        person: User,
        local_id: str,
    ) -> None:
        container.document_service().bear_draft(project, DRAFT_ASKS)
        other = Project(created_by_user_id=person.id)
        session.add(other)
        session.flush()
        container.document_service().bear_draft(other, "```question id=Q2\n```\n")

        turn = _send(
            chats, project, person, _quoting("block", f"project.md/{local_id}")
        )

        assert (turn.quote_item_id, turn.quote_block_id) == (None, None)


class TestQuoteFromALink:
    """A Turn's quote, read from the first link in its words to an item or a
    block of its project, short or full (F38.3, F185.2; DB 159, 698)."""

    @pytest.fixture
    def decision(
        self,
        container: ServiceContainer,
        opened: Project,
        project_session: models.Session,
    ) -> Item:
        return container.document_service().bear_item(
            opened, "decision", "Which stock?", project_session, DECISION
        )

    @pytest.mark.parametrize(
        "path",
        [
            pytest.param("/items/{seq}", id="short"),
            pytest.param("/items/{seq}-which-stock", id="full"),
            pytest.param("/items/{seq}-a-title-it-never-had", id="a wrong slug"),
            pytest.param("/inbox/{seq}", id="under inbox/"),
            pytest.param("/items/{id}", id="by its id"),
        ],
    )
    def test_a_link_naming_an_item_of_the_project_quotes_it(
        self,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
        path: str,
    ) -> None:
        link = SOUP + path.format(seq=decision.seq, id=decision.id)

        turn = _send(chats, opened, person, f"Leek, as in {link}?")

        assert (turn.quote_item_id, turn.quote_block_id) == (decision.id, None)

    def test_a_link_naming_a_block_of_the_project_quotes_it(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
    ) -> None:
        block = session.scalars(
            select(Block).where(
                Block.document_id == decision.id, Block.local_id == "D1"
            )
        ).one()

        turn = _send(
            chats,
            opened,
            person,
            f"[Which stock]({SOUP}/items/{decision.seq}/blocks/D1) Leek.",
        )

        assert (turn.quote_item_id, turn.quote_block_id) == (None, block.id)

    def test_the_first_link_to_an_item_or_a_block_is_the_quote(
        self,
        container: ServiceContainer,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
    ) -> None:
        """A link to a plan task before it quotes nothing (DB's sample Turn
        Input 48)."""
        container.plan_service().save(
            opened,
            json.dumps(
                {
                    "ticket": None,
                    "repo": None,
                    "tasks": [{"id": "fix", "title": "Fix it", "status": "pending"}],
                }
            ).encode(),
        )
        words = (
            f"{SOUP}/plan/fix and {SOUP}/items/{decision.seq}"
            f" or {SOUP}/items/{decision.seq}/blocks/D1: still waiting?"
        )

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id) == (decision.id, None)

    @pytest.mark.parametrize(
        "link",
        [
            pytest.param(f"{SOUP}", id="the project"),
            pytest.param(f"{SOUP}/handbook", id="a project document"),
            pytest.param(f"{SOUP}/plan/notes/n1", id="a plan note"),
            pytest.param(f"{SOUP}/attachments/1/menu.pdf", id="an attachment"),
            pytest.param(f"{SOUP}/items/9", id="no item"),
            pytest.param(f"{SOUP}/items/1/blocks/D9", id="no block of the item"),
            pytest.param(
                "https://pilot-dev.example.com/projects/soup-club/items/1",
                id="another stage's",
            ),
            pytest.param(
                "http://localhost:3500/projects/other/items/1",
                id="another project's item",
            ),
        ],
    )
    def test_a_link_to_anything_else_quotes_nothing(
        self,
        session: DbSession,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
        link: str,
    ) -> None:
        """The words hold it alone (DB's sample Turn Input 49)."""
        _elsewhere(session, person)
        words = f"Same as {link}?"

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id, turn.words) == (
            None,
            None,
            words,
        )

    def test_words_that_carry_a_tag_are_read_by_their_tag(
        self,
        chats: ChatService,
        opened: Project,
        person: User,
        decision: Item,
    ) -> None:
        """Sent from a page loaded before links: a path's tag first quotes
        nothing, as before, whatever link follows."""
        words = (
            '<quoted_path path="handbook.md">Rules</quoted_path path="handbook.md">'
            f" or {SOUP}/items/{decision.seq}"
        )

        turn = _send(chats, opened, person, words)

        assert (turn.quote_item_id, turn.quote_block_id) == (None, None)

    def test_a_link_to_an_ask_of_the_draft_quotes_it_in_its_definition_chat(
        self,
        session: DbSession,
        container: ServiceContainer,
        chats: ChatService,
        project: Project,
        person: User,
    ) -> None:
        draft = container.document_service().bear_draft(project, DRAFT_ASKS)
        block = session.scalars(
            select(Block).where(Block.document_id == draft.id, Block.local_id == "Q1")
        ).one()
        link = (
            f"http://localhost:3500/projects/draft-{project.number}/project/blocks/Q1"
        )

        turn = _send(chats, project, person, f"{link} The lake.")

        assert (turn.quote_item_id, turn.quote_block_id) == (None, block.id)

    def test_a_link_to_an_ask_the_draft_does_not_hold_quotes_nothing(
        self,
        container: ServiceContainer,
        chats: ChatService,
        project: Project,
        person: User,
    ) -> None:
        container.document_service().bear_draft(project, DRAFT_ASKS)
        link = (
            f"http://localhost:3500/projects/draft-{project.number}/project/blocks/Q2"
        )

        turn = _send(chats, project, person, f"{link} The lake.")

        assert (turn.quote_item_id, turn.quote_block_id) == (None, None)
