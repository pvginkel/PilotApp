"""Item Sighting (DB People; DB decision 74)."""

import uuid

from sqlalchemy import BigInteger, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class ItemSighting(db.Model):  # type: ignore[name-defined]
    """One Project Member's having been alerted of one Item that waits on them
    (DB 307 to 310, 313, 315; DB decision 88): a push naming the Item, which a
    browser of theirs took.

    Written by the reconcile's push alone (`NotificationReconcileService`),
    which writes the Items of the Project it reconciles only, so that the Item
    is of its member's Project (DB 315); no page of theirs writes one. Deleted
    by the reconcile once its Item no longer waits on the member, so that an
    Item coming to wait again alerts again, and at Archive and Leave; and by
    the publish that turns its Item urgent (`DocumentService.publish`), so that
    the Item alerts again where it waits (DB 633).
    """

    __tablename__ = "item_sightings"

    member_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("project_members.id"), primary_key=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id"), primary_key=True)
