"""The helpers the item service's tests share."""

import pilot_dsl as dsl
from sqlalchemy.orm import Session as DbSession

from app.models import Document, Item
from app.services.auth_service import AuthContext

ADA = AuthContext(
    subject="subject-ada", email=None, name="Ada Example", roles={"editor"}
)


"""The `person` fixture, signed in."""


NEWCOMER = AuthContext(
    subject="subject-newcomer", email=None, name="Nia Newcomer", roles={"editor"}
)


"""A person at their first sign-in, with no handle yet."""


ACTION = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""


NO_HANDLE = "you have not chosen your handle yet"


def _block(session: DbSession, item: Item, local_id: str) -> dsl.Block:
    document = session.get_one(Document, item.id)
    assert document.published_text is not None
    return next(
        block
        for block in dsl.parse(document.published_text).blocks
        if block.local_id == local_id
    )
