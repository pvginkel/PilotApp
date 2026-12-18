"""The helpers the documents' tests share."""

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import Block, BlockOption, Document, DocumentVersion, User

ONE_DECISION = """---
title: Which tent for the trip?
step: build
summary: Two nights at the lake.
urgent: true
for: ada
---

The forecast says rain on the second night.

```decision id=D1
options:
  - Dome: sleeps four
  - Tunnel: sleeps six
recommend: Dome
```
"""


QUESTION = "# Where?\n\n```question id=Q1\ndefault: The lake\n```\n"


BROKEN = "```decision id=D1\noptions:\n  - Dome\n"


def _blocks(session: DbSession, document_id: object) -> list[Block]:
    return list(
        session.scalars(
            select(Block)
            .where(Block.document_id == document_id)
            .order_by(Block.position)
        )
    )


def _options(session: DbSession, block: Block) -> list[BlockOption]:
    return list(
        session.scalars(
            select(BlockOption)
            .where(BlockOption.block_id == block.id)
            .order_by(BlockOption.position)
        )
    )


def _versions(session: DbSession, document: Document) -> list[DocumentVersion]:
    return list(
        session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.number)
        )
    )


def _agent(session: DbSession) -> User:
    return session.scalars(select(User).where(User.handle == "agent")).one()
