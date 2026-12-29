"""The helpers the items' API tests share."""

import uuid
from typing import Any

import pilot_dsl as dsl
from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from app import models
from app.models import Document, Item, Project
from app.services.container import ServiceContainer

ITEMS = "/api/projects/ui/items"


DECISION = """---
title: Which tent?
---

```decision id=D1
options:
  - Dome
  - Tunnel
```
"""


ACTION = """---
title: Put the key into OpenBao
---

```action id=A1
```
"""


RECOMMENDED = """---
title: Camp plan
---

```decision id=D1
options:
  - Dome
  - Tunnel
recommend: Dome
```

```question id=Q1
default: The lake
```
"""


NOTICE = "---\ntitle: The palette\n---\n\nBlue and green.\n"


def _sign_in(
    client: FlaskClient,
    subject: str = "subject-ada",
    roles: tuple[str, ...] = ("editor",),
) -> None:
    response = client.post(
        "/api/projects/testing/auth/session",
        json={"subject": subject, "name": "Ada Example", "roles": list(roles)},
    )
    assert response.status_code == 201


def _bear(
    container: ServiceContainer,
    camp: Project,
    run: models.Session,
    kind: str,
    text: str,
) -> Item:
    return container.document_service().bear_item(camp, kind, "Which tent?", run, text)


def _block(session: Session, item: Item, local_id: str) -> dsl.Block:
    document = session.get_one(Document, item.id)
    assert document.published_text is not None
    return next(
        block
        for block in dsl.parse(document.published_text).blocks
        if block.local_id == local_id
    )


def _done(item: Item) -> tuple[str | None, uuid.UUID | None]:
    return item.done_cause_code, item.done_by_user_id


def _error(response: Any) -> str:
    error: str = response.get_json()["error"]
    return error


def _entry(client: FlaskClient, camp: Project, item: Item) -> dict[str, Any]:
    """The item's entry on its project's timeline."""
    items = client.get(f"/api/projects/ui/projects/{camp.id}/timeline").get_json()[
        "items"
    ]
    entry: dict[str, Any] = next(
        entry for entry in items if entry["id"] == str(item.id)
    )
    return entry
